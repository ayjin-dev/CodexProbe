"""Terminal A: python examples/mock_backend.py"""

import base64
import asyncio
import json

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, StreamingResponse
from starlette.routing import Route
import uvicorn
from tool_fixture import tool_events, encode_event


async def echo(request: Request):
    body = await request.body()
    payload = json.loads(body)
    if payload.get("stream") and payload.get("input") == "tool-demo":
        async def tools():
            for event in tool_events():
                raw = encode_event(event)
                for offset in range(0, len(raw), 7):
                    yield raw[offset:offset + 7]
                await asyncio.sleep(0.1)
        return StreamingResponse(tools(), media_type="text/event-stream")
    if json.loads(body).get("stream"):
        async def events():
            for text in ["你好", "，", "流式代理！"]:
                data = {"type": "response.output_text.delta", "delta": text}
                event = ("event: response.output_text.delta\r\n" +
                         "data: " + json.dumps(data, ensure_ascii=False) + "\r\n\r\n").encode("utf-8")
                # Deliberately split even inside UTF-8 characters / SSE lines.
                for offset in range(0, len(event), 7):
                    yield event[offset:offset + 7]
                await asyncio.sleep(0.7)
            final = {"type": "response.completed", "response": {
                "id": "mock-001", "output_text": "你好，流式代理！"}}
            yield ("event: response.completed\ndata: " +
                   json.dumps(final, ensure_ascii=False) + "\n\n").encode("utf-8")
        return StreamingResponse(events(), media_type="text/event-stream")
    return JSONResponse({
        "backend": "local-mock",
        "path": request.url.path,
        "query": request.url.query,
        "received_base64": base64.b64encode(body).decode("ascii"),
    })


app = Starlette(routes=[Route("/v1/responses", echo, methods=["POST"])])

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8140,
                loop="asyncio", http="h11", ws="none")
