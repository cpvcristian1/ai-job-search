"""Tests for TELEGRAM.md - the bot and scheduled task guide.

The guide must let a user with no bot account go from zero to a working
4h cycle: BotFather setup, chat_id, .env template, dashboard test button,
schtasks registration. It must never hardcode a token-looking value.
"""
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
GUIDE = REPO / "TELEGRAM.md"


class GuideCase(unittest.TestCase):
    def test_guide_covers_bot_setup_env_and_schedule(self):
        text = GUIDE.read_text(encoding="utf-8")
        for needle in ("BotFather", "chat_id", "TELEGRAM_BOT_TOKEN",
                       "TELEGRAM_CHAT_ID", "schtasks", "scheduled_scrape.py",
                       "dashboard", ".env"):
            self.assertIn(needle, text)

    def test_guide_does_not_hardcode_a_token(self):
        text = GUIDE.read_text(encoding="utf-8")
        self.assertIn("<token>", text)
        self.assertNotIn("1234567890:AA", text)

    def test_guide_mentions_frequency_default_and_change(self):
        text = GUIDE.read_text(encoding="utf-8")
        self.assertIn("4", text)
        self.assertRegex(text, r"(?i)cambiar.*frecuencia|frecuencia.*cambiar|/MO")

    def test_guide_troubleshooting(self):
        text = GUIDE.read_text(encoding="utf-8")
        for needle in ("401", "429", "encendido"):
            self.assertIn(needle, text)

    def test_guide_commands_are_valid_powershell(self):
        """cmd.exe's ^ continuation does not work in PowerShell: the guide
        must use single-line or backtick-continued commands."""
        text = GUIDE.read_text(encoding="utf-8")
        self.assertNotRegex(text, r"\s\^\s*$|\^", 
                            "cmd.exe continuation ^ is invalid in PowerShell")


if __name__ == "__main__":
    unittest.main()
