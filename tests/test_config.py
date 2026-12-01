import unittest

from codex_probe.config import Config


class ConfigTests(unittest.TestCase):
    def test_account_backend(self):
        config = Config.parse({"backend_url": "https://chatgpt.com/backend-api/codex/",
                               "trust_env": True})
        self.assertEqual(config.backend_url + "/responses",
                         "https://chatgpt.com/backend-api/codex/responses")
        self.assertTrue(config.trust_env)

    def test_mock_still_supported(self):
        self.assertEqual(Config.parse({"backend_url": "http://127.0.0.1:8140/v1"}).backend_url,
                         "http://127.0.0.1:8140/v1")

    def test_reject_credentials_and_query(self):
        for url in ["https://user:secret@example.com/v1", "https://example.com/v1?key=x"]:
            with self.assertRaises(ValueError):
                Config.parse({"backend_url": url})

    def test_reject_non_boolean_trust_env(self):
        with self.assertRaises(ValueError):
            Config.parse({"backend_url": "https://example.com", "trust_env": "false"})

    def test_compatibility_defaults_preserve_existing_configs(self):
        config = Config.parse({"backend_url": "http://localhost:11434/v1"})
        self.assertIsNone(config.wire_api)
        self.assertIsNone(config.seed)

    def test_wire_api_aliases(self):
        for supplied, expected in [("responses", "responses"), ("chat", "chat"),
                                   ("chat_completions", "chat")]:
            with self.subTest(supplied=supplied):
                self.assertEqual(Config.parse({"backend_url": "http://localhost/v1",
                    "wire_api": supplied, "seed": 42}).wire_api, expected)

    def test_invalid_wire_api_rejected(self):
        for value in [True, 1, [], {}, "unknown"]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                Config.parse({"backend_url": "http://localhost/v1", "wire_api": value})

    def test_seed_validation(self):
        for value in [None, 0, 42, -7]:
            self.assertEqual(Config.parse({"backend_url": "http://localhost/v1", "seed": value}).seed, value)
        for value in [True, False, 1.5, "42", [], {}]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                Config.parse({"backend_url": "http://localhost/v1", "seed": value})
