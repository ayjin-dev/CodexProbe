"""Run after starting mock_backend.py; demonstrates visible incremental output."""

import base64
import time

import httpx

from codex_probe import ProxyRecorder
from codex_probe.sse import SSEParser


recorder = ProxyRecorder({"backend_url": "http://127.0.0.1:8140/v1"})
endpoint = recorder.start()
parser = SSEParser()
received = bytearray()
started = time.perf_counter()
print(f"Proxy ready: {endpoint}", flush=True)
try:
    with httpx.stream("POST", endpoint + "/responses",
                      json={"model": "mock", "input": "你好", "stream": True},
                      trust_env=False, timeout=15) as response:
        response.raise_for_status()
        shown = 0
        for chunk in response.iter_raw():
            received.extend(chunk)
            parser.feed(chunk)
            for event in parser.events[shown:]:
                data = event.get("json", {})
                if "delta" in data:
                    print(f"[{time.perf_counter()-started:.2f}s] delta: {data['delta']}", flush=True)
            shown = len(parser.events)
finally:
    calls = recorder.stop()

assert len(calls) == 1, calls
result = calls[0]["response"]
assert result["complete"], calls[0]
assert base64.b64decode(result["body_base64"]) == received
assert result["sse"]["terminal_seen"]
assert result["sse"]["final_response"]["output_text"] == "你好，流式代理！"
assert not result["sse"]["unfinished_event"]
print("PASS: streaming bytes match the log and final response is reconstructed")
print(f"Recorded SSE events: {len(result['sse']['events'])}")
print(f"Log: {recorder.log_path.resolve()}")
