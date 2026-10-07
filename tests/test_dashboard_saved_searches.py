"""Tests for the dashboard's saved-searches and Telegram handlers.

server.saved_* / server.telegram_* take base_dir (same injectable
pattern as handle_upload), so these run against temp dirs with no real
network and no writes to the real repo state.
"""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / ".opencode" / "dashboard"))
sys.path.insert(0, str(REPO / "tools"))

import server


class SavedHandlersCase(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def base(self):
        return str(self.tmp)

    def test_saved_post_list_toggle_delete(self):
        created = server.saved_post({"name": "AI", "query": "ai engineer"},
                                    self.base())
        listed = server.saved_list(self.base())
        self.assertEqual(listed["searches"][0]["id"],
                         created["search"]["id"])
        sid = created["search"]["id"]
        server.saved_toggle({"id": sid, "enabled": False}, self.base())
        self.assertFalse(
            server.saved_list(self.base())["searches"][0]["enabled"])
        server.saved_delete({"id": sid}, self.base())
        self.assertEqual(server.saved_list(self.base())["searches"], [])

    def test_saved_post_rejects_empty(self):
        with pytest.raises(ValueError):
            server.saved_post({"name": "", "query": "x"}, self.base())


class TelegramHandlersCase(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def base(self):
        return str(self.tmp)

    def test_telegram_status_false_without_env(self):
        self.assertFalse(server.telegram_status(self.base())["configured"])

    def test_telegram_status_true_with_env(self):
        (self.tmp / ".env").write_text(
            "TELEGRAM_BOT_TOKEN=t\nTELEGRAM_CHAT_ID=1\n", encoding="utf-8")
        self.assertTrue(server.telegram_status(self.base())["configured"])

    def test_telegram_test_reports_without_config(self):
        res = server.telegram_test(self.base())
        self.assertFalse(res["ok"])
        self.assertIn("TELEGRAM", res["error"])

    def test_telegram_test_sends_with_fake_sender(self):
        (self.tmp / ".env").write_text(
            "TELEGRAM_BOT_TOKEN=t\nTELEGRAM_CHAT_ID=1\n", encoding="utf-8")
        real = server._telegram_sender
        sent = []

        def fake(text):
            sent.append(text)
            return {"ok": True, "status": 200, "body": ""}

        server._telegram_sender = fake
        try:
            res = server.telegram_test(self.base())
        finally:
            server._telegram_sender = real
        self.assertTrue(res["ok"])
        self.assertEqual(len(sent), 1)
        self.assertIn("Prueba", sent[0])


if __name__ == "__main__":
    unittest.main()
