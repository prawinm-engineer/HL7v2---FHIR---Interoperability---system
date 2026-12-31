"""Narrow ER7 profile for the synthetic hospital exchange."""
import hashlib
import re
from datetime import datetime, date
from math import isfinite


class Malformed(ValueError):
    pass


def field(row, index):
    return row[index] if index < len(row) else ""


def need(value, name):
    if not value.strip():
        raise ValueError(f"Missing {name}")
    return value


def stamp(value):
    match = re.fullmatch(r"(\d{12}(?:\d\d)?)([+-]\d{4})?", value)
    if not match:
        raise ValueError("Expected YYYYMMDDHHMM[SS][+ZZZZ]")
    digits, zone = match.groups()
    return datetime.strptime(digits.ljust(14, "0") + (zone or "+0530"),
                             "%Y%m%d%H%M%S%z").isoformat()


def key(*parts):
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()[:32]


def resource(kind, rid, **data):
    return {"resourceType": kind, "id": rid, **data}


def number(value):
    n = float(value)
    if not isfinite(n):
        raise ValueError("Invalid result")
    return n


def observation(row, moment, subject, message, ordinal):
    test = need(field(row, 3), "OBX-3").split("^")
    code = need(test[0], "OBX-3.1")
    value = need(field(row, 5), "OBX-5")
    if field(row, 11) not in ("F", "P"):
        raise ValueError("Expected final or preliminary result")
    obs = resource("Observation", key(message, str(ordinal)), subject=subject,
                   status="final" if row[11] == "F" else "preliminary",
                   effectiveDateTime=moment,
                   code={"coding": [{"system": "urn:hospital:lab-codes", "code": code}],
                         "text": field(test, 1) or code})
    if row[2] == "NM":
        unit = field(row, 6).split("^")[0]
        def quantity(n):
            q = {"value": number(n)}
            if unit:
                q["unit"] = unit
            if unit in {"mg/dL", "g/dL", "mmol/L", "10*3/uL", "%"}:
                q.update(system="http://unitsofmeasure.org", code=unit)
            return q
        obs["valueQuantity"] = quantity(value)
        limits = field(row, 7)
        if limits:
            pair = re.fullmatch(r"(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)", limits)
            if pair:
                obs["referenceRange"] = [{"low": quantity(pair[1]), "high": quantity(pair[2])}]
            else:
                obs["referenceRange"] = [{"text": limits}]
    elif row[2] in ("ST", "TX"):
        obs["valueString"] = value
    else:
        raise ValueError("Unsupported OBX type")
    if field(row, 8):
        if row[8] not in ("N", "H", "L", "A", "HH", "LL"):
            raise ValueError("Unsupported flag")
        obs["interpretation"] = [{"coding": [{
            "system": "http://terminology.hl7.org/CodeSystem/v3-ObservationInterpretation",
            "code": row[8]}]}]
    return obs


def convert(text):
    rows = [line.split("|") for line in text.strip().splitlines() if line.strip()]
    if not rows or rows[0][0] != "MSH" or len(rows[0]) < 12:
        raise Malformed("Incomplete MSH header")
    h = rows[0]
    if h[1] != "^~\\&" or sum(r[0] == "MSH" for r in rows) != 1:
        raise Malformed("Expected one standard ER7 message")
    kind = "^".join(h[8].split("^")[:2])
    if kind not in ("ADT^A01", "ADT^A03", "ORU^R01"):
        raise ValueError("Unsupported message type")
    moment = stamp(h[6])
    message = key(h[2], h[3], need(h[9], "MSH-10"))
    patients = [r for r in rows if r[0] == "PID"]
    if len(patients) != 1:
        raise ValueError("Expected exactly one PID")
    pid = patients[0]
    identifier = field(pid, 3).split("~")[0].split("^")
    mrn = need(identifier[0], "PID-3.1")
    authority = field(identifier, 3) or need(h[3], "Assigning authority")
    if not re.fullmatch(r"[a-zA-Z0-9._-]+", authority):
        raise ValueError("Invalid authority")
    ident = {"system": "urn:hospital:" + authority, "value": mrn}
    if field(identifier, 4):
        ident["type"] = {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/v2-0203",
                                     "code": identifier[4]}]}
    name = field(pid, 5).split("~")[0].split("^")
    human = {"family": need(name[0], "PID-5")}
    if field(name, 1):
        human["given"] = [name[1]]
    patient = resource("Patient", key(authority, mrn), identifier=[ident], name=[human],
                       gender={"M": "male", "F": "female", "O": "other", "A": "other"}
                       .get(field(pid, 8), "unknown"))
    if field(pid, 7):
        if not re.fullmatch(r"\d{8}", pid[7]):
            raise ValueError("Invalid birth date")
        patient["birthDate"] = date.fromisoformat(pid[7]).isoformat()
    subject = {"reference": "Patient/" + patient["id"]}
    resources = [patient]
    if kind.startswith("ADT"):
        visits = [r for r in rows if r[0] == "PV1"]
        if len(visits) != 1:
            raise ValueError("Expected one PV1")
        v = visits[0]
        code = {"I": "IMP", "O": "AMB", "E": "EMER", "P": "PRENC"}.get(field(v, 2))
        if not code:
            raise ValueError("Unknown class")
        admit = kind == "ADT^A01"
        visit = need(field(v, 19).split("^")[0], "PV1-19 visit number")
        enc = resource("Encounter", key(patient["id"], visit), subject=subject,
                       status="in-progress" if admit else "finished",
                       period={"start" if admit else "end": moment})
        enc["class"] = {"system": "http://terminology.hl7.org/CodeSystem/v3-ActCode", "code": code}
        if v[3]:
            enc["location"] = [{"location": {"display": v[3].replace("^", "-")}}]
        if v[7]:
            doc = v[7].split("^")
            display = " ".join(filter(None, [field(doc, i) for i in (5, 2, 1)]))
            if display:
                enc["participant"] = [{"individual": {"display": display}}]
        if v[10]:
            enc["serviceType"] = {"text": v[10]}
        resources.append(enc)
    else:
        current = moment
        for row in rows:
            if row[0] == "OBR":
                current = stamp(row[7]) if field(row, 7) else moment
            if row[0] == "OBX":
                resources.append(observation(row, current, subject, message, len(resources)))
        if len(resources) == 1:
            raise ValueError("Missing OBX")
    return kind, message, resources
