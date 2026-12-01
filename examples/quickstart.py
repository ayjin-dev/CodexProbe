"""Terminal B: python examples/quickstart.py (mock backend must be running)."""

import base64
import json

import httpx

from codex_probe import ProxyRecorder


recorder = ProxyRecorder({
    "backend_url": "http://127.0.0.1:8140/v1",
    "backend_name": "local-mock",
    "listen_port": 8135,
    "log_dir": "locallogs",
})
endpoint = recorder.start()
print(f"Proxy ready: {endpoint}")
# Deliberate whitespace and Unicode help detect accidental reserialization.
body = '{ "model": "mock", "input": "你好", "stream": false }'.encode("utf-8")
try:
    response = httpx.post(
        endpoint + "/responses?debug=1", content=body,
        headers={"Content-Type": "application/json"}, trust_env=False,
    )
    response.raise_for_status()
    result = response.json()
    assert result["backend"] == "local-mock", result
    assert base64.b64decode(result["received_base64"]) == body
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print("PASS: upstream received exactly the original request bytes")
finally:
    calls = recorder.stop()
    print(f"Recorded calls: {len(calls)}")
    print(f"Log: {recorder.log_path.resolve()}")
