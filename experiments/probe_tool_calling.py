"""Compare one ordinary function on both local Ollama APIs, with/without SSE.

No tool is executed. Raw requests/responses are retained by ProxyRecorder.
"""

import argparse
import json
import sys

import httpx

from codex_probe import ProxyRecorder
from codex_probe.sse import SSEParser


FUNCTION = {
    "name": "get_temperature",
    "description": "Get the current temperature for a city.",
    "parameters": {"type": "object", "properties": {
        "city": {"type": "string"}}, "required": ["city"],
        "additionalProperties": False},
}
PROMPT = ("Use get_temperature to obtain the current temperature in Beijing. "
          "Call the provided tool with city exactly Beijing. Do not guess the temperature.")


def extract_calls(path, raw, streaming):
    """Only protocol tool objects count; never parse JSON from assistant text."""
    if not streaming:
        payload = json.loads(raw)
        if path == "responses":
            return [item for item in payload.get("output", [])
                    if item.get("type") == "function_call"]
        calls = []
        for choice in payload.get("choices", []):
            for item in choice.get("message", {}).get("tool_calls", []):
                calls.append({"call_id": item.get("id"), **item.get("function", {})})
        return calls
    parser = SSEParser()
    parser.feed(raw)
    parsed = parser.finish()
    if path == "responses":
        final = parsed.get("final_response")
        if final is not None:
            return [item for item in final.get("output", [])
                    if item.get("type") == "function_call"]
        return [event["json"]["item"] for event in parsed["events"]
                if isinstance(event.get("json"), dict)
                and event["json"].get("type") == "response.output_item.done"
                and event["json"].get("item", {}).get("type") == "function_call"]
    calls = {}
    for event in parsed["events"]:
        data = event.get("json")
        if not isinstance(data, dict):
            continue
        for choice in data.get("choices", []):
            for item in choice.get("delta", {}).get("tool_calls", []):
                key = (choice.get("index", 0), item.get("index", 0))
                call = calls.setdefault(key, {"call_id": None, "name": "", "arguments": ""})
                if item.get("id"):
                    call["call_id"] = item["id"]
                function = item.get("function", {})
                call["name"] += function.get("name") or ""
                call["arguments"] += function.get("arguments") or ""
    return list(calls.values())


def valid_call(call):
    try:
        arguments = call.get("arguments", "")
        if isinstance(arguments, str):
            arguments = json.loads(arguments)
        return bool(call.get("call_id")) and call.get("name") == FUNCTION["name"] and arguments == {"city": "Beijing"}
    except (ValueError, TypeError):
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="qwen-codex-local")
    parser.add_argument("--explicit-markers", action="store_true",
                        help="Repeat the model template's tool_call delimiters in the prompt")
    parser.add_argument("--constrained", action="store_true",
                        help="Test the native workaround via OpenAI JSON-schema format fields")
    parser.add_argument("--multi-format", action="store_true",
                        help="Preflight the revised call-or-final schema; no tools execute")
    args = parser.parse_args()
    prompt = PROMPT
    if args.explicit_markers:
        prompt += (' For the tool call, use the exact wrapper required by your template: '
                   '<tool_call>{"name":"get_temperature","arguments":{"city":"Beijing"}}'
                   '</tool_call>. Include both tags, with no other text.')
    recorder = ProxyRecorder({"backend_url": "http://127.0.0.1:11434/v1",
                              "backend_name": "local-ollama-tool-comparison",
                              "listen_port": 8137, "read_timeout_s": 600})
    try:
        endpoint = recorder.start()
    except (OSError, RuntimeError, TimeoutError) as exc:
        print(f"Recorder startup failed: {exc}")
        return 2
    results = []
    try:
        with httpx.Client(trust_env=False, timeout=600) as client:
            for path in ("chat/completions", "responses"):
                for streaming in (False, True):
                    payload = {"model": args.model, "stream": streaming, "tool_choice": "auto"}
                    if path == "responses":
                        payload.update(input=prompt, tools=[{"type": "function", **FUNCTION}])
                    else:
                        payload.update(messages=[{"role": "user", "content": prompt}],
                                       tools=[{"type": "function", "function": FUNCTION}])
                    if args.constrained or args.multi_format:
                        schema = {
                            "type": "string",
                            "pattern": r'^<tool_call>\n\{"name": "[^"]*", "arguments": .*?\}\n</tool_call>$',
                        }
                        if args.multi_format:
                            from experiments.qwen_tool_adapter import multi_round_schema
                            schema = multi_round_schema([FUNCTION["name"]])
                        if path == "responses":
                            payload["text"] = {"format": {
                                "type": "json_schema", "name": "tool_call_format", "schema": schema}}
                        else:
                            payload["response_format"] = {"type": "json_schema", "json_schema": {
                                "name": "tool_call_format", "schema": schema}}
                    result = {"path": path, "stream": streaming}
                    print(f"Testing {path}, stream={streaming}", flush=True)
                    try:
                        response = client.post(endpoint + "/" + path, json=payload)
                        result["status"] = response.status_code
                        if response.is_success:
                            calls = extract_calls(path, response.content, streaming)
                            result.update(structured_calls=len(calls),
                                          valid_expected_call=len(calls) == 1 and valid_call(calls[0]))
                        else:
                            result["error_preview"] = response.text[:1000]
                    except (httpx.HTTPError, ValueError, TypeError, KeyError) as exc:
                        result["error"] = f"{type(exc).__name__}: {exc}"
                    results.append(result)
                    print(json.dumps(result), flush=True)
    finally:
        recorder.stop()
        print("Raw session log:", recorder.log_path.resolve())
    print(json.dumps({"model": args.model, "explicit_markers": args.explicit_markers,
                      "constrained": args.constrained,
                      "multi_format": args.multi_format,
                      "results": results}, indent=2))
    print("No tool executed. This tests a single function, not a Codex tool loop.")
    return 0 if all(result.get("valid_expected_call") for result in results) else 1


if __name__ == "__main__":
    sys.exit(main())
