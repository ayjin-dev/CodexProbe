"""Terminal B: python examples/tools_quickstart.py"""

import base64
import json

import httpx

from codex_probe import ProxyRecorder


recorder = ProxyRecorder({"backend_url": "http://127.0.0.1:8140/v1"})
endpoint = recorder.start()
received = bytearray()
print(f"Proxy ready: {endpoint}", flush=True)
try:
    with httpx.stream("POST", endpoint + "/responses",
                      json={"model": "mock", "input": "tool-demo", "stream": True},
                      timeout=15, trust_env=False) as response:
        response.raise_for_status()
        for chunk in response.iter_raw():
            received.extend(chunk)
finally:
    calls = recorder.stop()

assert len(calls) == 1, calls
response = calls[0]["response"]
assert response["complete"], calls[0]
assert base64.b64decode(response["body_base64"]) == received
summary = response["sse"]["reconstructed"]
assert summary["warnings"] == [], summary
tools = summary["tool_calls"]
assert len(tools) == 2, tools
assert [t["call_id"] for t in tools] == ["call_001", "call_002"]
assert [t["name"] for t in tools] == ["read_file", "list_files"]
assert [t["arguments_json"] for t in tools] == [{"path": "测试.txt"}, {"directory": "src"}]
assert all(t["arguments_done"] and t["item_done"] for t in tools)
print(json.dumps(summary, ensure_ascii=False, indent=2))
print("PASS: two interleaved tool calls reconstructed without duplicate arguments")
print(f"Log: {recorder.log_path.resolve()}")
