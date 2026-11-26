#!/usr/bin/env python3
"""API & integration tests for AutoJob Rezi-inspired Phase 1 & Phase 2."""

import json
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import MagicMock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / ".opencode" / "dashboard"))
sys.path.insert(0, str(REPO / "tools"))

import cv_tailor  # noqa: E402
import server  # noqa: E402
import vector_engine  # noqa: E402


class TestPhase1Phase2Api(unittest.TestCase):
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

    def _get(self, path: str) -> dict:
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            return json.loads(resp.read().decode("utf-8"))

    def _post(self, path: str, payload: dict) -> dict:
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            return json.loads(resp.read().decode("utf-8"))

    def test_get_cv_master(self):
        data = self._get("/api/cv/master")
        self.assertTrue(data["ok"])
        self.assertEqual(data["resume"]["schema_version"], "autojob-cv-v1")

    def test_post_cv_score_and_reject_path_traversal(self):
        scored = self._post("/api/cv/score", {
            "job_title": "AI Engineer",
            "job_description": "Requirements: Python, C++, llama.cpp, RAG, Docker.",
        })
        self.assertTrue(scored["ok"])
        self.assertEqual(scored["counts"]["total"], 27)
        self.assertIn("total_score", scored)
        self.assertIn("keyword_summary", scored)

        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/cv/score",
            data=json.dumps({"pdf_relpath": "../secret.pdf"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(ctx.exception.code, 400)

    def test_post_cv_keyword_scan(self):
        res = self._post("/api/cv/keyword-scan", {
            "job_title": "AI Engineer",
            "job_description": "Requirements: Python, C++, Kubernetes, Terraform.",
        })
        self.assertTrue(res["ok"])
        self.assertIn("Python", res["matched_skills"])
        self.assertIn("Kubernetes", res["gap_skills"])
        self.assertIn(res["match_tier"], ("strong", "good", "okay", "stretch"))

    def test_vector_rank_and_offers_expose_transparent_match(self):
        res = self._post("/api/ai/vector-rank", {
            "jobs": [
                {"title": "Python AI Engineer", "company": "Acme", "description": "Python, Docker, FastAPI"},
            ]
        })
        ranked = res["ranked"][0]
        self.assertIn("matched_skills", ranked)
        self.assertIn("gap_skills", ranked)
        self.assertIn("keyword_coverage_pct", ranked)
        self.assertIn("match_tier", ranked)

        offers_res = self._get("/api/offers")
        if not offers_res.get("empty") and offers_res.get("offers"):
            first = offers_res["offers"][0]
            self.assertIn("matched_skills", first)
            self.assertIn("gap_skills", first)
            self.assertIn("keyword_coverage_pct", first)
            self.assertIn("match_tier", first)

    def test_tailor_prompt_carries_confirmed_and_forbidden_claims(self):
        sys_p, user_p = cv_tailor.build_tailor_prompt(
            "Candidate uses Python.",
            {"title": "Backend Engineer", "company": "Acme", "description": "Python, Rust"},
            confirmed_skills=["Python"],
            forbidden_skills=["Rust", "Kubernetes"],
            extra_context="Built CLI tool in Python with 40 tests.",
        )
        self.assertIn("FORBIDDEN", sys_p)
        self.assertIn("CONFIRMED BY CANDIDATE", user_p)
        self.assertIn("Python", user_p)
        self.assertIn("FORBIDDEN / NOT CLAIMED BY CANDIDATE", user_p)
        self.assertIn("Rust, Kubernetes", user_p)
        self.assertIn("Built CLI tool in Python", user_p)


if __name__ == "__main__":
    unittest.main()
