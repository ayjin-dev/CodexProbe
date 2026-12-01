import importlib.util
from pathlib import Path
import unittest
import re

spec = importlib.util.spec_from_file_location(
    "qwen_adapter", Path(__file__).resolve().parents[1] / "examples" / "qwen_tool_adapter.py")
adapter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter)


class AdapterTests(unittest.TestCase):
    def request(self):
        return {"input": [{"role": "user", "content": "execute echo"}],
                "tools": [{"type": "function", "name": "exec_command"},
                          {"type": "namespace", "name": "other"}]}

    def test_first_round_constrained_without_mutating_original(self):
        original = self.request()
        changed, phase = adapter.adapt_payload(original)
        self.assertEqual(phase, "constrained-command")
        self.assertEqual(len(changed["tools"]), 1)
        self.assertEqual(changed["text"]["format"]["type"], "json_schema")
        self.assertNotIn("text", original)
        self.assertEqual(len(original["tools"]), 2)

    def test_tool_result_releases_constraint(self):
        original = self.request()
        original["input"].append({"type": "function_call_output", "call_id": "a", "output": "ok"})
        changed, phase = adapter.adapt_payload(original)
        self.assertEqual(phase, "final-answer")
        self.assertEqual(changed["tools"], [])
        self.assertNotIn("text", changed)

    def test_new_user_after_old_result_is_new_round(self):
        original = self.request()
        original["input"].insert(0, {"type": "function_call_output", "output": "old"})
        self.assertEqual(adapter.adapt_payload(original)[1], "constrained-command")

    def test_refuses_incompatible_request(self):
        for field, value in [("tools", []), ("tool_choice", "none"),
                             ("text", {"format": {"type": "json_schema"}})]:
            original = self.request()
            original[field] = value
            with self.assertRaises(ValueError):
                adapter.adapt_payload(original)

    def test_multi_round_accepts_tool_or_final(self):
        original = self.request()
        original["input"].extend([
            {"type": "function_call", "name": "exec_command", "call_id": "a"},
            {"type": "function_call_output", "call_id": "a", "output": "tests failed"}])
        changed, phase = adapter.adapt_payload(original, multi_round=True)
        self.assertEqual(phase, "multi-round-1")
        schema = changed["text"]["format"]["schema"]
        pattern = schema["anyOf"][0]["pattern"]
        self.assertIsNotNone(re.fullmatch(pattern,
            '<tool_call>\n{"name": "exec_command", "arguments": {"cmd": "python -m unittest"}}\n</tool_call>'))
        self.assertIsNotNone(re.fullmatch(schema["anyOf"][-1]["pattern"], '<final_answer>done</final_answer>'))
        self.assertIsNone(re.fullmatch(pattern, '{"name":"exec_command"}'))
        self.assertEqual(len(original["input"]), 3)

    def test_multi_round_budget_forces_final_not_another_command(self):
        original = self.request()
        original["input"].append({"type": "function_call", "call_id": "a"})
        changed, phase = adapter.adapt_payload(original, multi_round=True, max_tool_rounds=1)
        self.assertEqual(changed["tools"], [])
        self.assertTrue(phase.endswith("final-only"))
        pattern = changed["text"]["format"]["schema"]["pattern"]
        self.assertIsNone(re.fullmatch(pattern,
            '<tool_call>\n{"name": "exec_command", "arguments": {}}\n</tool_call>'))

    def test_multi_round_preserves_auxiliary_structured_request(self):
        original = self.request()
        original["text"] = {"format": {"type": "json_schema", "schema": {"type": "object"}}}
        changed, phase = adapter.adapt_payload(original, multi_round=True)
        self.assertEqual(changed, original)
        self.assertEqual(phase, "auxiliary-passthrough")

    def test_multi_round_excludes_permission_parameters(self):
        original = self.request()
        original["tools"][0]["parameters"] = {"type": "object", "properties": {
            "cmd": {"type": "string"}, "sandbox_permissions": {"type": "string"},
            "justification": {"type": "string"}}}
        changed, _ = adapter.adapt_payload(original, multi_round=True)
        parameters = changed["tools"][0]["parameters"]
        self.assertEqual(set(parameters["properties"]), {"cmd"})
        self.assertFalse(parameters["additionalProperties"])
        self.assertIn("sandbox_permissions", original["tools"][0]["parameters"]["properties"])

    def test_polling_requires_real_session_not_chunk_id(self):
        original = self.request()
        original["tools"].append({"type": "function", "name": "write_stdin"})
        original["input"].append({"type": "function_call_output",
            "output": "Chunk ID: a31edb\nProcess exited with code 1"})
        changed, _ = adapter.adapt_payload(original, multi_round=True)
        self.assertNotIn("write_stdin", [tool["name"] for tool in changed["tools"]])
        original["input"][-1]["output"] = "Process running with session ID 1234"
        changed, _ = adapter.adapt_payload(original, multi_round=True)
        self.assertIn("write_stdin", [tool["name"] for tool in changed["tools"]])

    def test_fixture_gate_uses_actual_test_result(self):
        original = self.request()
        original["input"].append({"type": "function_call_output", "output":
            "Process exited with code 1\nRan 4 tests in 0.003s\nFAILED (failures=3)"})
        changed, _ = adapter.adapt_payload(original, multi_round=True, require_passing_tests=True)
        self.assertEqual(len(changed["text"]["format"]["schema"]["anyOf"]), 1)
        original["input"].append({"type": "function_call_output", "output":
            "Process exited with code 0\nRan 4 tests in 0.003s\n\nOK\n"})
        changed, _ = adapter.adapt_payload(original, multi_round=True, require_passing_tests=True)
        self.assertEqual(len(changed["text"]["format"]["schema"]["anyOf"]), 2)

    def test_fixture_budget_exhaustion_reports_failure(self):
        original = self.request()
        original["input"].extend([
            {"type": "function_call", "call_id": "a", "name": "exec_command"},
            {"type": "function_call_output", "call_id": "a", "output":
             "Process exited with code 1\nRan 4 tests in 0.003s\nFAILED (failures=3)"}])
        with self.assertRaisesRegex(ValueError, "Task incomplete"):
            adapter.adapt_payload(original, multi_round=True, max_tool_rounds=1,
                                  require_passing_tests=True)
