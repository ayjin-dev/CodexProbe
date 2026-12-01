"""Exercise the actual ASGI forwarding route without real sockets or API calls."""

import base64
import asyncio
import json
from pathlib import Path
import tempfile
import unittest
import selectors

import httpx

from codex_probe import ProxyRecorder


class BytesStream(httpx.AsyncByteStream):
    def __init__(self, data):
        self.data = data

    async def __aiter__(self):
        for offset in range(0, len(self.data), 7):
            yield self.data[offset:offset + 7]


class MemorySelector(selectors.SelectSelector):
    """These transports never register sockets; fail if a test accidentally does."""

    def select(self, timeout=None):
        if self.get_map():
            raise AssertionError("In-memory forwarding test attempted real I/O")
        return []


class MemoryLoop(asyncio.SelectorEventLoop):
    """No wakeup socket: all tasks run on one thread against memory transports."""

    def __init__(self):
        super().__init__(selector=MemorySelector())

    def _make_self_pipe(self):
        pass

    def _close_self_pipe(self):
        pass

    def _write_to_self(self):
        pass


class CompatibilityPassthroughTests(unittest.TestCase):
    def run_forward(self, *args, **kwargs):
        with asyncio.Runner(loop_factory=MemoryLoop) as runner:
            return runner.run(self.forward(*args, **kwargs))

    async def forward(self, path, body, *, wire_api="responses", seed=42, streaming=False):
        captured = []
        raw_response = (b'data: {"type":"response.completed","response":{"output":[]}}\n\n'
                        if streaming else b'{ "ok": true, "value": "unchanged" }')

        async def backend(request):
            captured.append((str(request.url), await request.aread()))
            return httpx.Response(200, headers={"content-type":
                "text/event-stream" if streaming else "application/json"},
                stream=BytesStream(raw_response))

        with tempfile.TemporaryDirectory() as directory:
            recorder = ProxyRecorder({"backend_url": "http://mock/v1", "wire_api": wire_api,
                                      "seed": seed, "log_dir": directory})
            app = recorder._make_app()
            async with httpx.AsyncClient(transport=httpx.MockTransport(backend), trust_env=False) as upstream:
                app.state.client = upstream
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                             base_url="http://recorder", trust_env=False) as client:
                    response = await client.post(path, content=body,
                                                 headers={"content-type": "application/json"})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.content, raw_response)
            self.assertEqual(captured[0][1], body)
            record = recorder.calls[0]
            self.assertEqual(base64.b64decode(record["request"]["body_base64"]), body)
            self.assertEqual(base64.b64decode(record["response"]["body_base64"]), raw_response)
            self.assertEqual(json.loads(Path(recorder.log_path).read_text(encoding="utf-8")), record)
            return record, captured[0][0]

    def test_seed_is_not_injected_into_responses_request(self):
        record, target = self.run_forward("/v1/responses?debug=1",
                                            b'{ "model": "test", "input": "hello" }')
        self.assertEqual(target, "http://mock/v1/responses?debug=1")
        self.assertNotIn("seed", record["request"]["body"])
        self.assertEqual(record["reproducibility"],
                         {"configured_seed": 42, "request_seed": None, "seed_injected": False})
        self.assertEqual(record["protocol"], {"configured": "responses", "observed": "responses"})

    def test_explicit_request_seed_is_preserved_even_if_different(self):
        record, target = self.run_forward("/v1/chat/completions",
            b'{ "seed": 7, "messages": [], "stream": false }', wire_api="chat_completions")
        self.assertEqual(target, "http://mock/v1/chat/completions")
        self.assertEqual(record["reproducibility"]["request_seed"], 7)
        self.assertEqual(record["reproducibility"]["configured_seed"], 42)
        self.assertEqual(record["protocol"]["configured"], "chat")

    def test_protocol_mismatch_warns_without_rerouting(self):
        record, target = self.run_forward("/v1/chat/completions", b'{"messages":[]}',
                                            wire_api="responses")
        self.assertEqual(target, "http://mock/v1/chat/completions")
        self.assertTrue(record["warnings"])
        self.assertEqual(record["protocol"]["observed"], "chat")

    def test_non_model_endpoint_has_no_false_protocol_warning(self):
        record, _ = self.run_forward("/v1/models", b'{}')
        self.assertIsNone(record["protocol"]["observed"])
        self.assertEqual(record["warnings"], [])

    def test_streaming_body_and_capture_remain_unchanged(self):
        record, _ = self.run_forward("/v1/responses", b'{"stream":true,"input":"hello"}',
                                        streaming=True)
        self.assertTrue(record["response"]["complete"])
        self.assertTrue(record["response"]["sse"]["terminal_seen"])
