#!/usr/bin/env python3
"""Offline tests for BOE RSS, deadline extraction, new ATS boards, and 24h freshness filter."""

from __future__ import annotations

import json
import sys
import threading
import unittest
import urllib.request
from datetime import date, timedelta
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


class TestNewSourcesAndDeadlines(unittest.TestCase):
    def test_extract_deadline_es_and_iso(self):
        self.assertEqual(
            oc.extract_deadline("Plazo de inscripción hasta el 18 de diciembre de 2026 en sede."),
            "2026-12-18",
        )
        self.assertEqual(oc.extract_deadline("Deadline: 2026-12-30"), "2026-12-30")
        self.assertEqual(oc.extract_deadline("Hasta el 05/01/2027"), "2027-01-05")

    def test_boe_rss_skips_sumario_and_parses_calls(self):
        xml = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel>
          <item><title>Sumario</title><link>https://www.boe.es/boe/dias/2026/12/03/</link></item>
          <item>
            <title>Resolución ENAIRE 159 Controladores</title>
            <link>https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-9999</link>
            <description>Plazo hasta el 20 de diciembre de 2026.</description>
            <category>Ministerio de Transportes</category>
            <pubDate>Thu, 03 Dec 2026 08:00:00 +0100</pubDate>
          </item>
        </channel></rss>""".encode("utf-8")
        rows = pf._fetch_boe_rss({"id": "boe-empleo"}, limit=10, opener=lambda _u: xml)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["company"], "Ministerio de Transportes")
        self.assertEqual(rows[0]["category"], "institutional")
        self.assertEqual(rows[0]["location"], "España")

    def test_new_remote_ats_boards_and_portals_registered(self):
        ats = json.loads((ROOT / "ats_portals.json").read_text(encoding="utf-8"))
        tokens = {str(b.get("token")).lower() for b in ats.get("boards", [])}
        for tok in ("sanity", "circle", "coinbase", "twilio", "dropbox", "snorkelai"):
            self.assertIn(tok, tokens)

        portals = pf.load_registry(ROOT / "portals.json")
        ids = {p["id"] for p in portals}
        self.assertIn("nodesk", ids)
        self.assertIn("boe-empleo", ids)


class TestFirst24hAndAgeDaysHttp(unittest.TestCase):
    def setUp(self):
        import server
        self._tmp = TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

        today_s = date.today().isoformat()
        old_s = (date.today() - timedelta(days=25)).isoformat()
        seen_path = self.tmp / "seen_jobs.json"
        seen_path.write_text(json.dumps({
            "seen": {
                "fresh-24h": {
                    "title": "AI Engineer",
                    "company": "Sanity",
                    "url": "https://jobs.ashbyhq.com/sanity/1",
                    "location": "Remote (Europe)",
                    "remote": True,
                    "discovered_at": today_s,
                    "description": "Plazo hasta el 22 de diciembre de 2026.",
                },
                "stale-25d": {
                    "title": "Old Role",
                    "company": "OldCo",
                    "url": "https://example.org/old",
                    "location": "Madrid",
                    "discovered_at": old_s,
                },
            }
        }), encoding="utf-8")

        self.p1 = mock.patch.object(server, "SEEN_JOBS_CANDIDATES", (str(seen_path),))
        self.p2 = mock.patch.dict(server._OFFERS_CACHE, {"key": None, "offers": None})
        self.p1.start()
        self.p2.start()
        self.addCleanup(self.p1.stop)
        self.addCleanup(self.p2.stop)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def test_24h_filter_age_days_and_deadline(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/offers?new_24h=1", timeout=10) as r:
            d = json.loads(r.read().decode("utf-8"))
        self.assertEqual(d["total_filtered"], 1)
        self.assertEqual(d["offers"][0]["key"], "fresh-24h")
        self.assertTrue(d["offers"][0]["is_new_24h"])
        self.assertEqual(d["offers"][0]["deadline"], "2026-12-22")

        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/offers", timeout=10) as r2:
            all_d = json.loads(r2.read().decode("utf-8"))
        by_k = {o["key"]: o for o in all_d["offers"]}
        self.assertGreater(by_k["stale-25d"]["age_days"], 21)


if __name__ == "__main__":
    unittest.main()
