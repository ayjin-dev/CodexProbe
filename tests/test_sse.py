"""Offline framing tests; no model, API key or listening sockets needed."""

import unittest

from codex_probe.sse import SSEParser


class SSETests(unittest.TestCase):
    def test_every_byte_split(self):
        raw = ': heartbeat\r\nevent: delta\r\ndata: {"delta":"你好"}\r\n\r\ndata: [DONE]\n\n'.encode()
        reference = SSEParser()
        reference.feed(raw)
        expected = reference.finish()
        for split in range(len(raw) + 1):
            parser = SSEParser()
            parser.feed(raw[:split])
            parser.feed(raw[split:])
            self.assertEqual(parser.finish(), expected)
        parser = SSEParser()
        for byte in raw:
            parser.feed(bytes([byte]))
        self.assertEqual(parser.finish(), expected)
        self.assertEqual(expected["events"][0]["json"]["delta"], "你好")
        self.assertTrue(expected["terminal_seen"])

    def test_multiline_and_partial(self):
        parser = SSEParser()
        parser.feed(b'data: first\ndata: second\n\ndata: partial')
        result = parser.finish()
        self.assertEqual(result["events"][0]["data"], "first\nsecond")
        self.assertTrue(result["unfinished_event"])
        self.assertFalse(result["terminal_seen"])


if __name__ == "__main__":
    unittest.main()
