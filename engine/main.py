"""Synthetic hospital exchange with a local mirror and optional HAPI transactions."""
import hashlib
import json
import os
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse

from .mapper import convert, Malformed

ROOT = Path(__file__).resolve().parents[1]
DB = os.getenv("BRIDGE_DB", "bridge.sqlite")
FHIR = os.getenv("FHIR_BASE_URL", "").rstrip("/")
KEY = os.getenv("HL7_API_KEY")
app = FastAPI(title="Hospital exchange", version="1.0")


def connect():
    db = sqlite3.connect(DB, timeout=20)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS resources(id TEXT PRIMARY KEY, data TEXT);
        CREATE TABLE IF NOT EXISTS messages(id TEXT PRIMARY KEY, digest TEXT, response TEXT);
        CREATE TABLE IF NOT EXISTS metrics(status INTEGER, ms REAL);
    """)
    return db


@app.middleware("http")
async def access(request: Request, call_next):
    start = time.perf_counter()
    if KEY and request.url.path not in ("/", "/app.js") and not secrets.compare_digest(
            request.headers.get("X-API-Key", "").encode(), KEY.encode()):
        from fastapi.responses import JSONResponse
        response = JSONResponse({"detail": "API key required"}, 401)
    else:
        response = await call_next(request)
    if request.url.path == "/ingest-hl7":
        elapsed = round((time.perf_counter() - start) * 1000, 2)
        response.headers["X-Elapsed-Ms"] = str(elapsed)
        with closing(connect()) as db, db:
            db.execute("INSERT INTO metrics VALUES (?,?)", (response.status_code, elapsed))
    return response


def transaction(resources):
    entries = []
    for r in resources:
        url = r["resourceType"] + "/" + r["id"]
        entries.append({"resource": r, "request": {"method": "PUT", "url": url}})
    return {"resourceType": "Bundle", "type": "transaction", "entry": entries}


def publish(bundle):
    try:
        reply = httpx.post(FHIR, json=bundle, timeout=12,
                           headers={"Content-Type": "application/fhir+json"})
        reply.raise_for_status()
        data = reply.json()
        if (not isinstance(data, dict) or data.get("type") != "transaction-response"
                or len(data["entry"]) != len(bundle["entry"])
                or any(not item["response"]["status"].startswith("2") for item in data["entry"])):
            raise ValueError()
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(502, "FHIR transaction failed. Check server configuration.") from None


def store(text):
    try:
        kind, control, resources = convert(text)
    except Malformed as exc:
        raise HTTPException(400, str(exc)) from None
    except ValueError:
        raise HTTPException(422, "Unsupported event or invalid fields. See the input profile.") from None
    digest = hashlib.sha256(text.encode()).hexdigest()
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        old = db.execute("SELECT digest,response FROM messages WHERE id=?", (control,)).fetchone()
        if old:
            if old[0] != digest:
                raise HTTPException(409, "Control ID already used for a different message")
            return dict(json.loads(old[1]), replay=True)
        if kind.startswith("ADT"):
            enc = resources[1]
            prior = db.execute("SELECT data FROM resources WHERE id=?", (enc["id"],)).fetchone()
            if prior:
                visit = json.loads(prior[0])
                if kind == "ADT^A01" or visit["status"] == "finished":
                    raise HTTPException(409, "Visit already recorded")
                start = visit["period"]["start"]
                if datetime.fromisoformat(start) > datetime.fromisoformat(enc["period"]["end"]):
                    raise HTTPException(422, "Discharge precedes admission")
                enc["period"]["start"] = start
        bundle = transaction(resources)
        if FHIR:
            publish(bundle)
        for item in resources:
            db.execute("INSERT OR REPLACE INTO resources VALUES (?,?)",
                       (item["id"], json.dumps(item)))
        result = dict(event=kind, replay=False, bundle=bundle)
        db.execute("INSERT INTO messages VALUES (?,?,?)", (control, digest, json.dumps(result)))
        return result


@app.post("/ingest-hl7")
async def ingest(request: Request):
    from starlette.concurrency import run_in_threadpool
    body = await request.body()
    if len(body) > 65536:
        raise HTTPException(413, "Single messages up to 64 KiB")
    try:
        text = body.decode("utf-8").strip().replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeError:
        raise HTTPException(400, "Expected UTF-8") from None
    return await run_in_threadpool(store, text)


@app.get("/")
def dashboard():
    return FileResponse(ROOT / "dashboard/index.html")


@app.get("/app.js")
def lookup_script():
    return FileResponse(ROOT / "dashboard/app.js", media_type="text/javascript")


@app.get("/samples")
def samples():
    return {f.stem: f.read_text() for f in sorted((ROOT / "samples").glob("*.hl7"))}


@app.get("/records")
def records():
    with closing(connect()) as db:
        return [json.loads(row[0]) for row in db.execute("SELECT data FROM resources")]


@app.get("/metrics")
def metrics():
    with closing(connect()) as db:
        results = db.execute("SELECT status,count(*) FROM metrics GROUP BY status")
        return {"mode": "HAPI + local mirror" if FHIR else "Local SQLite",
                "responses": dict(results.fetchall()),
                "mean_ms": db.execute("SELECT round(avg(ms),2) FROM metrics").fetchone()[0]}
