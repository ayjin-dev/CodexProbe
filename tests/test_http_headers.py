import unittest

import httpx

from codex_probe.recorder import filtered_headers


class HeaderTests(unittest.TestCase):
    def test_no_unsolicited_compression(self):
        with httpx.Client(headers={"accept-encoding": "identity"}) as client:
            original = httpx.Headers({"content-type": "application/json"})
            request = client.build_request("POST", "https://example.com/responses",
                                           headers=filtered_headers(original), content=b"{}")
            self.assertEqual(request.headers["accept-encoding"], "identity")
            original["accept-encoding"] = "gzip"
            request = client.build_request("POST", "https://example.com/responses",
                                           headers=filtered_headers(original), content=b"{}")
            self.assertEqual(request.headers["accept-encoding"], "gzip")

    def test_connection_headers_removed(self):
        result = dict(filtered_headers(httpx.Headers({
            "connection": "x-hop", "x-hop": "remove", "content-encoding": "gzip"})))
        self.assertNotIn("x-hop", result)
        self.assertEqual(result["content-encoding"], "gzip")
