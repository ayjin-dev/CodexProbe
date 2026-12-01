"""HTTP and SSE forwarding with a synchronous lifecycle API."""

import asyncio
import base64
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import socket
import threading
import time
from uuid import uuid4

import httpx
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route
import uvicorn

from .config import Config
from .sse import SSEParser


# Connection-specific headers must not be forwarded to another connection.
HOP_HEADERS = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailer", "transfer-encoding", "upgrade", "host", "content-length",
}


def filtered_headers(headers) -> list[tuple[str, str]]:
    nominated = {
        item.strip().lower()
        for value in headers.get_list("connection")
        for item in value.split(",")
    }
    return [(k, v) for k, v in headers.multi_items()
            if k.lower() not in HOP_HEADERS | nominated]


class ProxyRecorder:
    """One instance represents one session, with HTTP and SSE recording.

    start() blocks until ready. stop() shuts down and returns calls in arrival
    order. Raw bodies are base64 encoded in JSONL for lossless byte recovery.
    """

    def __init__(self, config: dict):
        self.config = Config.parse(config)
        self.calls: list[dict] = []
        self.session_id = uuid4().hex
        self.log_path: Path = self.config.log_dir / f"{self.session_id}.jsonl"
        self._server = None
        self._thread = None
        self._socket = None
        self._used = False
        self._thread_error = None
        self._sequence = 0

    def _make_app(self) -> Starlette:
        @asynccontextmanager
        async def lifespan(app):
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(self.config.read_timeout_s, connect=10),
                follow_redirects=False,
                trust_env=self.config.trust_env,
                # HTTPX otherwise advertises compression even when Codex did
                # not. Preserve the caller's compression negotiation.
                headers={"accept-encoding": "identity"},
            ) as client:
                app.state.client = client
                yield

        return Starlette(routes=[Route("/v1/{path:path}", self._forward,
                                      methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"])],
                         lifespan=lifespan)

    async def _forward(self, request: Request) -> Response:
        self._sequence += 1
        sequence = self._sequence
        body = await request.body()
        try:
            payload = json.loads(body) if body else None
        except (ValueError, UnicodeDecodeError):
            payload = None
        suffix = request.url.path[len("/v1"):]
        target = self.config.backend_url + suffix
        if request.url.query:
            target += "?" + request.url.query
        headers = filtered_headers(httpx.Headers(request.headers.raw))
        if self.config.api_key_env:
            token = os.environ.get(self.config.api_key_env)
            if not token:
                return JSONResponse({"error": f"Missing environment variable: {self.config.api_key_env}"},
                                    status_code=500)
            headers = [(k, v) for k, v in headers if k.lower() != "authorization"]
            headers.append(("authorization", f"Bearer {token}"))
        started = time.perf_counter()
        observed_api = {"/responses": "responses", "/chat/completions": "chat"}.get(suffix)
        warnings = []
        if (self.config.wire_api is not None and observed_api is not None
                and self.config.wire_api != observed_api):
            warnings.append("Declared wire_api differs from request endpoint; forwarded unchanged")
        if (self.config.seed is not None and isinstance(payload, dict) and "seed" in payload
                and payload["seed"] != self.config.seed):
            warnings.append("Configured seed differs from request seed; request forwarded unchanged")
        record = {
            "session_id": self.session_id, "sequence": sequence,
            "backend": {"name": self.config.backend_name, "base_url": self.config.backend_url},
            "request": {"method": request.method, "path": str(request.url.path),
                        "query": request.url.query, "body": payload,
                        "body_base64": base64.b64encode(body).decode("ascii")},
            "response": None, "error": None,
            "protocol": {"configured": self.config.wire_api, "observed": observed_api},
            "reproducibility": {
                "configured_seed": self.config.seed,
                "request_seed": payload.get("seed") if isinstance(payload, dict) else None,
                "seed_injected": False,
            },
            "warnings": warnings,
        }
        streaming = False
        print(f"[call {sequence}] START {request.method} {request.url.path}", flush=True)
        try:
            upstream_request = request.app.state.client.build_request(
                request.method, target, headers=headers, content=body)
            upstream = await request.app.state.client.send(upstream_request, stream=True)
            record["headers_ms"] = (time.perf_counter() - started) * 1000
            print(f"[call {sequence}] HEADERS {upstream.status_code} "
                  f"({(time.perf_counter() - started) * 1000:.0f} ms)", flush=True)
            content_type = upstream.headers.get("content-type", "").lower()
            record["response_metadata"] = {
                "content_type": content_type,
                "content_encoding": upstream.headers.get("content-encoding"),
            }
            requested_stream = isinstance(payload, dict) and payload.get("stream") is True
            # Some account-backend responses contain SSE without the expected
            # content type. Retain streaming for a successful streamed request;
            # explicitly JSON responses continue through the ordinary path.
            if ("text/event-stream" in content_type or
                    (requested_stream and upstream.is_success and "json" not in content_type)):
                streaming = True
                return self._stream_response(upstream, record, started)
            try:
                # aiter_raw avoids HTTPX's automatic content decompression.
                raw = b"".join([part async for part in upstream.aiter_raw()])
                record["response"] = {
                    "status_code": upstream.status_code,
                    "body_base64": base64.b64encode(raw).decode("ascii"),
                    "complete": True,
                }
                response = Response(raw, status_code=upstream.status_code)
                response.raw_headers = [
                    (k.encode("latin-1"), v.encode("latin-1"))
                    for k, v in filtered_headers(upstream.headers)
                ] + [(b"content-length", str(len(raw)).encode("ascii"))]
                return response
            finally:
                await upstream.aclose()
        except httpx.HTTPError as exc:
            record["error"] = {"type": type(exc).__name__}
            return JSONResponse({"error": "Upstream transport failed; inspect the session log."},
                                status_code=502)
        finally:
            if not streaming:
                self._save(record, started)

    def _save(self, record: dict, started: float) -> None:
        record["total_ms"] = (time.perf_counter() - started) * 1000
        self.calls.append(record)
        with self.log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        status = (record.get("response") or {}).get("status_code", "transport-error")
        print(f"[call {record['sequence']}] {record['request']['method']} "
              f"{record['request']['path']} -> {status} "
              f"({record['total_ms']:.0f} ms)", flush=True)

    def _stream_response(self, upstream, record: dict, started: float) -> Response:
        async def relay():
            raw = bytearray()
            parser = SSEParser()
            eof = False
            # Compressed SSE remains faithfully relayed and captured, but this
            # milestone only parses identity-encoded streams.
            parse_enabled = upstream.headers.get("content-encoding", "identity") == "identity"
            record["response"] = {"status_code": upstream.status_code, "complete": False}
            try:
                async for chunk in upstream.aiter_raw():
                    if not raw:
                        record["first_byte_ms"] = (time.perf_counter() - started) * 1000
                        print(f"[call {record['sequence']}] FIRST BYTE "
                              f"({record['first_byte_ms']:.0f} ms)", flush=True)
                    raw.extend(chunk)
                    if parse_enabled:
                        previous_events = len(parser.events)
                        parser.feed(chunk)
                        for event in parser.events[previous_events:]:
                            elapsed_ms = (time.perf_counter() - started) * 1000
                            event["received_ms"] = elapsed_ms
                            data = event.get("json")
                            if isinstance(data, dict) and "first_delta_ms" not in record and (
                                data.get("type", "").endswith(".delta")
                            ):
                                record["first_delta_ms"] = elapsed_ms
                                print(f"[call {record['sequence']}] FIRST DELTA "
                                      f"({elapsed_ms:.0f} ms)", flush=True)
                            if isinstance(data, dict) and data.get("type") in {
                                "response.completed", "response.failed", "response.incomplete"
                            }:
                                record["terminal_event_ms"] = elapsed_ms
                                print(f"[call {record['sequence']}] {data['type']} "
                                      f"({elapsed_ms:.0f} ms)", flush=True)
                    yield chunk
                eof = True
            except BaseException as exc:
                record["error"] = {"type": type(exc).__name__}
                raise
            finally:
                try:
                    await upstream.aclose()
                finally:
                    record["response"].update({
                        "body_base64": base64.b64encode(raw).decode("ascii"),
                        "complete": eof,
                        "sse": parser.finish() if parse_enabled else None,
                        "parse_note": None if parse_enabled else "Compressed SSE parsing not implemented",
                    })
                    self._save(record, started)

        response = StreamingResponse(relay(), status_code=upstream.status_code)
        response.raw_headers = [(k.encode("latin-1"), v.encode("latin-1"))
                                for k, v in filtered_headers(upstream.headers)]
        return response

    def start(self) -> str:
        """Start once and return the /v1 endpoint after startup succeeds."""
        if self._used:
            raise RuntimeError("Create a new ProxyRecorder for each session")
        self.config.log_dir.mkdir(parents=True, exist_ok=True)
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind((self.config.listen_host, self.config.listen_port))
            sock.listen(128)
        except BaseException:
            sock.close()
            raise
        self._socket = sock
        self._used = True
        self._server = uvicorn.Server(uvicorn.Config(
            self._make_app(), log_level="warning", timeout_graceful_shutdown=5,
            loop="asyncio", http="h11", ws="none", lifespan="on"))

        def run():
            try:
                asyncio.run(self._server.serve(sockets=[sock]))
            except BaseException as exc:
                self._thread_error = exc

        self._thread = threading.Thread(target=run, name="codex-probe", daemon=True)
        self._thread.start()
        deadline = time.monotonic() + 10
        while not self._server.started:
            if not self._thread.is_alive():
                sock.close()
                raise RuntimeError("Proxy startup failed") from self._thread_error
            if time.monotonic() >= deadline:
                self._server.should_exit = True
                sock.close()
                raise TimeoutError(
                    "Proxy startup timed out. Check whether this Python environment "
                    "can create an asyncio event loop and local sockets."
                )
            time.sleep(0.01)
        return f"http://{self.config.listen_host}:{self.config.listen_port}/v1"

    def stop(self) -> list[dict]:
        """Gracefully stop the server and return calls in arrival order."""
        if self._server:
            self._server.should_exit = True
        if self._thread:
            self._thread.join(timeout=10)
            if self._thread.is_alive():
                raise TimeoutError("Proxy shutdown timed out")
        if self._socket:
            self._socket.close()
        return sorted(self.calls, key=lambda item: item["sequence"])
