import importlib.util
import json
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "probe_tool_calling", Path(__file__).resolve().parents[1] / "examples" / "probe_tool_calling.py")
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class ToolProbeTests(unittest.TestCase):
    def test_text_that_looks_like_call_does_not_count(self):
        raw = json.dumps({"output": [{"type": "message", "content": [
            {"type": "output_text", "text": '{"name":"get_temperature"}'}]}]}).encode()
        self.assertEqual(probe.extract_calls("responses", raw, False), [])

    def test_chat_stream_reassembles_arguments(self):
        chunks = [{"index": 0, "id": "call1", "function": {
            "name": "get_temperature", "arguments": '{"city":'}},
            {"index": 0, "function": {"arguments": '"Beijing"}'}}]
        raw = b"".join(("data: " + json.dumps({"choices": [{"index": 0,
            "delta": {"tool_calls": [chunk]}}]}) + "\n\n").encode() for chunk in chunks)
        calls = probe.extract_calls("chat/completions", raw + b"data: [DONE]\n\n", True)
        self.assertEqual(len(calls), 1)
        self.assertTrue(probe.valid_call(calls[0]))

    def test_wrong_city_or_missing_id_rejected(self):
        self.assertFalse(probe.valid_call({"name": "get_temperature",
            "call_id": "a", "arguments": '{"city":"Paris"}'}))
        self.assertFalse(probe.valid_call({"name": "get_temperature",
            "arguments": '{"city":"Beijing"}'}))

    def test_response_stream_final_function(self):
        item = {"type": "function_call", "name": "get_temperature", "call_id": "a",
                "arguments": '{"city":"Beijing"}'}
        raw = ("data: " + json.dumps({"type": "response.completed",
               "response": {"output": [item]}}) + "\n\n").encode()
        self.assertTrue(probe.valid_call(probe.extract_calls("responses", raw, True)[0]))
