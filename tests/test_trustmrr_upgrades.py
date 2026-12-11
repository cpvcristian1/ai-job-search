#!/usr/bin/env python3
"""Offline tests for TrustMRR upgrades: Market Reality Calc, SM-2 Flashcards, and Portfolio HTML."""

from __future__ import annotations

import json
import sys
import threading
import unittest
import urllib.request
from datetime import date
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

import flashcards_engine as fc  # noqa: E402
import portfolio_builder as pb  # noqa: E402


class TestFlashcardsAndPortfolio(unittest.TestCase):
    def test_sm2_flashcards_streak_and_focus_sorting(self):
        st = {"cards": {}, "streak_days": 0, "last_study_date": ""}
        d1 = date(2026, 12, 10)
        fc.record_answer("py-gil", False, st, today=d1)
        self.assertEqual(st["cards"]["py-gil"]["status"], "weak")
        self.assertEqual(st["streak_days"], 1)

        d2 = date(2026, 12, 11)
        fc.record_answer("ai-rag-chunk", True, st, today=d2)
        self.assertEqual(st["cards"]["ai-rag-chunk"]["status"], "review")
        self.assertEqual(st["streak_days"], 2)

        due = fc.select_due_cards(st, focus_skills=["kubernetes"], limit=3, today=d2)
        self.assertTrue(due["ok"])
        self.assertEqual(due["cards"][0]["id"], "k8s-probe")

    def test_portfolio_html_escapes_and_renders_sections(self):
        html_out = pb.build_portfolio_html(
            {
                "contact": {"name": "Cristian <Dev>", "github": "cpvcristian1"},
                "skills": ["Python", "FastAPI", "RAG"],
                "projects": [{"name": "AutoJob", "tech": "Python, JS", "summary": "Job radar"}],
            }
        )
        self.assertIn("Cristian &lt;Dev&gt;", html_out)
        self.assertIn("https://github.com/cpvcristian1", html_out)
        self.assertIn("AutoJob", html_out)


class TestTrustMrrHttpEndpoints(unittest.TestCase):
    def setUp(self):
        import server
        self._tmp = TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        seen_path = self.tmp / "seen_jobs.json"
        seen_path.write_text(json.dumps({
            "seen": {
                "o1": {"title": "AI Eng", "company": "Glovo", "location": "Madrid, Spain", "remote": True, "salary": {"min": 60000, "max": 80000}},
                "o2": {"title": "Ops", "company": "LocalCo", "location": "Austin, US", "remote": False, "salary": {"min": 30000, "max": 35000}},
            }
        }), encoding="utf-8")

        self.p0 = mock.patch.object(server, "ROOT", str(self.tmp))
        self.p1 = mock.patch.object(server, "SEEN_JOBS_CANDIDATES", (str(seen_path),))
        self.p2 = mock.patch.dict(server._OFFERS_CACHE, {"key": None, "offers": None})
        self.p0.start()
        self.p1.start()
        self.p2.start()
        self.addCleanup(self.p0.stop)
        self.addCleanup(self.p1.stop)
        self.addCleanup(self.p2.stop)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def test_market_reality_flashcards_and_portfolio_http(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/market/reality?remote=1&spain=1&min_salary=50000", timeout=10) as r:
            m = json.loads(r.read().decode("utf-8"))
        self.assertEqual(m["total_catalog"], 2)
        self.assertEqual(m["matching_count"], 1)
        self.assertEqual(m["market_pct"], 50.0)

        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/flashcards/due?skills=python&limit=3", timeout=10) as r2:
            d = json.loads(r2.read().decode("utf-8"))
        self.assertEqual(len(d["cards"]), 3)

        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/flashcards/answer",
            data=json.dumps({"card_id": d["cards"][0]["id"], "correct": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=10) as r3:
            ans = json.loads(r3.read().decode("utf-8"))
        self.assertTrue(ans["ok"])
        self.assertEqual(ans["streak_days"], 1)

        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/portfolio/export", timeout=10) as r4:
            pf_doc = json.loads(r4.read().decode("utf-8"))
        self.assertTrue(pf_doc["ok"])
        self.assertIn("<!doctype html>", pf_doc["html"].lower())


if __name__ == "__main__":
    unittest.main()
