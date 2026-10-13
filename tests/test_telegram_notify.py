"""Tests for tools/telegram_notify.py - Telegram config, sender, formatter.

Notifications are plain text without parse_mode: scraped titles are
untrusted data, so they must pass through verbatim and no markup may be
introduced. Network tests run against a local stub HTTP server; CI never
touches api.telegram.org.
"""
import base64
import json
import sys
import threading
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

from telegram_notify import build_messages, load_config, read_env, send_message


class ReadEnvCase(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def _env(self, body):
        path = self.tmp / ".env"
        path.write_text(body, encoding="utf-8")
        return str(path)

    def test_read_env_parses_and_ignores_comments(self):
        env = read_env(self._env(
            "# comment\nTELEGRAM_BOT_TOKEN=abc123\n\nTELEGRAM_CHAT_ID=42 \n"))
        self.assertEqual(env.get("TELEGRAM_BOT_TOKEN"), "abc123")
        self.assertEqual(env.get("TELEGRAM_CHAT_ID"), "42")

    def test_read_env_missing_file_is_empty(self):
        self.assertEqual(read_env(str(self.tmp / "nope.env")), {})


class LoadConfigCase(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def _env(self, body):
        (self.tmp / ".env").write_text(body, encoding="utf-8")

    def test_load_config_missing_token_returns_none(self):
        self._env("TELEGRAM_CHAT_ID=42\n")
        self.assertIsNone(load_config(str(self.tmp)))

    def test_load_config_missing_chat_id_returns_none(self):
        self._env("TELEGRAM_BOT_TOKEN=abc\n")
        self.assertIsNone(load_config(str(self.tmp)))

    def test_load_config_complete(self):
        self._env("TELEGRAM_BOT_TOKEN=abc\nTELEGRAM_CHAT_ID=42\n")
        cfg = load_config(str(self.tmp))
        self.assertEqual(cfg, {"token": "abc", "chat_id": "42"})


class BuildMessagesCase(unittest.TestCase):
    def _entries(self, n):
        return [{"title": f"Job {i}", "company": "Acme",
                 "date": "2026-10-07", "portal": "freehire-search",
                 "url": f"https://x/{i}"} for i in range(n)]

    def test_build_messages_groups_and_splits(self):
        msgs = build_messages("AI Engineer", self._entries(10))
        self.assertEqual(len(msgs), 2)
        self.assertIn("AI Engineer — 10 nuevas", msgs[0])

    def test_build_messages_handles_missing_url(self):
        msgs = build_messages("S", [{"title": "J", "company": "C",
                                     "date": None, "portal": "p",
                                     "url": None}])
        self.assertIn("sin link", msgs[0])

    def test_build_messages_uses_posted_date(self):
        """Real seen_jobs entries carry posted_date (no 'date' key) - the
        notification must show it, not fall back to 'sin fecha'."""
        msgs = build_messages("S", [{"title": "J", "company": "C",
                                     "posted_date": "2026-09-30",
                                     "portal": "p", "url": "u"}])
        self.assertIn("2026-09-30", msgs[0])

    def test_build_messages_passes_hostile_title_verbatim(self):
        title = "<script>alert('x')</script> BONUS \x07"
        msgs = build_messages("S", [{"title": title, "company": "C",
                                     "date": "d", "portal": "p",
                                     "url": "u"}])
        self.assertIn(title, msgs[0])
        self.assertNotIn("<b>", msgs[0])


class _StubHandler(BaseHTTPRequestHandler):
    status = 200
    body = json.dumps({"ok": True, "result": {}}).encode()

    def log_message(self, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        self.send_response(self.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(self.body)))
        self.end_headers()
        self.wfile.write(self.body)


class SendMessageCase(unittest.TestCase):
    def setUp(self):
        import telegram_notify
        self._orig_validate = telegram_notify._validate_api_base
        telegram_notify._validate_api_base = lambda url: None

    def tearDown(self):
        import telegram_notify
        telegram_notify._validate_api_base = self._orig_validate

    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), _StubHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever,
                                      daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_send_message_posts_json_and_returns_result(self):
        res = send_message("tok", "42", "hello", api_base=self.base)
        self.assertTrue(res["ok"])
        self.assertEqual(res["status"], 200)

    def test_send_message_survives_429_and_401(self):
        _StubHandler.status = 429
        res = send_message("tok", "42", "hello", api_base=self.base)
        self.assertFalse(res["ok"])
        self.assertEqual(res["status"], 429)
        _StubHandler.status = 401
        res = send_message("tok", "42", "hello", api_base=self.base)
        self.assertFalse(res["ok"])
        self.assertEqual(res["status"], 401)
        _StubHandler.status = 200

    def test_send_message_connection_error(self):
        res = send_message("tok", "42", "hello",
                           api_base="http://127.0.0.1:1")
        self.assertFalse(res["ok"])
        self.assertEqual(res["status"], 0)


class ValidateApiBaseCase(unittest.TestCase):
    def test_rejects_wrong_host(self):
        import telegram_notify
        with self.assertRaises(ValueError) as ctx:
            telegram_notify._validate_api_base("http://evil.example")
        self.assertIn("api.telegram.org", str(ctx.exception))

    def test_rejects_http_instead_of_https(self):
        import telegram_notify
        with self.assertRaises(ValueError):
            telegram_notify._validate_api_base("http://api.telegram.org")

    def test_accepts_canonical(self):
        import telegram_notify
        telegram_notify._validate_api_base("https://api.telegram.org")

    def test_accepts_trailing_slash(self):
        import telegram_notify
        telegram_notify._validate_api_base("https://api.telegram.org/")


if __name__ == "__main__":
    unittest.main()
