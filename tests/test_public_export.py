import base64
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from codex_probe.public_export import audit_public_records, export_public_session, redact_record, redact_text
from test_log_validation import record


class PublicExportTests(unittest.TestCase):
    def test_plain_and_json_escaped_paths_are_redacted(self):
        path = r"C:\Users\Someone\work\add.py"
        self.assertNotIn("Someone", redact_text(path))
        serialized = json.dumps({"path": path})
        cleaned = json.loads(redact_text(serialized))
        self.assertNotIn("Someone", cleaned["path"])
        self.assertIn("REDACTED", cleaned["path"])

    def test_original_unchanged_and_request_bytes_consistent(self):
        value = record()
        value["request"]["body"] = {"input": r"C:\Users\Someone\work", "access_token": "private-token-value"}
        value["request"]["body_base64"] = base64.b64encode(json.dumps(value["request"]["body"]).encode()).decode()
        original = deepcopy(value)
        exported = redact_record(value)
        self.assertEqual(value, original)
        self.assertEqual(json.loads(base64.b64decode(exported["request"]["body_base64"])), exported["request"]["body"])
        self.assertEqual(exported["request"]["body"]["access_token"], "REDACTED_IDENTIFIER")
        self.assertEqual(audit_public_records([exported]), [])
        self.assertTrue(exported["publication"]["redacted"])

    def test_sse_and_parsed_snapshot_redacted_together(self):
        value = record()
        data = {"type": "response.completed", "response": {"output": [], "account_id": "private-account"}}
        line = json.dumps(data)
        value["response"]["body_base64"] = base64.b64encode(("data: " + line + "\n\n").encode()).decode()
        value["response"]["sse"] = {"events": [{"event": "message", "data": line, "json": data}],
            "terminal_seen": True, "final_response": data["response"], "unfinished_event": False}
        exported = redact_record(value)
        self.assertNotIn("private-account", base64.b64decode(exported["response"]["body_base64"]).decode())
        self.assertNotIn("private-account", json.dumps(exported["response"]["sse"]))

    def test_credentials_and_email_patterns(self):
        text = "sk-" + "a" * 30 + " someone@example.com"
        self.assertNotIn("sk-", redact_text(text))
        self.assertNotIn("@", redact_text(text))

    def test_public_export_has_hashes_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "raw.jsonl"
            destination = Path(directory) / "public.jsonl"
            source.write_text(json.dumps(record()) + "\n", encoding="utf-8")
            raw = source.read_bytes()
            report = export_public_session(source, destination)
            self.assertEqual(source.read_bytes(), raw)
            self.assertEqual(report["records"], 1)
            self.assertEqual(len(report["source_sha256"]), 64)
            with self.assertRaises(ValueError):
                export_public_session(source, destination)

    def test_private_key_blocks_publication(self):
        value = record()
        value["request"]["body"]["input"] = "-----BEGIN PRIVATE KEY-----"
        value["request"]["body_base64"] = base64.b64encode(json.dumps(value["request"]["body"]).encode()).decode()
        self.assertTrue(audit_public_records([redact_record(value)]))
