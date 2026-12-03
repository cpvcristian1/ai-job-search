#!/usr/bin/env python3
"""Offline tests for job-radar patterns: 3-valued triage, ADR 0101 staleness, and Freehire adapter."""

from __future__ import annotations

import io
import json
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = ROOT / "tools"
DASH_DIR = ROOT / ".opencode" / "dashboard"
for p in (TOOLS_DIR, DASH_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import offer_classify as oc  # noqa: E402
import portal_fetch as pf  # noqa: E402


class TestThreeValuedTriage(unittest.TestCase):
    def test_geo_eligibility_and_triage_buckets(self):
        # 1. Explicit US-only in description overrides generic remote=True -> ineligible / mismatch
        us_offer = {
            "title": "Backend Engineer",
            "location": "Remote",
            "remote": True,
            "description": "Fully remote role. Must be authorized to work in the US; no visa sponsorship.",
            "unified_match_pct": 88,
        }
        tr1 = oc.evaluate_triage(us_offer)
        self.assertEqual(tr1["geo_eligibility"], "ineligible")
        self.assertEqual(tr1["triage_bucket"], "mismatch")

        # 2. Generic Remote without country/timezone and no salary -> unknown / needs_review (never rejected for missing salary)
        unk_offer = {
            "title": "Python Engineer",
            "location": "Remote",
            "remote": True,
            "description": "Build distributed Python APIs and Kubernetes pipelines.",
            "unified_match_pct": 82,
        }
        tr2 = oc.evaluate_triage(unk_offer)
        self.assertEqual(tr2["geo_eligibility"], "unknown")
        self.assertEqual(tr2["triage_bucket"], "needs_review")

        # 3. EU-compatible + strong score + description -> eligible / match
        eu_offer = {
            "title": "Senior ML Engineer",
            "location": "Remote (EU / CET)",
            "remote": True,
            "remote_scope": "eu_compatible",
            "description": "LLMs, Python, PyTorch in Europe.",
            "unified_match_pct": 85,
        }
        tr3 = oc.evaluate_triage(eu_offer)
        self.assertEqual(tr3["geo_eligibility"], "eligible")
        self.assertEqual(tr3["triage_bucket"], "match")


class TestFreehireAdapter(unittest.TestCase):
    def test_freehire_pagination_and_429_retry_after(self):
        calls = {"n": 0, "sleeps": []}

        def opener(url: str) -> bytes:
            calls["n"] += 1
            if calls["n"] == 1:
                hdrs = {"Retry-After": "1.5"}
                raise urllib.error.HTTPError(url, 429, "Too Many Requests", hdrs, io.BytesIO(b""))
            if "offset=0" in url:
                return json.dumps({
                    "data": [
                        {
                            "id": "fh-1",
                            "title": "AI Engineer",
                            "company": "EuroAI",
                            "url": "https://euroai.eu/jobs/1",
                            "location": "Remote (Europe)",
                            "remote": True,
                            "description": "Python and LLMs across Europe.",
                            "skills": ["Python", "LLMs"],
                            "salary_min": 80000,
                            "salary_max": 110000,
                            "currency": "EUR",
                        }
                    ]
                }).encode("utf-8")
            return json.dumps({"data": []}).encode("utf-8")

        rows = pf._fetch_freehire(
            {"id": "freehire", "url": "https://freehire.me/api/v1/agent/jobs/search", "page_size": 2},
            query="ai",
            limit=5,
            opener=opener,
            sleep_fn=lambda s: calls["sleeps"].append(s),
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["company"], "EuroAI")
        self.assertEqual(rows[0]["remote_scope"], "eu_compatible")
        self.assertEqual(calls["sleeps"], [1.5])

    def test_freehire_rejects_oversized_response(self):
        big = b"x" * (pf._FREEHIRE_MAX_BYTES + 10)
        with self.assertRaises(pf.PortalError):
            pf._fetch_freehire({"id": "freehire"}, limit=5, opener=lambda _u: big)


class TestAdr0101DescribeFreshnessHttp(unittest.TestCase):
    def setUp(self):
        import server
        self._tmp = TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        (self.tmp / "job_scraper").mkdir(parents=True, exist_ok=True)
        self.offer_key = "k-adr-101"
        self.seen_path = self.tmp / "job_scraper" / "seen_jobs.json"
        self.seen_path.write_text(
            json.dumps({
                "seen": {
                    self.offer_key: {
                        "title": "ML Engineer",
                        "company": "MadridAI",
                        "location": "Madrid, Spain",
                        "remote": True,
                        "url": "https://example.org/jobs/1",
                        "description": "Python, PyTorch, Docker in Madrid.",
                        "skills": ["Python", "PyTorch"],
                    }
                }
            }),
            encoding="utf-8",
        )
        self.p_root = mock.patch.object(server, "ROOT", str(self.tmp))
        self.p_seen = mock.patch.object(server, "SEEN_JOBS_CANDIDATES", (str(self.seen_path),))
        self.p_cache = mock.patch.dict(server._OFFERS_CACHE, {"key": None, "offers": None})
        self.p_res = mock.patch.object(server, "_offers_resume_context", return_value=("Python PyTorch", "res-v1"))
        self.p_root.start()
        self.p_seen.start()
        self.p_cache.start()
        self.p_res.start()
        self.addCleanup(self.p_root.stop)
        self.addCleanup(self.p_seen.stop)
        self.addCleanup(self.p_cache.stop)
        self.addCleanup(self.p_res.stop)
        self.server_mod = server

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def _get(self, path: str):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def test_preserves_cached_eval_and_flags_old_settings_until_forced(self):
        st1, d1 = self._get(f"/api/offers/describe?key={self.offer_key}&check_live=0")
        self.assertEqual(st1, 200)
        self.assertFalse(d1["eval_freshness"]["stale"])
        orig_stack = d1["details"]["fit_breakdown"]["stack"]

        # Simulate profile update -> preserves old evaluation and sets old_settings=True
        with mock.patch.object(self.server_mod, "_offers_resume_context", return_value=("Rust Go", "res-v2")):
            st2, d2 = self._get(f"/api/offers/describe?key={self.offer_key}&check_live=0")
            self.assertEqual(st2, 200)
            self.assertTrue(d2["eval_freshness"]["stale"])
            self.assertTrue(d2["eval_freshness"]["old_settings"])
            self.assertEqual(d2["details"]["fit_breakdown"]["stack"], orig_stack)

            # Explicit force=1 recalculates and clears stale flag
            st3, d3 = self._get(f"/api/offers/describe?key={self.offer_key}&check_live=0&force=1")
            self.assertEqual(st3, 200)
            self.assertFalse(d3["eval_freshness"]["stale"])


if __name__ == "__main__":
    unittest.main()
