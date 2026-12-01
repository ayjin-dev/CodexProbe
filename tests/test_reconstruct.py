import copy
import json
import unittest

from codex_probe.reconstruct import reconstruct_tools
from codex_probe.sse import SSEParser


def event(kind, **fields):
    return {"json": {"type": kind, **fields}}


def added(index, identity):
    return event("response.output_item.added", output_index=index, item={
        "type": "function_call", "id": identity, "call_id": "call_" + identity,
        "name": "tool_" + identity, "arguments": ""})


class ReconstructionTests(unittest.TestCase):
    def test_interleaving_snapshots_and_byte_splits(self):
        events = [added(0, "a"), added(1, "b")]
        for index, identity, delta in [(0, "a", '{"x":'), (1, "b", '{"y":'),
                                       (0, "a", '"你好"}'), (1, "b", '2}')]:
            events.append(event("response.function_call_arguments.delta",
                                output_index=index, item_id=identity, delta=delta))
        for index, identity, arguments in [(0, "a", '{"x":"你好"}'), (1, "b", '{"y":2}')]:
            events.append(event("response.function_call_arguments.done", output_index=index,
                                item_id=identity, arguments=arguments))
            item = copy.deepcopy(events[index]["json"]["item"])
            item.update(arguments=arguments, status="completed")
            events.append(event("response.output_item.done", output_index=index, item=item))
        expected = reconstruct_tools(events)
        self.assertEqual(expected["warnings"], [])
        self.assertEqual([c["arguments_json"] for c in expected["tool_calls"]],
                         [{"x": "你好"}, {"y": 2}])
        raw = b"".join(("data: " + json.dumps(e["json"], ensure_ascii=False) + "\n\n").encode()
                       for e in events)
        parser = SSEParser()
        for byte in raw:
            parser.feed(bytes([byte]))
        self.assertEqual(parser.finish()["reconstructed"], expected)

    def test_partial_arguments_not_parsed(self):
        result = reconstruct_tools([added(0, "a"), event(
            "response.function_call_arguments.delta", output_index=0, item_id="a", delta='{"x":')])
        self.assertFalse(result["tool_calls"][0]["arguments_done"])
        self.assertIsNone(result["tool_calls"][0]["arguments_json"])

    def test_mismatch_and_invalid_json_are_visible(self):
        result = reconstruct_tools([added(0, "a"), event(
            "response.function_call_arguments.delta", output_index=0, item_id="wrong", delta="bad"),
            event("response.function_call_arguments.done", output_index=0, item_id="a", arguments="{")])
        self.assertTrue(result["warnings"])
        self.assertIsNotNone(result["tool_calls"][0]["arguments_json_error"])

    def test_final_snapshot_only(self):
        result = reconstruct_tools([event("response.completed", response={"output": [{
            "type": "function_call", "id": "a", "call_id": "call_a", "name": "tool_a",
            "arguments": "{}", "status": "completed"}]})])
        self.assertEqual(result["tool_calls"][0]["arguments_json"], {})


if __name__ == "__main__":
    unittest.main()
