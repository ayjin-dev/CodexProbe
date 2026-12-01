"""Responses function-call reconstruction from recorded SSE data events.

This milestone supports function_call, not arbitrary custom/built-in tools.
Final snapshots replace delta buffers; they must never be appended to them.
"""

import json


def reconstruct_tools(events: list[dict]) -> dict:
    """Return ordered function calls plus non-fatal consistency warnings."""
    calls: dict[int, dict] = {}
    warnings: list[str] = []

    def snapshot(index, item, done=False):
        if not isinstance(index, int) or not isinstance(item, dict):
            return
        if item.get("type") != "function_call":
            return
        call = calls.setdefault(index, {
            "output_index": index, "item_id": None, "call_id": None,
            "name": None, "arguments": "", "arguments_done": False,
            "item_done": False,
        })
        for source, target in [("id", "item_id"), ("call_id", "call_id"), ("name", "name")]:
            if source in item:
                if call[target] is not None and call[target] != item[source]:
                    warnings.append(f"output {index}: conflicting {target}")
                call[target] = item[source]
        if "arguments" in item:
            if done and call["arguments"] and call["arguments"] != item["arguments"]:
                warnings.append(f"output {index}: arguments differ from final snapshot")
            call["arguments"] = item["arguments"]
        if done:
            call["arguments_done"] = True
            call["item_done"] = True

    for event in events:
        data = event.get("json")
        if not isinstance(data, dict):
            continue
        kind = data.get("type", "")
        if kind in {"response.output_item.added", "response.output_item.done"}:
            snapshot(data.get("output_index"), data.get("item"), kind.endswith(".done"))
        elif kind in {"response.function_call_arguments.delta", "response.function_call_arguments.done"}:
            index = data.get("output_index")
            call = calls.get(index)
            if call is None:
                warnings.append(f"output {index}: argument event without function-call item")
                continue
            if data.get("item_id") != call["item_id"]:
                warnings.append(f"output {index}: item_id mismatch; event not applied")
                continue
            if kind.endswith(".delta"):
                if call["arguments_done"]:
                    warnings.append(f"output {index}: delta after arguments.done; event not applied")
                else:
                    call["arguments"] += data["delta"]
            else:
                if call["arguments"] != data["arguments"]:
                    warnings.append(f"output {index}: delta arguments differ from arguments.done")
                call["arguments"] = data["arguments"]
                call["arguments_done"] = True
        elif kind in {"response.completed", "response.incomplete", "response.failed"}:
            response = data.get("response", {})
            for index, item in enumerate(response.get("output", [])):
                # Failed/incomplete responses must not mark partial items done.
                snapshot(index, item, item.get("status") == "completed")

    result = []
    for index in sorted(calls):
        call = calls[index]
        call["arguments_json"] = None
        call["arguments_json_error"] = None
        if call["arguments_done"]:
            try:
                call["arguments_json"] = json.loads(call["arguments"])
            except (ValueError, TypeError) as exc:
                call["arguments_json_error"] = str(exc)
        result.append(call)
    return {"tool_calls": result, "warnings": warnings}
