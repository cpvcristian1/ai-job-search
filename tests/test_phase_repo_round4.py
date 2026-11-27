#!/usr/bin/env python3
"""Tests for Round 4 features (hacker-job, awesome-sustainability-jobs, go-job, hnjobs)."""
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / ".opencode" / "dashboard"))

import outreach_composer
import portal_fetch
import server
import sustainability_ats_sync


class TestRound4Modules(unittest.TestCase):
    def test_hacker_job_dataset_parses_jsonl(self):
        idx_payload = json.dumps({"months": ["2026-11"]}).encode("utf-8")
        jsonl_payload = (
            json.dumps({
                "id": 50518905,
                "company": "GreenGrid",
                "roles": ["Backend Engineer", "Python Developer"],
                "location": "Madrid, Spain",
                "remote_type": "remote",
                "salary_min": 55000,
                "salary_max": 75000,
                "salary_currency": "EUR",
                "tech_stack": ["Python", "FastAPI", "PostgreSQL"],
                "ts": 1794844175,
                "text": "Hiring Python Engineer. Apply: https://greengrid.io/jobs/42",
            })
            + "\n"
        ).encode("utf-8")

        def _opener(url):
            if "index.json" in url:
                return idx_payload
            return jsonl_payload

        portal = {
            "id": "hacker-job-hn",
            "type": "api",
            "adapter": "hacker_job_dataset",
            "url": "https://raw.githubusercontent.com/hacker-job/hacker-job/main/data/jobs/index.json",
            "fields": {"title": "title", "company": "company", "url": "url", "location": "location", "posted_date": "posted_date", "skills": "skills", "description": "description"},
            "remote": "field",
            "remote_field": "remote",
        }
        offers = portal_fetch.fetch_portal(portal, query="python", opener=_opener)
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0]["company"], "GreenGrid")
        self.assertTrue(offers[0]["remote"])
        self.assertEqual(offers[0]["salary"]["min"], 55000)
        self.assertIn("Python", offers[0]["skills"])
        self.assertEqual(offers[0]["url"], "https://greengrid.io/jobs/42")

    def test_sustainability_ats_sync_extracts_and_deduplicates(self):
        sample_yaml = """
- country: Spain
  companies:
    - name: Ecosia
      jobs: https://jobs.ashbyhq.com/ecosia.org
    - name: Zerofy
      jobs: https://zerofy.recruitee.com
    - name: Sylvera
      jobs: https://apply.workable.com/sylvera/
"""
        extracted = sustainability_ats_sync.extract_ats_boards_from_yaml(sample_yaml)
        self.assertEqual(len(extracted), 3)
        self.assertEqual({b["provider"] for b in extracted}, {"ashby", "recruitee", "workable"})

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg = Path(tmpdir) / "ats_portals.json"
            cfg.write_text(json.dumps({"boards": [{"company": "Ecosia", "token": "ecosia.org", "provider": "ashby"}]}), encoding="utf-8")
            merged = sustainability_ats_sync.merge_into_ats_portals(extracted, cfg)
            self.assertEqual(merged["added"], 2)
            self.assertEqual(merged["total_boards"], 3)

    def test_outreach_pitch_supports_three_tones(self):
        offer = {"company": "Mistral", "title": "AI Engineer", "skills": ["Python", "PyTorch"]}
        p_prof = outreach_composer.build_proof_of_work_pitch(offer, tone="professional", use_ai=False)
        p_friend = outreach_composer.build_proof_of_work_pitch(offer, tone="friendly", use_ai=False)
        p_conc = outreach_composer.build_proof_of_work_pitch(offer, tone="concise", use_ai=False)
        self.assertEqual(p_conc["tone"], "concise")
        self.assertNotEqual(p_prof["pitch"], p_conc["pitch"])
        self.assertNotEqual(p_friend["pitch"], p_conc["pitch"])

    def test_telegram_channel_parses_messages_and_paginates(self):
        p1 = """
        <a href="/s/tecnoempleo_remoto?before=100">Older</a>
        <div class="tgme_widget_message_wrap"><div class="tgme_widget_message_text">Java Developer 100% Remote - <a href="https://bit.ly/a1">https://bit.ly/a1</a></div><time datetime="2026-11-27T10:00:00+00:00"></time></div>
        """.encode("utf-8")
        p2 = """
        <div class="tgme_widget_message_wrap"><div class="tgme_widget_message_text">Python AWS Engineer - <a href="https://bit.ly/b2">https://bit.ly/b2</a></div><time datetime="2026-11-26T09:00:00+00:00"></time></div>
        """.encode("utf-8")

        portal = {
            "id": "tecnoempleo-remoto",
            "type": "api",
            "adapter": "telegram_channel",
            "url": "https://t.me/s/tecnoempleo_remoto",
            "max_pages": 2,
            "default_location": "España (Remoto)",
            "default_company": "Tecnoempleo",
            "fields": {"title": "title", "company": "company", "url": "url", "location": "location", "posted_date": "posted_date", "description": "description"},
            "remote": "always",
        }
        offers = portal_fetch.fetch_portal(
            portal,
            limit=5,
            opener=lambda u: p2 if "before=100" in u else p1,
        )
        self.assertEqual(len(offers), 2)
        self.assertEqual(offers[0]["title"], "Java Developer 100% Remote")
        self.assertEqual(offers[1]["title"], "Python AWS Engineer")
        self.assertTrue(all(o["remote"] for o in offers))
        self.assertEqual(offers[0]["posted_date"], "2026-11-27")


