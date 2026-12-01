"""Summarize a session without printing prompts, arguments or tool outputs.

Usage: python examples/inspect_session.py logs/<session>.jsonl
This checks observed wire evidence; it does not prove filesystem correctness.
"""

import argparse
from collections import Counter
import json
from pathlib import Path


def summarize(records):
    calls = sorted(records, key=lambda r: r["sequence"])
    issued = {}
    matched = set()
    names = Counter()
    response_count = 0
    completed_count = 0
    for record in calls:
        if not record["request"]["path"].endswith("/responses"):
            continue
        response_count += 1
        payload = record["request"].get("body") or {}
        inputs = payload.get("input", []) if isinstance(payload, dict) else []
        for item in inputs if isinstance(inputs, list) else []:
            if not isinstance(item, dict):
                continue
            # A matching result must appear in a later HTTP request, not merely
            # be present in the same request's pre-existing conversation.
            identity = item.get("call_id")
            if item.get("type") in {"function_call_output", "custom_tool_call_output"}:
                if identity in issued and issued[identity] < record["sequence"]:
                    matched.add(identity)
        sse = (record.get("response") or {}).get("sse") or {}
        items = {}
        for event in sse.get("events", []):
            data = event.get("json") or {}
            if not isinstance(data, dict):
                continue
            if data.get("type") == "response.output_item.done":
                item = data.get("item", {})
                if isinstance(item, dict):
                    items[item.get("id", str(data.get("output_index")))] = item
            if data.get("type") == "response.completed":
                completed_count += 1
                for index, item in enumerate(data.get("response", {}).get("output", [])):
                    if isinstance(item, dict):
                        items[item.get("id", str(index))] = item
        for item in items.values():
            if item.get("type") in {"function_call", "custom_tool_call"}:
                identity = item.get("call_id")
                if identity:
                    issued.setdefault(identity, record["sequence"])
                    names[item.get("name", "unnamed")] += 1
    return {
        "model_requests": response_count,
        "completed_response_events": completed_count,
        "unique_tool_call_ids": len(issued),
        "tool_names": dict(names),
        "tool_results_matched_in_later_requests": len(matched),
        "tool_loop_observed": bool(matched),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("log", type=Path)
    args = parser.parse_args()
    records = [json.loads(line) for line in args.log.read_text(encoding="utf-8").splitlines()
               if line.strip()]
    print(json.dumps(summarize(records), ensure_ascii=False, indent=2))
    print("This summary does not execute tests or verify the edited files.")


if __name__ == "__main__":
    main()
