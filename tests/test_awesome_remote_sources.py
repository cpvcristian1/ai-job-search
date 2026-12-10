#!/usr/bin/env python3
"""Offline tests for fdespain MCP, hardened RSS (unescaped & / at-company), 8 IT feeds, and scam_signals."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import offer_classify as oc  # noqa: E402
import portal_fetch as pf  # noqa: E402


class TestAwesomeRemoteAndFdeSpain(unittest.TestCase):
    def test_fdespain_mcp_parses_streamable_http_results(self):
        payload = {
            "result": {
                "content": [{
                    "type": "text",
                    "text": json.dumps({
                        "total": 1,
                        "results": [{
                            "id": "fde-1",
                            "title": "Forward Deployed Engineer (LLM)",
                            "company": "Orange",
                            "where": "Madrid · hybrid",
                            "cities": ["Madrid"],
                            "countries": ["ES"],
                            "work_mode": "hybrid",
                            "seniority": "mid",
                            "categories": ["fde", "llm_agents"],
                            "summary": "Desplegar aplicaciones de IA.",
                            "published_at": "2026-12-09T16:05:51.000Z",
                            "url_original": "https://orange.jobs/fde-1",
                        }],
                    }),
                }],
            }
        }
        rows = pf._fetch_fdespain_mcp(
            {"id": "fdespain", "url": "https://www.fdespain.com/mcp"},
            limit=10,
            opener=lambda _u, _body=None: json.dumps(payload).encode("utf-8"),
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["company"], "Orange")
        self.assertEqual(rows[0]["url"], "https://orange.jobs/fde-1")
        self.assertEqual(rows[0]["remote_scope"], "eu_compatible")
        self.assertIn("fde", rows[0]["skills"])

        # Falls back to recent_jobs when search_jobs returns empty
        seen_methods = []
        def fallback_opener(_u, body=None):
            req_doc = json.loads(body.decode("utf-8"))
            t = req_doc["params"]["name"]
            seen_methods.append(t)
            if t == "search_jobs":
                return json.dumps({"result": {"content": [{"type": "text", "text": json.dumps({"results": []})}]}}).encode("utf-8")
            return json.dumps(payload).encode("utf-8")
        fb_rows = pf._fetch_fdespain_mcp({"id": "fdespain", "url": "https://www.fdespain.com/mcp"}, query="llama.cpp", limit=10, opener=fallback_opener)
        self.assertEqual(seen_methods, ["search_jobs", "recent_jobs"])
        self.assertEqual(len(fb_rows), 1)

    def test_rss_sanitizes_unescaped_ampersand_and_extracts_company(self):
        xml = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel>
          <item>
            <title>Senior Go &amp; Rust Engineer at Tailscale</title>
            <link>https://nodesk.co/remote-jobs/tailscale-1/</link>
            <description>Build R&D infra & systems.</description>
            <pubDate>Thu, 10 Dec 2026 09:00:00 +0000</pubDate>
          </item>
        </channel></rss>""".encode("utf-8")
        items = pf._fetch_rss({"id": "nodesk", "url": "https://nodesk.co/remote-jobs/index.xml"}, "", 10, opener=lambda _u: xml)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Senior Go & Rust Engineer")
        self.assertEqual(items[0]["company"], "Tailscale")

    def test_scam_signals_force_mismatch_triage(self):
        scam_offer = {
            "title": "Remote Data Entry",
            "company": "UnknownCo",
            "location": "Remote (Spain)",
            "remote": True,
            "description": "Interview exclusively via Telegram. We will send a mobile check deposit for equipment vendor.",
            "unified_match_pct": 90,
        }
        tr = oc.evaluate_triage(scam_offer)
        self.assertTrue(tr["scam_signals"])
        self.assertEqual(tr["triage_bucket"], "mismatch")

        clean_offer = {
            "title": "Senior Python Engineer",
            "company": "Tailscale",
            "location": "Remote (Europe)",
            "remote": True,
            "description": "Python, Go, Kubernetes across EU timezones.",
            "unified_match_pct": 85,
        }
        self.assertEqual(oc.detect_scam_signals(clean_offer), [])

    def test_new_portals_registered_and_unique(self):
        portals = pf.load_registry(ROOT / "portals.json")
        ids = [p["id"] for p in portals]
        self.assertEqual(len(ids), len(set(ids)))
        for expected in (
            "fdespain", "realworkfromanywhere-dev", "moaijobs-ai",
            "pyjobs", "typescriptjobs", "golangprojects", "4dayweek", "swissdevjobs", "embedded-jobs",
        ):
            self.assertIn(expected, ids)

    def test_embedded_jobs_parses_slug_and_company(self):
        html_b = b'<a href="https://embedded.jobs/job/Software-Engineer-Embedded-with-AVIO-cf74f0">x</a>'
        rows = pf._fetch_embedded_jobs({"id": "embedded-jobs"}, limit=10, opener=lambda _u: html_b)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "Software Engineer Embedded")
        self.assertEqual(rows[0]["company"], "AVIO")


if __name__ == "__main__":
    unittest.main()