class TestRound4Endpoints(unittest.TestCase):
    def _post(self, path, payload):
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

    def test_or_search_compare_negotiation_and_market_trends(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            (tmp / ".opencode" / "dashboard").mkdir(parents=True, exist_ok=True)
            (tmp / "job_scraper").mkdir(parents=True, exist_ok=True)
            sample = [
                {
                    "key": "k-py",
                    "title": "Python Backend",
                    "company": "AlphaCo",
                    "location": "Madrid, Spain",
                    "remote": True,
                    "is_direct_ats": True,
                    "is_new_3d": True,
                    "unified_match_pct": 92.0,
                    "salary": "60000 EUR",
                    "skills": ["Python", "Docker"],
                    "url": "https://example.org/py",
                },
                {
                    "key": "k-rs",
                    "title": "Rust Systems",
                    "company": "BetaCo",
                    "location": "Berlin",
                    "remote": False,
                    "is_direct_ats": False,
                    "is_new_3d": False,
                    "unified_match_pct": 55.0,
                    "skills": ["Rust"],
                    "url": "https://example.org/rs",
                },
                {
                    "key": "k-go",
                    "title": "Go Cloud",
                    "company": "GammaCo",
                    "location": "Paris",
                    "remote": True,
                    "skills": ["Go"],
                    "url": "https://example.org/go",
                },
            ]
            with patch.object(server, "ROOT", str(tmp)), \
                 patch.object(server, "read_offers", return_value=sample), \
                 patch.object(server.spain_salary_sync, "lookup_company_intel", return_value={"found": False}):
                c1, r1 = self._get("/api/offers?q=rust|python")
                self.assertEqual(c1, 200)
                self.assertEqual({o["key"] for o in r1["offers"]}, {"k-py", "k-rs"})

                c2, cmp_res = self._post("/api/offers/compare", {"offers": [sample[1], sample[0]]})
                self.assertEqual(c2, 200)
                self.assertEqual(cmp_res["winner_key"], "k-py")
                self.assertGreater(cmp_res["comparison"][0]["comparison_score"], cmp_res["comparison"][1]["comparison_score"])

                c3, neg_res = self._post("/api/interview/negotiation", {"offer": sample[0]})
                self.assertEqual(c3, 200)
                self.assertTrue(neg_res.get("target_anchor"))
                self.assertTrue(neg_res.get("counter_script"))
                self.assertTrue(neg_res.get("elevator_pitch_30s"))

                c4, tr_res = self._get("/api/market/trends")
                self.assertEqual(c4, 200)
                self.assertEqual(tr_res["total_offers"], 3)
                self.assertTrue(any(x["skill"] == "Python" for x in tr_res["top_skills"]))


if __name__ == "__main__":
    unittest.main()
