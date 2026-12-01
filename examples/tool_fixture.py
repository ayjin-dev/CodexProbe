"""Synthetic Responses events shared by mock and offline checks; no tool executes."""

import json


def tool_events():
    items = [
        {"id": "fc_001", "type": "function_call", "call_id": "call_001",
         "name": "read_file", "arguments": "", "status": "in_progress"},
        {"id": "fc_002", "type": "function_call", "call_id": "call_002",
         "name": "list_files", "arguments": "", "status": "in_progress"},
    ]
    args = ['{"path":"测试.txt"}', '{"directory":"src"}']
    events = []
    for index, item in enumerate(items):
        events.append({"type": "response.output_item.added", "output_index": index,
                       "item": dict(item)})
    # Interleave calls so a single shared argument buffer would fail.
    for part in range(2):
        for index, item in enumerate(items):
            midpoint = len(args[index]) // 2
            delta = args[index][:midpoint] if part == 0 else args[index][midpoint:]
            events.append({"type": "response.function_call_arguments.delta",
                           "output_index": index, "item_id": item["id"], "delta": delta})
    for index, item in enumerate(items):
        events.append({"type": "response.function_call_arguments.done", "output_index": index,
                       "item_id": item["id"], "arguments": args[index]})
        item.update(arguments=args[index], status="completed")
        events.append({"type": "response.output_item.done", "output_index": index,
                       "item": dict(item)})
    events.append({"type": "response.completed", "response": {
        "id": "resp_tools", "status": "completed", "output": items}})
    for sequence, event in enumerate(events):
        event["sequence_number"] = sequence
    return events


def encode_event(event):
    return ("event: " + event["type"] + "\ndata: " +
            json.dumps(event, ensure_ascii=False) + "\n\n").encode("utf-8")
