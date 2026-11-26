#!/usr/bin/env python3
"""Unit and API tests for Round-2 repository-inspired features (Phases 1-4)."""

import json
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / ".opencode" / "dashboard"))

import ats_scan
import feedback_ranker
import pii_sanitizer
import portal_fetch
import spain_salary_sync
import server


class TestRound2Tools(unittest.TestCase):
    def test_scan_workday_normalizes_jobs_and_remote(self):
        board = {"company": "NVIDIA", "token": "nvidia/nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite", "provider": "workday"}
        payload = {
            "total": 1,
            "jobPostings": [
                {
                    "title": "Senior LLM Systems Engineer",
                    "externalPath": "/job/Spain-Remote/Senior-LLM_JR1",
                    "locationsText": "Spain, Remote",
                    "postedOn": "2026-11-20T10:00:00Z",
                    "bulletFields": ["JR1"],
                }
            ],
        }
        with patch.object(ats_scan, "post_json", return_value=(payload, None)):
            jobs, err = ats_scan.scan_workday(board)
        self.assertIsNone(err)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["source"], "workday")
        self.assertIn("remote", jobs[0]["location"].lower())
        self.assertIn("https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite/job/", jobs[0]["url"])

    def test_hn_whoishiring_and_github_hiring_fetchers(self):
        hn_payload = json.dumps({
            "hits": [
                {
                    "objectID": "9911",
                    "story_title": "Ask HN: Who is hiring? (November 2026)",
                    "comment_text": "Acme AI | Backend Python Engineer | Remote EU | Looking for FastAPI builders.",
                    "created_at": "2026-11-20T12:00:00Z",
                },
                {
                    "objectID": "9912",
                    "story_title": "Show HN: Unrelated thread",
                    "comment_text": "Should be ignored because story_title is not Who is hiring.",
                },
            ]
        }).encode("utf-8")
        hn_portal = {
            "id": "hn-whoishiring",
            "type": "api",
            "adapter": "hn_whoishiring",
            "fields": {"title": "title", "company": "company", "url": "url", "location": "location", "posted_date": "posted_date", "description": "description"},
            "remote": "field",
            "remote_field": "remote",
        }
        offers_hn = portal_fetch.fetch_portal(hn_portal, query="python", opener=lambda url: hn_payload)
        self.assertEqual(len(offers_hn), 1)
        self.assertEqual(offers_hn[0]["company"], "Acme AI")
        self.assertTrue(offers_hn[0]["remote"])

        gh_payload = json.dumps({
            "items": [
                {
                    "title": "Hiring: Staff Rust & AI Engineer",
                    "html_url": "https://github.com/org/repo/issues/42",
                    "repository_url": "https://api.github.com/repos/org/repo",
                    "updated_at": "2026-11-22T09:00:00Z",
                    "labels": [{"name": "remote"}, {"name": "rust"}],
                    "body": "Remote worldwide role building agent infrastructure.",
                }
            ]
        }).encode("utf-8")
        gh_portal = {
            "id": "github-hiring",
            "type": "api",
            "adapter": "github_hiring",
            "fields": {"title": "title", "company": "company", "url": "url", "location": "location", "posted_date": "posted_date", "skills": "skills", "description": "description"},
            "remote": "field",
            "remote_field": "remote",
        }
        offers_gh = portal_fetch.fetch_portal(gh_portal, query="rust", opener=lambda url: gh_payload)
        self.assertEqual(len(offers_gh), 1)
        self.assertEqual(offers_gh[0]["company"], "org/repo")
        self.assertIn("rust", offers_gh[0]["skills"])

    def test_feedback_ranker_learns_and_bounds_delta(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fav_offer = {
                "key": "k-good",
                "company": "AI Corp",
                "portal": "greenhouse",
                "is_direct_ats": True,
                "remote": True,
                "skills": ["Python", "LLMs"],
            }
            bad_offer = {
                "key": "k-bad",
                "company": "Generic Bodyshop",
                "portal": "aggregator",
                "remote": False,
                "skills": ["COBOL"],
            }
            feedback_ranker.record_feedback(root, fav_offer, "favorite")
            feedback_ranker.record_feedback(root, bad_offer, "dismissed")
            events = feedback_ranker.load_feedback(root)
            self.assertEqual(len(events), 2)

            cand_like = {"company": "AI Corp", "portal": "greenhouse", "remote": True, "skills": ["Python"]}
            cand_dislike = {"company": "Generic Bodyshop", "portal": "aggregator", "remote": False, "skills": ["COBOL"]}
            pos_delta = feedback_ranker.score_adjustment(cand_like, events)
            neg_delta = feedback_ranker.score_adjustment(cand_dislike, events)
            self.assertGreater(pos_delta, 0.0)
            self.assertLess(neg_delta, 0.0)
            self.assertLessEqual(abs(pos_delta), 15.0)

            feedback_ranker.reset_feedback(root)
            self.assertEqual(feedback_ranker.load_feedback(root), [])

    def test_pii_sanitizer_redacts_contacts_preserves_dates_and_metrics(self):
        raw = (
            "# Candidate\n"
            "Email: candidate.person@example.com\n"
            "Phone: +34 612 345 678\n"
            "Address: Calle Mayor 14, Vigo\n"
            "2022-2026: Reduced Whisper STT latency by 75% (12.7s -> 4.6s).\n"
        )
        sanitized = pii_sanitizer.sanitize_text_for_cloud(raw)
        self.assertNotIn("candidate.person@example.com", sanitized)
        self.assertNotIn("612 345 678", sanitized)
        self.assertNotIn("Calle Mayor 14", sanitized)
        self.assertIn("[EMAIL_REDACTED]", sanitized)
        self.assertIn("[PHONE_REDACTED]", sanitized)
        self.assertIn("[ADDRESS_REDACTED]", sanitized)
        self.assertIn("2022-2026", sanitized)
        self.assertIn("75%", sanitized)

    def test_estimate_role_salary_bounds(self):
        sr_ai = spain_salary_sync.estimate_role_salary("Senior AI Engineer", seniority="senior", country="España")
        jr_be = spain_salary_sync.estimate_role_salary("Junior Backend Developer", seniority="junior", country="España")
        self.assertTrue(sr_ai["estimated"])
        self.assertGreater(sr_ai["median_eur"], jr_be["median_eur"])


class TestRound2Endpoints(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def _get(self, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=8) as r:
            return json.loads(r.read().decode("utf-8"))

    def _post(self, path, payload):
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.loads(r.read().decode("utf-8"))

    def test_doctor_exclude_fit_breakdown_and_favorites_check_prune(self):
        with tempfile.TemporaryDirectory() as tmp:
            sample = [
                {
                    "key": "keep-1",
                    "title": "Senior AI Engineer",
                    "company": "Product Labs",
                    "location": "Madrid, España",
                    "remote": True,
                    "portal": "greenhouse",
                    "skills": ["Python", "LLMs"],
                    "url": "https://example.org/live-job",
                    "description": "Building local inference pipelines.",
                },
                {
                    "key": "drop-1",
                    "title": "Java Consultant",
                    "company": "Big Consultora SL",
                    "location": "Madrid, España",
                    "remote": False,
                    "portal": "linkedin",
                    "url": "https://example.org/closed-job",
                },
            ]
            with patch.object(server, "ROOT", tmp), \
                 patch.object(server, "read_offers", return_value=sample), \
                 patch.object(server.spain_salary_sync, "lookup_company_intel", return_value={"found": False, "salary": None}):
                # 1. Doctor endpoint
                doc = self._get("/api/portals/doctor")
                self.assertTrue(doc.get("ok"))
                self.assertIsInstance(doc.get("portals"), list)

                # 2. Exclude filter on /api/offers and /api/offers/map
                res_off = self._get("/api/offers?exclude=consultora")
                self.assertEqual([o["key"] for o in res_off.get("offers", [])], ["keep-1"])
                res_map = self._get("/api/offers/map?exclude=consultora&compact=1")
                self.assertEqual([o["key"] for o in res_map.get("offers", [])], ["keep-1"])

                # 3. Describe returns fit_breakdown + market salary estimate fallback
                desc = self._get("/api/offers/describe?key=keep-1")
                det = desc.get("details") or {}
                fb = det.get("fit_breakdown") or {}
                self.assertEqual(set(fb.keys()), {"stack", "seniority", "logistics", "growth"})
                self.assertIn("estimación mercado", det.get("salary", ""))

                # 4. Favorites save, link check (live/closed/unreachable), and safe prune
                self._post("/api/favorites/toggle", {"offer": sample[0]})
                self._post("/api/favorites/toggle", {"offer": sample[1]})
                self._post("/api/favorites/toggle", {"offer": {"key": "keep-2", "title": "Rust Eng", "company": "Unreach", "url": "https://example.org/timeout"}})

                def _fake_check(url, expected_title=None):
                    if "closed-job" in url:
                        return {"verdict": "closed", "reason": "HTTP 404"}
                    if "timeout" in url:
                        return {"verdict": "unreachable", "reason": "timeout"}
                    return {"verdict": "live", "reason": "HTTP 200"}

                with patch.object(server.check_posting_live, "check", side_effect=_fake_check):
                    chk = self._post("/api/favorites/check", {})
                self.assertEqual(chk["checked"], 3)
                self.assertEqual(chk["live"], 1)
                self.assertEqual(chk["closed"], 1)
                self.assertEqual(chk["unreachable"], 1)

                pruned = self._post("/api/favorites/prune", {})
                self.assertEqual(pruned["removed"], 1)
                self.assertEqual(sorted(pruned["keys"]), ["keep-1", "keep-2"])

                # 5. Feedback + reset endpoints
                fb_res = self._post("/api/feedback", {"offer": sample[1], "label": "dismissed"})
                self.assertTrue(fb_res.get("ok"))
                rst_res = self._post("/api/feedback/reset", {})
                self.assertEqual(rst_res.get("count"), 0)

    def test_hn_whoishiring_two_step_story_lookup(self):
        calls = []

        def _two_step_opener(url):
            calls.append(url)
            if "tags=story" in url:
                return json.dumps({
                    "hits": [
                        {"objectID": "111", "title": "Ask HN: Who wants to be hired?"},
                        {"objectID": "222", "title": "Ask HN: Who is hiring? (November 2026)"},
                    ]
                }).encode("utf-8")
            if "tags=comment,story_222" in url:
                return json.dumps({
                    "hits": [
                        {
                            "objectID": "333",
                            "comment_text": "Beta Labs | Staff ML Engineer | Remote (EU)<p>Python &amp; PyTorch.</p>",
                            "created_at": "2026-11-21T12:00:00Z",
                        }
                    ]
                }).encode("utf-8")
            raise AssertionError(f"Unexpected URL: {url}")

        hn_portal = {
            "id": "hn-whoishiring",
            "type": "api",
            "adapter": "hn_whoishiring",
            "fields": {"title": "title", "company": "company", "url": "url", "location": "location", "posted_date": "posted_date", "description": "description"},
            "remote": "field",
            "remote_field": "remote",
        }
        offers = portal_fetch.fetch_portal(hn_portal, query="python", opener=_two_step_opener)
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0]["company"], "Beta Labs")
        self.assertTrue(offers[0]["remote"])

    def test_describe_remote_location_avoids_duplicate_remoto_prefix(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            (tmp / ".opencode" / "dashboard").mkdir(parents=True, exist_ok=True)
            sample = [
                {
                    "key": "rem-es-1",
                    "title": "Backend Python Engineer",
                    "company": "Vortex Labs",
                    "location": "Madrid, Spain",
                    "hiring_jurisdiction": "Remoto · España (Madrid)",
                    "remote": True,
                    "portal": "greenhouse",
                    "skills": ["Python"],
                    "url": "https://example.org/rem-es-1",
                }
            ]
            with patch.object(server, "ROOT", tmp), \
                 patch.object(server, "read_offers", return_value=sample), \
                 patch.object(server.spain_salary_sync, "lookup_company_intel", return_value={"found": False, "salary": None}):
                desc = self._get("/api/offers/describe?key=rem-es-1")
                highlights = (desc.get("details") or {}).get("highlights") or []
                self.assertTrue(highlights)
                self.assertEqual(highlights[0], "Remoto · España (Madrid)")
                self.assertFalse(highlights[0].startswith("Remoto · Remoto"))

    def test_best_match_sorting_prefers_high_skill_match_over_legacy_low_rank_score(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            prof_dir = tmp / ".claude" / "skills" / "job-application-assistant"
            prof_dir.mkdir(parents=True, exist_ok=True)
            (prof_dir / "01-candidate-profile.md").write_text(
                "### Technical Skills\n- **Primary:** Python, FastAPI, Docker, SQL\n",
                encoding="utf-8",
            )
            seen_file = tmp / "seen_jobs.json"
            seen_file.write_text(
                json.dumps({
                    "seen": {
                        "legacy-low": {
                            "title": "Legacy Low Rank Role",
                            "company": "OldCo",
                            "url": "https://example.org/legacy",
                            "rank_score": 18,
                            "skills": ["COBOL"],
                        },
                        "unscored-high": {
                            "title": "Senior Python FastAPI Engineer",
                            "company": "ModernAI",
                            "url": "https://jobs.ashbyhq.com/modernai/1",
                            "rank_score": None,
                            "skills": ["Python", "FastAPI", "Docker", "SQL"],
                        },
                    }
                }),
                encoding="utf-8",
            )
            with patch.object(server, "ROOT", tmp):
                server._OFFERS_CACHE["key"] = None
                offers = server.read_offers(str(seen_file))
            self.assertEqual([o["key"] for o in offers], ["unscored-high", "legacy-low"])
            self.assertGreaterEqual(offers[0]["unified_match_pct"], 80.0)


if __name__ == "__main__":
    unittest.main()
