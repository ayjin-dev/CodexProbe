"""Test Ollama's native tool parser with a generation-format constraint.

This is a backend experiment, not a Codex fix. No tools are executed and no
plain-text JSON is promoted into a tool call. Native responses are recorded.
"""

import argparse
import json

import httpx

from codex_probe import ProxyRecorder
from experiments.probe_tool_calling import FUNCTION, PROMPT


# Based on the upstream collaborator's reproduction in ollama/ollama#14967.
# This constrains generated text at the backend; it is not a JSON repair pass.
FORMAT = {
    "type": "string",
    "pattern": r'^<tool_call>\n\{"name": "[^"]*", "arguments": .*?\}\n</tool_call>$',
}


def valid_native_call(call):
    function = call.get("function", {})
    return (function.get("name") == FUNCTION["name"]
            and function.get("arguments") == {"city": "Beijing"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="qwen-codex-local")
    parser.add_argument("--repeat", type=int, choices=range(1, 6), default=3)
    args = parser.parse_args()
    recorder = ProxyRecorder({"backend_url": "http://127.0.0.1:11434",
                              "backend_name": "ollama-native-constraint-experiment",
                              "listen_port": 8138, "read_timeout_s": 120})
    endpoint = recorder.start()
    results = []
    try:
        with httpx.Client(timeout=130, trust_env=False) as client:
            for constrained in (False, True):
                for trial in range(1, args.repeat + 1):
                    payload = {"model": args.model, "stream": False,
                               "messages": [{"role": "user", "content": PROMPT}],
                               "tools": [{"type": "function", "function": FUNCTION}],
                               "options": {"temperature": 0, "seed": trial, "num_predict": 256}}
                    if constrained:
                        payload["format"] = FORMAT
                    result = {"constrained": constrained, "trial": trial}
                    print(f"Testing constrained={constrained}, trial={trial}", flush=True)
                    try:
                        # /v1 is the recorder prefix; upstream suffix is /api/chat.
                        response = client.post(endpoint + "/api/chat", json=payload)
                        result["status"] = response.status_code
                        response.raise_for_status()
                        data = response.json()
                        message = data.get("message", {})
                        calls = message.get("tool_calls") or []
                        result.update(structured_calls=len(calls),
                                      valid_expected_call=len(calls) == 1 and valid_native_call(calls[0]),
                                      content=message.get("content"),
                                      tool_calls=calls,
                                      done=data.get("done"), done_reason=data.get("done_reason"))
                    except (httpx.HTTPError, ValueError, TypeError) as exc:
                        result["error"] = f"{type(exc).__name__}: {exc}"
                    results.append(result)
                    print(json.dumps(result, ensure_ascii=False), flush=True)
    finally:
        recorder.stop()
        print("Raw log:", recorder.log_path.resolve())
    for constrained in (False, True):
        group = [row for row in results if row["constrained"] == constrained]
        print(f"constrained={constrained}: "
              f"{sum(bool(row.get('valid_expected_call')) for row in group)}/{len(group)} valid")
    print("Native API experiment only. Codex Responses/tool replay must be validated separately.")


if __name__ == "__main__":
    main()
