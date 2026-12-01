import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "inspect_session", Path(__file__).resolve().parents[1] / "examples" / "inspect_session.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def record(sequence, inputs, outputs):
    return {"sequence": sequence, "request": {"path": "/v1/responses", "body": {"input": inputs}},
            "response": {"sse": {"events": [{"json": {"type": "response.completed",
                           "response": {"output": outputs}}}]}}}


class SummaryTests(unittest.TestCase):
    def test_later_matching_result(self):
        tool = {"type": "custom_tool_call", "id": "item1", "call_id": "call1", "name": "apply_patch"}
        result = {"type": "custom_tool_call_output", "call_id": "call1", "output": "ok"}
        summary = module.summarize([record(2, [result], []), record(1, [], [tool])])
        self.assertTrue(summary["tool_loop_observed"])
        self.assertEqual(summary["unique_tool_call_ids"], 1)

    def test_existing_history_is_not_evidence(self):
        result = {"type": "function_call_output", "call_id": "old", "output": "ok"}
        self.assertFalse(module.summarize([record(1, [result], [])])["tool_loop_observed"])
