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

    def test_new_offers_three_day_window_and_expiry(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            (tmp / ".opencode" / "dashboard").mkdir(parents=True, exist_ok=True)
            today = datetime.now().date()
            seen_file = tmp / "seen_jobs.json"
            seen_file.write_text(
                json.dumps({
                    "seen": {
                        "fresh-0": {"title": "Today Job", "company": "A", "url": "https://x/0", "discovered_at": today.isoformat()},
                        "fresh-1": {"title": "Yesterday Job", "company": "B", "url": "https://x/1", "discovered_at": (today - timedelta(days=1)).isoformat()},
                        "fresh-2": {"title": "TwoDaysAgo Job", "company": "C", "url": "https://x/2", "discovered_at": (today - timedelta(days=2)).isoformat()},
                        "expired-3": {"title": "ThreeDaysAgo Expired", "company": "D", "url": "https://x/3", "discovered_at": (today - timedelta(days=3)).isoformat()},
                        "expired-7": {"title": "Old Job", "company": "E", "url": "https://x/7", "discovered_at": (today - timedelta(days=7)).isoformat()},
                    }
                }),
                encoding="utf-8",
            )
            with patch.object(server, "ROOT", str(tmp)), \
                 patch.object(server, "seen_jobs_path", return_value=str(seen_file)):
                server._OFFERS_CACHE["key"] = None
                all_offers = server.read_offers(str(seen_file))
                by_k = {o["key"]: o for o in all_offers}
                self.assertTrue(by_k["fresh-0"]["is_new_3d"])
                self.assertEqual(by_k["fresh-0"]["new_days_left"], 3)
                self.assertTrue(by_k["fresh-2"]["is_new_3d"])
                self.assertEqual(by_k["fresh-2"]["new_days_left"], 1)
                self.assertFalse(by_k["expired-3"]["is_new_3d"])
                self.assertFalse(by_k["expired-7"]["is_new_3d"])

                code, res_new = self._get("/api/offers?new_only=1")
                self.assertEqual(code, 200)
                keys = {o["key"] for o in res_new.get("offers", [])}
                self.assertEqual(keys, {"fresh-0", "fresh-1", "fresh-2"})
                self.assertEqual(res_new.get("new_count_3d"), 3)


if __name__ == "__main__":
    unittest.main()
