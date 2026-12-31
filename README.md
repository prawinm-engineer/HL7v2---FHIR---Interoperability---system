# HL7 v2 to FHIR R4 · Hospital interoperability

![A glucose result in an HL7 OBX segment becomes a linked FHIR Observation](docs/exchange.svg)

[Run the demo](#run-the-demo) · [Field mapping](docs/mapping.md) · [Test messages](samples/) · [HAPI setup](docs/hapi.md)

**Hospital A sends a lab result. How does Hospital B know which patient it belongs to?**

This integration engine reads an HL7 v2 message, resolves the patient by hospital authority and medical record number, and builds a FHIR R4 transaction. The receiving dashboard displays the result alongside the patient’s visits. You can inspect both formats in the same browser tab.

| Input event | FHIR resources | What changes |
| --- | --- | --- |
| ADT^A01 · Admission | Patient + Encounter | A visit opens with an admission timestamp |
| ORU^R01 · Lab results | Patient + Observation per OBX | Values, units, ranges and source flags stay linked to the patient |
| ADT^A03 · Discharge | Patient + Encounter | The matching visit closes and retains its original start time |

## Run the demo

Use Python 3.11 or 3.12 in a virtual environment. From the repository root run

```bash
python -m pip install -r requirements.txt
python -m uvicorn engine.main:app --host 127.0.0.1 --port 8000
```

Open [the dashboard](http://127.0.0.1:8000). Local mode uses SQLite and requires no Docker container, API key or external dataset.

### Follow one visit

1. Send **01 admit 1**. Search for `DEMO001` in Hospital B. The visit is in progress.
2. Send **04 hb**. The haemoglobin result appears on the same record.
3. Send **07 discharge**. The visit changes to finished. Inspect the start and end times in the JSON panel.
4. Send it again. The engine recognises the message control ID and returns the previous transaction without writing another visit.
5. Try **09 bad dob**. The engine rejects the invalid date before writing any resources.

To see multiple observations in one transaction, send **03 admit 3** followed by **06 panel**. For a clean run, stop the server and set `BRIDGE_DB` to a fresh SQLite filename.

## Inside the exchange

```mermaid
flowchart TD
    A[HL7 v2 message] --> B[FastAPI ingestion]
    B --> C[Validate and map fields]
    C --> D[FHIR transaction bundle]
    D --> E{HAPI configured?}
    E -->|Yes| F[Submit to HAPI FHIR]
    F -->|Accepted| G[SQLite mirror]
    E -->|No| G
    G --> H[Hospital B dashboard]
```

The [mapper](engine/mapper.py) converts a focused set of HL7 fields. The [API](engine/main.py) handles retries, visit updates, transactions and timing. The [dashboard](dashboard/index.html) reads the local records in both modes.

### Send a message from the terminal

```bash
curl -H "Content-Type: text/plain" --data-binary @samples/05_glucose.hl7 http://127.0.0.1:8000/ingest-hl7
```

| Endpoint | Purpose |
| --- | --- |
| `POST /ingest-hl7` | Submit a message and inspect the transaction bundle, replay flag and elapsed-time header |
| `GET /records` | Read the receiver’s local resource list |
| `GET /samples` | Load the 11 synthetic messages |
| `GET /metrics` | Inspect response counts and mean ingestion time |

## Verification

Run `python -m unittest -v`. The [test suite](test_exchange.py) covers mapping, replay conflicts, authentication, invalid input, visit updates and simulated HAPI success and failure.

| Local HTTP run on a fresh database | Observed |
| --- | ---: |
| Accepted admissions, lab reports and discharge | 7 |
| Rejected messages with invalid fields or unsupported type | 3 |
| Rejected malformed header | 1 |
| Records after all 11 requests | 3 Patients · 3 Encounters · 4 Observations |

**Scope** — This is a synthetic-data teaching system. The local run verifies selected field transformations and application behaviour. Live HAPI integration and full FHIR conformance remain unverified. Use fictional records only. SQLite retains resource content and transaction responses in plaintext.

---

**[Prawin M](https://github.com/prawinm-engineer)** · Project developer and maintainer  
Biomedical Engineering · PSG College of Technology
