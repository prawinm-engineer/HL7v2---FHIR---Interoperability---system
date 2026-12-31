# Optional HAPI FHIR R4 server

Start Docker Compose in the repository root. For repeatable experiments, replace the supplied floating HAPI tag with a tested release or digest.

```bash
docker compose up -d
curl http://127.0.0.1:8080/fhir/metadata
```

Wait for a CapabilityStatement. Check the FHIR version, transaction support and support for PUT with client-assigned IDs. Start the engine in a separate terminal with a fresh database so earlier local messages do not count as retries.

### PowerShell

```powershell
$env:FHIR_BASE_URL = "http://127.0.0.1:8080/fhir"
$env:BRIDGE_DB = "hapi-demo.sqlite"
python -m uvicorn engine.main:app --host 127.0.0.1 --port 8000
```

### Bash

```bash
FHIR_BASE_URL=http://127.0.0.1:8080/fhir BRIDGE_DB=hapi-demo.sqlite python -m uvicorn engine.main:app --host 127.0.0.1 --port 8000
```

Open [the dashboard](http://127.0.0.1:8000), send sample 01 and then sample 04. Use the Patient ID in the returned bundle to query HAPI directly. Verify that the linked Encounter and Observation reference that same patient. Repeat the discharge and confirm only one visit exists.

A new bundle is sent to the server root. The application checks the transaction response before committing its local mirror. HAPI and SQLite do not share a distributed transaction. A lost response or a local commit failure requires reconciliation. Use a separate database per destination. The dashboard does not fetch records written independently by other clients.

For optional API access control set HL7_API_KEY before starting the engine and enter that value in the dashboard. Other clients must supply X-API-Key. This setting does not secure HAPI. Both services should remain on localhost with synthetic examples only.

To stop the server use `docker compose down`. The local SQLite database remains on disk. No live server or profile validation results are claimed here.
