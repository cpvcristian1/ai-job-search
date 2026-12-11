#!/usr/bin/env python3
"""Offline tests for GigHunter AI Fase 1 & 2: Freelance gigs, 1-tap proposals, and First-5 fast alerts."""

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

import notifications as notif  # noqa: E402
import offer_classify as oc  # noqa: E402
import outreach_composer as comp  # noqa: E402
import portal_fetch as pf  # noqa: E402


class TestGigHunterPhase1And2(unittest.TestCase):
    def test_freelancer_api_and_opportunity_type(self):
        api_payload = {
            "result": {
                "projects": [{
                    "id": 9901,
                    "title": "Build FastAPI RAG Microservice",
                    "seo_url": "python/build-fastapi-rag",
                    "type": "fixed",
                    "budget": {"minimum": 800, "maximum": 1500},
                    "currency": {"code": "EUR"},
                    "time_submitted": 1796912659,
                    "preview_description": "Need Python & LangChain expert.",
                    "jobs": [{"name": "Python"}, {"name": "FastAPI"}],
                }]
            }
        }
        rows = pf._fetch_freelancer_gigs(
            {"id": "freelancer-gigs"},
            query="python",
            limit=5,
            opener=lambda _u: json.dumps(api_payload).encode("utf-8"),
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["opportunity_type"], "freelance_gig")
        self.assertEqual(rows[0]["budget"]["currency"], "EUR")
        self.assertEqual(rows[0]["url"], "https://www.freelancer.com/projects/python/build-fastapi-rag")
        self.assertEqual(oc.classify_opportunity_type(rows[0]), "freelance_gig")
        self.assertEqual(oc.classify_opportunity_type({"title": "Staff Backend Engineer", "company": "Stripe"}), "direct_role")

    def test_freelance_proposal_and_first5_alerts(self):
        gig = {
            "key": "gig-1",
            "title": "Build FastAPI RAG Microservice",
            "company": "Cliente Freelancer",
            "skills": ["Python", "FastAPI"],
            "budget": {"type": "fixed", "min": 800, "max": 1500, "currency": "EUR"},
            "opportunity_type": "freelance_gig",
            "is_new_24h": True,
            "unified_match_pct": 88,
            "url": "https://www.freelancer.com/projects/python/build-fastapi-rag",
        }
        res = comp.build_freelance_proposal(gig, language="es", root=ROOT)
        self.assertTrue(res["ok"])
        self.assertIn("800-1500 EUR", res["proposal"])
        self.assertIn("48-72h", res["proposal"])

        alerts = notif.select_first5_fast_alerts([gig, {"key": "old-1", "age_days": 5, "is_new_24h": False}], limit=5, root=ROOT)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["key"], "gig-1")
        self.assertTrue(alerts[0]["draft"])


class TestGigHunterHttpEndpoints(unittest.TestCase):
    def setUp(self):
        import server
        self._tmp = TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        seen_path = self.tmp / "seen_jobs.json"
        seen_path.write_text(json.dumps({
            "seen": {
                "gig-fresh": {
                    "title": "Python RAG Freelance Project",
                    "company": "Cliente Freelancer",
                    "url": "https://www.freelancer.com/projects/python/rag-1",
                    "location": "Remote (Freelance)",
                    "remote": True,
                    "opportunity_type": "freelance_gig",
                    "budget": {"type": "fixed", "min": 500, "max": 900, "currency": "USD"},
                    "discovered_at": date.today().isoformat(),
                    "portal": "freelancer-gigs",
                },
                "direct-fresh": {
                    "title": "AI Engineer",
                    "company": "Sanity",
                    "url": "https://jobs.ashbyhq.com/sanity/1",
                    "location": "Remote (Europe)",
                    "remote": True,
                    "discovered_at": date.today().isoformat(),
                    "portal": "greenhouse",
                },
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

    def test_opp_type_filter_alerts_and_proposal_http(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/offers?opp_type=freelance_gig", timeout=10) as r:
            d = json.loads(r.read().decode("utf-8"))
        self.assertEqual(d["total_filtered"], 1)
        self.assertEqual(d["offers"][0]["key"], "gig-fresh")

        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/alerts/first5?limit=5", timeout=10) as r2:
            a = json.loads(r2.read().decode("utf-8"))
        self.assertTrue(a["ok"])
        self.assertEqual(a["count"], 2)
        self.assertTrue(all(x.get("draft") for x in a["alerts"]))

        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/outreach/freelance-proposal",
            data=json.dumps({"offer": d["offers"][0], "language": "es"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=10) as r3:
            p = json.loads(r3.read().decode("utf-8"))
        self.assertTrue(p["ok"])
        self.assertIn("500-900 USD", p["proposal"])

        # Phase 3: client_discovery interview questions via HTTP
        req_iv = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/interview/start",
            data=json.dumps({
                "company": "Cliente Freelancer",
                "role": "FastAPI RAG MVP",
                "mode": "client_discovery",
                "use_ai": False,
                "count": 5,
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req_iv, timeout=10) as r4:
            iv = json.loads(r4.read().decode("utf-8"))
        self.assertTrue(iv["ok"])
        qs_list = (iv.get("session") or {}).get("questions") or iv.get("questions") or []
        cats = [q.get("category") for q in qs_list]
        self.assertIn("client_scope", cats)
        self.assertIn("client_rate", cats)


if __name__ == "__main__":
    unittest.main()
