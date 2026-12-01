import base64
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from codex_probe.log_validation import load_schema, validate_file, validate_record


def record(sequence=1):
    body = {"model": "synthetic", "input": "hello"}
    return {"session_id": "synthetic", "sequence": sequence,
            "backend": {"name": "mock", "base_url": "http://mock/v1"},
            "request": {"method": "POST", "path": "/v1/responses", "query": "", "body": body,
                        "body_base64": base64.b64encode(json.dumps(body).encode()).decode()},
            "response": {"status_code": 200, "complete": True,
                         "body_base64": base64.b64encode(b'{"output":[]}').decode()},
            "error": None, "total_ms": 1.0}


class LogValidationTests(unittest.TestCase):
    def test_schema_load_and_valid_record(self):
        self.assertEqual(load_schema()["type"], "object")
        self.assertEqual(validate_record(record()), [])

    def test_missing_field_and_invalid_types(self):
        for field in ["request", "response", "backend", "sequence", "session_id", "total_ms", "error"]:
            value = record()
            del value[field]
            self.assertTrue(validate_record(value), field)
        for replacement in [True, 0, "1"]:
            value = record()
            value["sequence"] = replacement
            self.assertTrue(validate_record(value))

    def test_transport_failure_and_http_failure_are_valid_records(self):
        value = record()
        value["response"] = None
        self.assertTrue(validate_record(value))
        value["error"] = {"type": "ConnectError"}
        self.assertEqual(validate_record(value), [])
        value = record()
        value["response"]["status_code"] = 500
        self.assertEqual(validate_record(value), [])

    def test_base64_and_request_consistency(self):
        value = record()
        value["request"]["body_base64"] = "not base64!"
        self.assertTrue(validate_record(value))
        value = record()
        value["request"]["body"]["model"] = "different"
        self.assertTrue(validate_record(value))

    def test_compatibility_metadata_and_stream_structure(self):
        value = record()
        value.update(protocol={"configured": "responses", "observed": "responses"},
                     reproducibility={"configured_seed": 42, "request_seed": None, "seed_injected": False},
                     warnings=[])
        value["response"]["sse"] = {"events": [{"event": "message", "data": "[DONE]"}],
            "terminal_seen": True, "unfinished_event": False, "final_response": None}
        self.assertEqual(validate_record(value), [])
        invalid = deepcopy(value)
        invalid["reproducibility"]["seed_injected"] = True
        self.assertTrue(validate_record(invalid))
        invalid = deepcopy(value)
        invalid["response"]["sse"]["terminal_seen"] = "yes"
        self.assertTrue(validate_record(invalid))

    def test_concurrent_physical_order_is_allowed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.jsonl"
            path.write_text(json.dumps(record(2)) + "\n" + json.dumps(record(1)), encoding="utf-8")
            self.assertTrue(validate_file(path)["valid"])

    def test_duplicates_gaps_and_truncation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.jsonl"
            for content in [json.dumps(record()) + "\n" + json.dumps(record()),
                            json.dumps(record(2)), json.dumps(record()) + '\n{"request":', ""]:
                path.write_text(content, encoding="utf-8")
                self.assertFalse(validate_file(path)["valid"])

    def test_nonfinite_timing_rejected(self):
        for value in [float("nan"), float("inf"), -1]:
            row = record()
            row["total_ms"] = value
            self.assertTrue(validate_record(row))
