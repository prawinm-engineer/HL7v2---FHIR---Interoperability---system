import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from engine import main


class Exchange(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        options = patch.multiple(main, DB=tmp.name+"/db", KEY="", FHIR="")
        options.start()
        self.addCleanup(options.stop)
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        self.examples = list(self.client.get("/samples").json().values())

    def send(self, index):
        return self.client.post("/ingest-hl7", content=self.examples[index-1])

    def records(self):
        return self.client.get("/records").json()

    def test_all_fixtures(self):
        self.assertEqual([self.send(i).status_code for i in range(1,12)], [200]*7+[422]*3+[400])
        self.assertEqual(len(self.records()), 10)
        self.assertEqual(self.client.get("/metrics").json()["responses"], {"200":7,"422":3,"400":1})

    def test_visit(self):
        self.send(1)
        self.send(7)
        self.assertEqual(len(self.records()), 2)
        visit = next(r for r in self.records() if r["resourceType"]=="Encounter")
        self.assertEqual(visit["status"], "finished")
        self.assertEqual(visit["period"]["start"], "2026-06-01T09:00:00+05:30")
        self.assertIn("end", visit["period"])

    def test_panel(self):
        entries = self.send(6).json()["bundle"]["entry"]
        patient, first, second = [r["resource"] for r in entries]
        self.assertEqual(first["valueQuantity"]["value"], 6.2)
        self.assertEqual(first["referenceRange"][0]["high"]["value"], 11)
        self.assertEqual(second["valueString"], "Synthetic example")
        self.assertEqual(first["subject"]["reference"], "Patient/"+patient["id"])

    def test_replay(self):
        self.send(5)
        self.assertTrue(self.send(5).json()["replay"])
        self.examples[4] = self.examples[4].replace("130|", "140|")
        self.assertEqual(self.send(5).status_code, 409)
        self.assertEqual(len(self.records()), 2)

    def test_invalid_numeric(self):
        self.examples[5] = self.examples[5].replace("6.2|", "NaN|")
        self.assertEqual(self.send(6).status_code, 422)
        self.assertEqual(self.records(), [])

    def test_key(self):
        main.KEY = "test-only"
        self.assertEqual(self.send(1).status_code, 401)
        self.assertEqual(self.client.get("/records",headers={"X-API-Key":main.KEY}).status_code, 200)

    def test_hapi_rejection(self):
        main.FHIR = "http://localhost:8080/fhir"
        with patch.object(main.httpx,"post",side_effect=main.httpx.ConnectError("offline")):
            self.assertEqual(self.send(1).status_code, 502)
        self.assertEqual(self.records(), [])

    def test_hapi_transaction(self):
        main.FHIR = "http://localhost:8080/fhir"
        with patch.object(main.httpx,"post") as call:
            call.return_value.json.return_value = {"type":"transaction-response",
                "entry":[{"response":{"status":"201 Created"}}]*2}
            self.assertEqual(self.send(1).status_code, 200)
            self.assertEqual(call.call_args.kwargs["json"]["entry"][0]["request"]["method"], "PUT")
