"""Incremental SSE framing, independent of HTTP chunk boundaries."""

import codecs
import json
from .reconstruct import reconstruct_tools


class SSEParser:
    """Collect complete SSE events; preserve unfinished input separately.

    JSON interpretation is best effort. This layer does not rewrite the stream.
    """

    def __init__(self):
        self._decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self._line = ""
        self._after_cr = False
        self._data = []
        self._event = ""
        self.events: list[dict] = []

    def feed(self, chunk: bytes) -> None:
        self._consume(self._decoder.decode(chunk))

    def _consume(self, text: str) -> None:
        for char in text:
            if self._after_cr:
                self._after_cr = False
                if char == "\n":
                    continue
            if char in "\r\n":
                self._process_line(self._line)
                self._line = ""
                self._after_cr = char == "\r"
            else:
                self._line += char

    def _process_line(self, line: str) -> None:
        if not line:
            if self._data:
                data = "\n".join(self._data)
                event = {"event": self._event or "message", "data": data}
                try:
                    event["json"] = json.loads(data)
                except ValueError:
                    pass
                self.events.append(event)
            self._data = []
            self._event = ""
        elif not line.startswith(":"):
            field, _, value = line.partition(":")
            if value.startswith(" "):
                value = value[1:]
            if field == "data":
                self._data.append(value)
            elif field == "event":
                self._event = value

    def finish(self) -> dict:
        """Do not invent a completed event when EOF arrives mid-event."""
        self._consume(self._decoder.decode(b"", final=True))
        terminal = any(
            e["data"] == "[DONE]" or
            (isinstance(e.get("json"), dict) and
             e["json"].get("type") in {
                 "response.completed", "response.failed", "response.incomplete"})
            for e in self.events
        )
        completed = [e["json"]["response"] for e in self.events
                     if isinstance(e.get("json"), dict)
                     and e["json"].get("type") == "response.completed"
                     and "response" in e["json"]]
        return {
            "events": self.events,
            "terminal_seen": terminal,
            "final_response": completed[-1] if completed else None,
            "unfinished_event": bool(self._line or self._data),
            "reconstructed": reconstruct_tools(self.events),
        }
