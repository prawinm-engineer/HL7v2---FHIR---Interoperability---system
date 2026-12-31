# Input profile and field mapping

The engine accepts one UTF-8 ER7 message per request with standard delimiters, CR or LF segment endings and a 64 KiB limit. It implements a small Python parser for the included examples. It does not implement general HL7 escape decoding, MLLP transport, ACK messages or every field repetition.

| HL7 v2 field | FHIR target or application behaviour |
| --- | --- |
| MSH-9 | ADT A01, ADT A03 or ORU R01 |
| MSH-3, MSH-4, MSH-10 | Sending application, facility and control ID identify a replay |
| MSH-7 | Encounter start or end, also fallback observation time |
| PID-3.1, .4, .5 | Patient.identifier value, assigning authority and identifier type. Missing authority falls back to MSH-4 |
| PID-5.1, .2 | Patient.name family and first given name |
| PID-7 | Date of birth in YYYYMMDD format |
| PID-8 | M and F map to male and female. O and A map to other. Remaining values map to unknown |
| PV1-2 | Encounter.class maps I, O, E and P to IMP, AMB, EMER and PRENC |
| PV1-3, .7, .10 | Encounter location, attending clinician display and service |
| PV1-19 | Required visit number. Combined with patient ID for stable Encounter identity |
| OBR-7 | Overrides the message timestamp for subsequent observations |
| OBX-2, .5, .6 | NM gives a finite quantity. ST and TX give a string. Recognised units receive UCUM coding |
| OBX-3 | Local laboratory code and display name |
| OBX-7, .8 | Numeric range or original text, plus source interpretation flag |
| OBX-11 | F gives final and P gives preliminary |

Timestamps accept minute or second precision with an optional numeric UTC offset. The default offset is +05:30 for this demonstration. The parser reads the first patient identifier and name repetition. Each message must contain exactly one PID.

## Worked example

The [glucose message](../samples/05_glucose.hl7) contains the following segment.

```text
OBX|1|NM|GLU^Glucose||130|mg/dL|70-99|H|||F
```

Selected fields from its Observation are shown below. The H flag comes from the sender.

```json
{
  "status": "final",
  "valueQuantity": {
    "value": 130.0,
    "unit": "mg/dL",
    "system": "http://unitsofmeasure.org",
    "code": "mg/dL"
  },
  "referenceRange": [{"low": {"value": 70}, "high": {"value": 99}}]
}
```

## Identity and failure handling

A stable resource ID lets the receiver reuse a patient across messages. The latest Patient representation replaces earlier demographics. An unmatched discharge creates a finished visit with only an end time. An existing visit cannot close before its admission time. A closed visit cannot be reopened with another admission using its visit number.

An identical retry returns the stored response. Changing the payload under the same sender and control ID returns 409. New control IDs create new observations even if a result looks similar. Corrections and patient merges are outside this profile.

| HTTP | Meaning |
| --- | --- |
| 400 | Malformed header or invalid UTF-8 |
| 401 | Missing or incorrect configured API key |
| 409 | Conflicting control ID or visit transition |
| 413 | Input exceeds 64 KiB |
| 422 | Unsupported event, invalid data or missing required field |
| 502 | Upstream FHIR transaction could not be confirmed |
