#!/usr/bin/env python3
"""Tests for features extracted from apply-potato, the-talent-app, and opencats."""
import json
import logging
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / ".opencode" / "dashboard"))

import gmail_promotions_scan
import logging_utils
import notifications
import portal_fetch
import server


class TestRound3Modules(unittest.TestCase):
    def test_date_stamped_logger_writes_today_and_prunes_old(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            log_dir = Path(tmpdir)
            old_date = (datetime.now().date() - timedelta(days=45)).strftime("%Y-%m-%d")
            old_file = log_dir / f"autojob-{old_date}.log"
            old_file.write_text("stale log\n", encoding="utf-8")

            handler = logging_utils.DateStampedFileHandler(log_dir, prefix="autojob", backup_days=30)
            try:
                rec = logging.LogRecord("test", logging.INFO, __file__, 1, "hello round3", (), None)
                handler.emit(rec)
                handler.flush()
                today_file = log_dir / f"autojob-{datetime.now().date().strftime('%Y-%m-%d')}.log"
                self.assertTrue(today_file.is_file())
                self.assertIn("hello round3", today_file.read_text(encoding="utf-8"))
                self.assertFalse(old_file.exists())
            finally:
                handler.close()

    def test_github_markdown_parses_html_and_pipe_tables(self):
        html_table = """
        <table>
          <tr><td><b><a href="https://stripe.com">Stripe</a></b></td><td>Backend Engineer</td><td>Madrid, Spain / Remote</td><td><a href="https://stripe.com/jobs/1">Apply</a></td><td>1d</td></tr>
          <tr><td>↳</td><td>ML Engineer</td><td>Remote</td><td><a href="https://stripe.com/jobs/2">Apply</a></td><td>2d</td></tr>
        </table>
        """.encode("utf-8")
        portal = {
            "id": "github-md-swe",
            "type": "api",
            "adapter": "github_markdown",
            "url": "https://raw.githubusercontent.com/org/repo/main/README.md",
            "fields": {"title": "title", "company": "company", "url": "url", "location": "location", "description": "description"},
            "remote": "field",
            "remote_field": "remote",
        }
        res_html = portal_fetch.fetch_portal(portal, opener=lambda u: html_table)
        self.assertEqual(len(res_html), 2)
        self.assertEqual(res_html[0]["company"], "Stripe")
        self.assertEqual(res_html[1]["company"], "Stripe")
        self.assertTrue(res_html[1]["remote"])

        md_table = (
            "| Company | Role | Location | Link |\n"
            "| --- | --- | --- | --- |\n"
            "| Mistral AI | Research Engineer | Paris / Remote | [Apply](https://mistral.ai/jobs/9) |\n"
        ).encode("utf-8")
        res_md = portal_fetch.fetch_portal(portal, opener=lambda u: md_table)
        self.assertEqual(len(res_md), 1)
        self.assertEqual(res_md[0]["company"], "Mistral AI")
        self.assertTrue(res_md[0]["remote"])
        self.assertEqual(res_md[0]["url"], "https://mistral.ai/jobs/9")

    def test_notifications_dream_company_and_discord_payload(self):
        self.assertEqual(notifications.normalize_company("Stripe, Inc."), "stripe")
        self.assertTrue(notifications.is_dream_company("Mistral Technologies S.L.", ["Mistral", "Stripe"]))
        picked = notifications.select_alert_offers(
            [
                {"title": "SWE", "company": "Stripe Inc.", "url": "https://a/1", "unified_match_pct": 55},
                {"title": "Staff AI", "company": "OtherCo", "url": "https://a/2", "unified_match_pct": 91},
                {"title": "Low Match", "company": "OtherCo", "url": "https://a/3", "unified_match_pct": 40},
            ],
            dream_companies=["Stripe"],
            min_match_pct=85.0,
        )
        self.assertEqual([x["title"] for x in picked], ["SWE", "Staff AI"])

        captured = []
        res = notifications.send_discord_webhook(
            "https://discord.com/api/webhooks/123/abc",
            picked,
            opener=lambda req: captured.append(json.loads(req.data.decode("utf-8"))),
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["sent"], 2)
        self.assertEqual(len(captured), 1)
        self.assertIn("Stripe Inc.", captured[0]["embeds"][0]["description"])

    def test_gmail_promotions_scan_three_buckets(self):
        old_dt = "2026-10-01"
        msgs = [
            {
                "subject": "Next steps in your Acme AI application — Online Assessment",
                "sender": "recruiting@acme.ai",
                "snippet": f"Please complete your HackerRank invite ({old_dt}).",
            },
            {
                "subject": "Technical screen invitation from Stealth Startup",
                "sender": "talent@stealth.io",
                "snippet": "Pick a slot for your interview.",
            },
            {
                "subject": "50% discount weekly job digest newsletter",
                "sender": "promo@newsletter.com",
                "snippet": "Unsubscribe anytime.",
            },
        ]
        res = gmail_promotions_scan.scan_messages(msgs, tracked_companies=["Acme AI S.L."])
        self.assertEqual(res["counts"], {"matched": 1, "review": 1, "ignore": 1})


class TestRound3DashboardEndpoints(unittest.TestCase):
    def _post(self, path, payload):
        import io
        raw = json.dumps(payload).encode("utf-8")
        h = server.Handler.__new__(server.Handler)
        h.path = path
        h.headers = {"Content-Length": str(len(raw))}
        h.rfile = io.BytesIO(raw)
        out = {}
        h._json = lambda data, code=200: out.update({"code": code, "data": data})
        h._dispatch_post(path)
        return out["code"], out["data"]

    def _get(self, path):
        h = server.Handler.__new__(server.Handler)
        h.path = path
        h.headers = {}
        out = {}
        h._json = lambda data, code=200: out.update({"code": code, "data": data})
        h.do_GET()
        return out["code"], out["data"]

    def test_pipeline_summary_favorite_priority_and_notification_test(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            (tmp / ".opencode" / "dashboard").mkdir(parents=True, exist_ok=True)
            (tmp / "job_scraper").mkdir(parents=True, exist_ok=True)
            old_date = (datetime.now().date() - timedelta(days=10)).isoformat()
            (tmp / "job_search_tracker.csv").write_text(
                "date,company,sector,role,role_type,channel,status,contact_person,fit_rating,notes,cv_file,cover_letter_file,source,deadline\n"
                f"{old_date},AppliedCo,Tech,Backend,FT,Direct,applied,,,,,,,,\n"
                f"{old_date},InterviewCo,Tech,AI Eng,FT,Direct,interview,,,,,,,,\n",
                encoding="utf-8",
            )
            with patch.object(server, "ROOT", str(tmp)), \
                 patch.object(server, "SETTINGS_PATH", str(tmp / ".opencode" / "dashboard" / "settings.json")):
                # Save favorite and update priority
                server.toggle_favorite(str(tmp), {"key": "fav-1", "title": "Rust Eng", "company": "NewDream", "url": "https://x/1"})
                c1, p1 = self._post("/api/favorites/priority", {"key": "fav-1", "priority": 5})
                self.assertEqual(c1, 200)
                self.assertEqual(p1["priority"], 5)
                self.assertEqual(p1["favorites"][0]["priority"], 5)

                # Pipeline summary combines tracker + pending favorites
                c2, summary = self._get("/api/pipeline/summary")
                self.assertEqual(c2, 200)
                self.assertEqual(summary["funnel"]["favorites"], 1)
                self.assertEqual(summary["funnel"]["applied"], 1)
                self.assertEqual(summary["funnel"]["interview"], 1)
                self.assertEqual(summary["actions_today"]["followups_due"], 1)
                self.assertEqual(summary["actions_today"]["favorites_not_applied"], 1)

                # Notifications test endpoint with mocked webhook sender
                with patch.object(server.notifications, "send_discord_webhook", return_value={"ok": True, "sent": 1}):
                    c3, nres = self._post("/api/notifications/test", {"webhook_url": "https://discord.com/api/webhooks/1/x"})
                    self.assertEqual(c3, 200)
                    self.assertTrue(nres["ok"])


if __name__ == "__main__":
    unittest.main()
