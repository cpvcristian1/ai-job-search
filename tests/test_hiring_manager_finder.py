#!/usr/bin/env python3
"""Offline unit & HTTP tests for `tools/hiring_manager_finder.py` and `/api/offers/decision-maker`."""
from __future__ import annotations

import json
import sys
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / ".opencode" / "dashboard"))

import hiring_manager_finder as hmf
import yc_directory_sync as yds


class TestHiringManagerFinder(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_hierarchy_prefers_founder_for_small_startup_and_manager_otherwise(self):
        offer = {"title": "Senior AI / LLM Engineer", "company": "TinyAI", "skills": ["Python", "PyTorch"]}
        small = hmf.infer_target_decision_maker(offer, team_size=12)
        self.assertEqual(small["team"], "ai_ml")
        self.assertTrue(small["is_small_startup"])
        self.assertEqual(small["target_titles"][0], "Founder / Co-Founder")

        large = hmf.infer_target_decision_maker(offer, team_size=250)
        self.assertFalse(large["is_small_startup"])
        self.assertEqual(large["target_titles"][0], "Head of AI")

    def test_extract_offer_contacts_jsonld_team_and_cache(self):
        yds.sync_yc_directory(
            root=self.tmp,
            opener=lambda _u: json.dumps([
                {
                    "id": 10,
                    "name": "TinyAI",
                    "slug": "tinyai",
                    "website": "https://tinyai.dev",
                    "batch": "Winter 2025",
                    "team_size": 14,
                    "isHiring": True,
                }
            ]).encode("utf-8"),
        )
        offer = {
            "title": "Backend Python Engineer",
            "company": "TinyAI",
            "url": "https://jobs.ashbyhq.com/tinyai/123",
            "description": "Reportarás a: Laura Gómez. Perfil https://www.linkedin.com/in/laura-gomez-cto",
        }
        team_html = b"""
        <html><head>
        <script type="application/ld+json">
        {"@context":"https://schema.org","@type":"Person","name":"Carlos Ruiz","jobTitle":"Head of Engineering"}
        </script>
        </head><body></body></html>
        """
        calls = {"n": 0}

        def fake_html(url: str) -> bytes:
            calls["n"] += 1
            return team_html if url.endswith("/team") else b""

        res1 = hmf.resolve_decision_maker(
            offer,
            root=self.tmp,
            html_opener=fake_html,
            doh_opener=lambda _u: json.dumps({"Status": 0, "Answer": [{"type": 15, "data": "10 mx.tinyai.dev."}]}).encode("utf-8"),
            robots_opener=lambda _u: b"User-agent: *\nAllow: /\n",
            resolve_dns=False,
        )
        self.assertFalse(res1["cached"])
        self.assertEqual(res1["domain"], "tinyai.dev")
        self.assertTrue(res1["mx_verified"])
        self.assertTrue(res1["is_small_startup"])
        names = [p["name"] for p in res1["extracted_people"]]
        self.assertIn("Laura Gómez", names)
        self.assertIn("Carlos Ruiz", names)
        self.assertIn("linkedin.com/search/results/people", res1["xray_links"]["linkedin_people"])

        # Second call uses (company, team) cache
        prev_calls = calls["n"]
        res2 = hmf.resolve_decision_maker(offer, root=self.tmp, resolve_dns=False)
        self.assertTrue(res2["cached"])
        self.assertEqual(calls["n"], prev_calls)

    def test_waas_founders_hn_direct_emails_himalayas_scope_and_velocity(self):
        import html as _html
        import portal_fetch as pf

        # 1. HN Who is Hiring: root-only filtering + direct email + ATS URL + apply note + equity
        story_payload = json.dumps({"hits": [{"objectID": "50716606", "title": "Ask HN: Who is hiring? (December 2026)"}]}).encode("utf-8")
        comments_payload = json.dumps({
            "hits": [
                {
                    "objectID": "50717001",
                    "parent_id": 50716606,
                    "author": "leon_cto",
                    "created_at": "2026-12-01T17:00:00Z",
                    "comment_text": (
                        "Literal Labs | Senior AI Engineer | REMOTE (UK / EU) | $140k + equity\n"
                        "I'm the co-founder & CTO. Apply at https://jobs.ashbyhq.com/literal-labs/ai "
                        "or email leon [at] literal-labs [dot] ai and mention HN in subject."
                    ),
                },
                {
                    "objectID": "50717002",
                    "parent_id": 50717001,
                    "author": "candidate_q",
                    "created_at": "2026-12-01T17:10:00Z",
                    "comment_text": "Is the careers link working? Getting a 404 from Europe.",
                },
            ]
        }).encode("utf-8")

        def hn_opener(url: str) -> bytes:
            return story_payload if "author_whoishiring" in url else comments_payload

        hn_rows = pf._fetch_hn_whoishiring({"id": "hn-whoishiring"}, limit=10, opener=hn_opener)
        self.assertEqual(len(hn_rows), 1)
        row = hn_rows[0]
        self.assertEqual(row["company"], "Literal Labs")
        self.assertEqual(row["url"], "https://jobs.ashbyhq.com/literal-labs/ai")
        self.assertIn("leon@literal-labs.ai", row["direct_emails"])
        self.assertEqual(row["author_role_hint"], "Founder / Co-Founder")
        self.assertEqual(row["remote_scope"], "eu_compatible")
        self.assertTrue(row["equity_mentioned"])
        self.assertIn("HN", row["apply_instruction"])

        # 2. Himalayas API camelCase salary & EU/CET timezone scope
        him_norm = pf.normalize_job(
            {
                "title": "ML Engineer",
                "companyName": "RemoteCo",
                "applicationLink": "https://remoteco.io/jobs/ml",
                "minSalary": 95000,
                "maxSalary": 130000,
                "currency": "EUR",
                "timezoneRestrictions": [-1, 0, 1, 2],
                "locationRestrictions": ["Spain", "Europe"],
            },
            {"id": "himalayas", "remote": "always", "fields": {"title": "title", "company": "companyName", "url": "applicationLink"}},
        )
        self.assertEqual(him_norm["salary"]["min"], 95000)
        self.assertEqual(him_norm["salary"]["currency"], "EUR")
        self.assertEqual(him_norm["remote_scope"], "eu_compatible")
        self.assertEqual(pf.classify_remote_scope("Remote (US)", location_restrictions=["United States"]), "us_only")

        # 3. YC WaaS founders + Hiring Velocity + Wellfound deep-link
        (self.tmp / "job_scraper").mkdir(parents=True, exist_ok=True)
        (self.tmp / "job_scraper" / "yc_companies_cache.json").write_text(
            json.dumps({"companies": [{"name": "Retell AI", "slug": "retell-ai", "domain": "retellai.com", "team_size": 22}]}),
            encoding="utf-8",
        )
        waas_props = _html.escape(json.dumps({"props": {"company": {"founders": [
            {"full_name": "Bing Wu", "title": "Co-Founder & CEO", "linkedin_url": "https://www.linkedin.com/in/bingwu"}
        ]}}}))
        waas_html = f'<html><body><div data-page="{waas_props}"></div></body></html>'.encode("utf-8")

        def waas_opener(url: str) -> bytes:
            if "workatastartup.com/companies/retell-ai" in url:
                return waas_html
            return b"<html></html>"

        from datetime import datetime, timezone
        now_iso = datetime.now(timezone.utc).isoformat()
        catalog = [
            {"company": "Retell AI", "title": "ML Engineer", "discovered_at": now_iso},
            {"company": "Retell AI", "title": "Backend Engineer", "discovered_at": now_iso},
            {"company": "OtherCo", "title": "Designer", "discovered_at": now_iso},
        ]
        res = hmf.resolve_decision_maker(
            {"title": "Founding AI Engineer", "company": "Retell AI", "description": "0.5% - 1.0% equity", "direct_emails": ["bing@retellai.com"]},
            root=self.tmp,
            html_opener=waas_opener,
            doh_opener=lambda _u: json.dumps({"Status": 0, "Answer": [{"data": "10 mx.retellai.com."}]}).encode("utf-8"),
            robots_opener=lambda _u: b"User-agent: *\nAllow: /\n",
            resolve_dns=False,
            catalog=catalog,
        )
        self.assertEqual(res["yc_slug"], "retell-ai")
        self.assertIn("workatastartup.com/companies/retell-ai", res["xray_links"]["waas_company"])
        self.assertIn("wellfound.com/company/retell-ai", res["xray_links"]["wellfound_company"])
        self.assertTrue(res["equity_mentioned"])
        self.assertTrue(res["hiring_velocity"]["actively_hiring"])
        self.assertEqual(res["hiring_velocity"]["open_roles_count"], 2)
        self.assertIn("Bing Wu", [p["name"] for p in res["extracted_people"]])
        self.assertIn("bing@retellai.com", res["direct_emails"])


class TestDecisionMakerHttpEndpoints(unittest.TestCase):
    def setUp(self):
        import server
        self._tmp = TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.root_patch = mock.patch.object(server, "ROOT", str(self.tmp))
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def _post(self, path: str, body: dict):
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def test_decision_maker_and_followups_http_roundtrip(self):
        offer = {"title": "DevOps SRE Engineer", "company": "CloudEsp", "url": "https://cloudesp.example/jobs/1"}
        st, dm = self._post("/api/offers/decision-maker", {"offer": offer, "check_public_pages": False})
        self.assertEqual(st, 200)
        self.assertEqual(dm["team"], "devops_infra")
        self.assertIn("Head of Infrastructure", dm["target_titles"])

        st2, fu = self._post("/api/outreach/followups", {
            "offer": offer,
            "recipient_name": "Ana",
            "to_email": "ana@cloudesp.example",
            "language": "es",
        })
        self.assertEqual(st2, 200)
        self.assertEqual([x["day_offset"] for x in fu["followups"]], [3, 5, 7])
        self.assertTrue(fu["followups"][0]["mailto_url"].startswith("mailto:ana@cloudesp.example?"))


if __name__ == "__main__":
    unittest.main()
