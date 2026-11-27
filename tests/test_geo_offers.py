#!/usr/bin/env python3
"""Tests for Phase 4: tools/geo_offers.py, Personio/BambooHR in ats_scan.py,
and /api/offers/map + /api/offers/describe HTTP endpoints in server.py.
"""
from __future__ import annotations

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

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / ".opencode" / "dashboard"))

import ats_scan as ats
import geo_offers as go


class TestGeoOffers(unittest.TestCase):
    def test_geolocate_spanish_cities_and_remote_jurisdiction(self):
        es_rem = go.geolocate_offer({
            "title": "Senior AI Engineer",
            "location": "Madrid, Spain (Remote)",
            "remote": True,
            "workplace": "remote",
            "url": "https://job-boards.greenhouse.io/acme/jobs/123",
            "portal": "spanish-top-tech",
        })
        self.assertEqual(es_rem["hub_id"], "es-madrid")
        self.assertEqual(es_rem["country"], "España")
        self.assertEqual(es_rem["hiring_jurisdiction"], "Remoto · España (Madrid)")
        self.assertEqual(es_rem["jurisdiction_scope"], "ES")
        self.assertEqual(es_rem["ats_provider"], "greenhouse")
        self.assertTrue(es_rem["is_direct_ats"])

    def test_remote_us_only_vs_emea_vs_global(self):
        us = go.geolocate_offer({
            "title": "Staff ML Engineer",
            "location": "US Only",
            "remote": True,
            "url": "https://remoteok.com/remote-jobs/1",
            "portal": "remoteok",
        })
        self.assertEqual(us["jurisdiction_scope"], "US")
        self.assertIn("US Only", us["hiring_jurisdiction"])
        self.assertFalse(us["is_direct_ats"])

        emea = go.geolocate_offer({
            "title": "Backend Engineer",
            "location": "Home Based - EMEA",
            "remote": True,
            "url": "https://job-boards.greenhouse.io/canonical/jobs/1",
            "portal": "spanish-top-tech",
        })
        self.assertEqual(emea["hub_id"], "eu-emea")
        self.assertEqual(emea["jurisdiction_scope"], "EU")
        self.assertIn("Europa / EMEA", emea["hiring_jurisdiction"])

        gl = go.geolocate_offer({
            "title": "Full Stack Engineer",
            "location": "Worldwide",
            "remote": True,
            "url": "https://remotive.com/remote-jobs/123",
            "portal": "remotive",
        })
        self.assertEqual(gl["hub_id"], "global-remote")
        self.assertEqual(gl["jurisdiction_scope"], "GLOBAL")

    def test_galicia_and_hybrid_onsite_jurisdiction(self):
        vigo = go.geolocate_offer({
            "title": "Embedded C++ Engineer",
            "location": "Vigo, Galicia",
            "remote": False,
            "workplace": "onsite",
            "url": "https://careers.indragroup.com/job/1",
        })
        self.assertEqual(vigo["hub_id"], "es-vigo")
        self.assertEqual(vigo["hiring_jurisdiction"], "Presencial · Vigo (España)")

        bcn = go.geolocate_offer({
            "title": "Platform Engineer",
            "location": "Barcelona",
            "remote": False,
            "workplace": "hybrid",
            "url": "https://accenture.wd103.myworkdayjobs.com/Acc/job/1",
        })
        self.assertEqual(bcn["hub_id"], "es-barcelona")
        self.assertEqual(bcn["ats_provider"], "workday")
        self.assertTrue(bcn["is_direct_ats"])
        self.assertEqual(bcn["hiring_jurisdiction"], "Híbrido · Barcelona (España)")

    def test_detect_ats_provider_matrix(self):
        cases = [
            ("https://jobs.ashbyhq.com/linear/a1", "ashby", True),
            ("https://jobs.lever.co/demo/l1", "lever", True),
            ("https://acme.jobs.personio.de/job/42", "personio", True),
            ("https://acme.bamboohr.com/careers/15", "bamboohr", True),
            ("https://www.linkedin.com/jobs/view/999", "linkedin", False),
        ]
        for url, want_prov, want_direct in cases:
            res = go.detect_ats_provider(url)
            self.assertEqual(res["ats_provider"], want_prov)
            self.assertEqual(res["is_direct_ats"], want_direct)

    def test_cluster_aggregation_and_sorting(self):
        offers = [
            {
                "key": "k1",
                "title": "AI Engineer",
                "company": "EmpA",
                "location": "Madrid, Spain",
                "remote": False,
                "workplace": "hybrid",
                "first_seen": "2026-11-10",
                "rank_score": 88,
                "keyword_coverage_pct": 80,
                "skills": ["Python", "PyTorch"],
                "url": "https://jobs.ashbyhq.com/empa/1",
                "portal": "spanish-top-tech",
            },
            {
                "key": "k2",
                "title": "Junior QA",
                "company": "EmpB",
                "location": "Madrid, Spain",
                "remote": True,
                "workplace": "remote",
                "first_seen": "2026-11-24",
                "rank_score": 45,
                "keyword_coverage_pct": 30,
                "skills": ["Selenium"],
                "url": "https://remoteok.com/remote-jobs/2",
                "portal": "remoteok",
            },
            {
                "key": "k3",
                "title": "C++ Embedded Dev",
                "company": "EmpC",
                "location": "Vigo, Spain",
                "remote": False,
                "workplace": "onsite",
                "first_seen": "2026-11-20",
                "rank_score": 82,
                "keyword_coverage_pct": 75,
                "skills": ["C++", "RTOS"],
                "url": "https://acme.bamboohr.com/careers/3",
                "portal": "ats",
            },
        ]
        best = go.build_offers_map_payload(offers, sort_by="best_match")
        self.assertTrue(best["ok"])
        self.assertEqual(best["total_offers"], 3)
        self.assertEqual(best["total_clusters"], 2)
        self.assertEqual([o["key"] for o in best["offers"]], ["k1", "k3", "k2"])

        newest = go.build_offers_map_payload(offers, sort_by="newest_first")
        self.assertEqual([o["key"] for o in newest["offers"]], ["k2", "k3", "k1"])

        madrid_cl = next(c for c in best["clusters"] if c["id"] == "es-madrid")
        self.assertEqual(madrid_cl["count"], 2)
        self.assertGreater(madrid_cl["radii"]["outer"], madrid_cl["radii"]["mid"])
        self.assertGreater(madrid_cl["radii"]["mid"], madrid_cl["radii"]["inner"])

        direct_only = go.build_offers_map_payload(offers, only_direct_ats=True)
        self.assertEqual([o["key"] for o in direct_only["offers"]], ["k1", "k3"])

        vigo_drill = go.build_offers_map_payload(offers, hub_id="es-vigo")
        self.assertEqual(len(vigo_drill["offers"]), 1)
        self.assertEqual(vigo_drill["offers"][0]["key"], "k3")

        multi_hub = go.build_offers_map_payload(offers, hub_id="es-madrid,es-vigo")
        self.assertEqual({o["key"] for o in multi_hub["offers"]}, {"k1", "k2", "k3"})
        self.assertEqual(multi_hub["visible_offers_count"], 3)

    def test_map_query_matches_description_and_ats_label(self):
        offers = [
            {
                "key": "d1",
                "title": "Backend Engineer",
                "company": "Acme",
                "location": "Madrid, Spain",
                "description": "Integration with Google Cloud Pub/Sub and BigQuery.",
                "url": "https://boards.greenhouse.io/acme/jobs/1",
                "portal": "ats",
            },
            {
                "key": "d2",
                "title": "Frontend Engineer",
                "company": "Beta",
                "location": "Barcelona, Spain",
                "description": "React and TypeScript dashboard.",
                "url": "https://boards.greenhouse.io/beta/jobs/2",
                "portal": "ats",
            },
        ]
        res = go.build_offers_map_payload(offers, query="Google")
        self.assertEqual([o["key"] for o in res["offers"]], ["d1"])
        self.assertEqual(res["total_offers"], 1)


class TestAtsScanNewProviders(unittest.TestCase):
    def test_scan_personio_xml(self):
        xml = """<?xml version="1.0" encoding="UTF-8"?>
        <workzag-jobs>
          <position>
            <id>7712</id>
            <name>Machine Learning Engineer (Remote)</name>
            <office>Madrid</office>
            <additionalOffices><office>Barcelona</office></additionalOffices>
            <schedule>Full-time</schedule>
            <yearsOfExperience>2-4</yearsOfExperience>
            <createdAt>2026-11-18T10:15:00+01:00</createdAt>
          </position>
        </workzag-jobs>"""
        with mock.patch.object(ats, "fetch_text", return_value=(xml, None)):
            jobs, err = ats.scan_personio({"company": "HolaTech", "token": "holatech"})
        self.assertIsNone(err)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["source"], "personio")
        self.assertEqual(jobs[0]["date"], "2026-11-18")
        self.assertIn("Madrid", jobs[0]["location"])
        self.assertIn("holatech.jobs.personio.de/job/7712", jobs[0]["url"])

    def test_scan_bamboohr_json(self):
        payload = {
            "result": [
                {
                    "id": 901,
                    "jobOpeningName": "Python Backend Developer",
                    "location": {"city": "Bilbao", "state": "PV", "country": "Spain"},
                    "isRemote": True,
                    "datePosted": "2026-11-19",
                }
            ]
        }
        with mock.patch.object(ats, "fetch_json", return_value=(payload, None)):
            jobs, err = ats.scan_bamboohr({"company": "BilbaoAI", "token": "bilbaoai"})
        self.assertIsNone(err)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["source"], "bamboohr")
        self.assertEqual(jobs[0]["date"], "2026-11-19")
        self.assertIn("(remote)", jobs[0]["location"])
        self.assertIn("bilbaoai.bamboohr.com/careers/901", jobs[0]["url"])


class TestMapAndDescribeHttpEndpoints(unittest.TestCase):
    def setUp(self):
        import server
        self.server_mod = server
        self._tmp = TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

        seen_path = self.tmp / "seen_jobs.json"
        seen_path.write_text(json.dumps({
            "seen": {
                "offer-md-1": {
                    "title": "Senior Python AI Engineer",
                    "company": "Glovo",
                    "url": "https://jobs.greenhouse.io/glovo/jobs/55",
                    "location": "Madrid, Spain (Remote)",
                    "remote": True,
                    "first_seen": "2026-11-22",
                    "rank_score": 91,
                    "fit": "high",
                    "skills": ["Python", "Docker", "Kubernetes"],
                    "portal": "spanish-top-tech",
                },
                "offer-us-2": {
                    "title": "Support Agent",
                    "company": "RemoteCo",
                    "url": "https://remotive.com/remote-jobs/88",
                    "location": "US Only",
                    "remote": True,
                    "first_seen": "2026-11-24",
                    "rank_score": 30,
                    "fit": "low",
                    "skills": ["Zendesk"],
                    "portal": "remotive",
                },
            }
        }), encoding="utf-8")

        self.patcher_candidates = mock.patch.object(server, "SEEN_JOBS_CANDIDATES", (str(seen_path),))
        self.patcher_cache = mock.patch.dict(server._OFFERS_CACHE, {"key": None, "offers": None})
        self.patcher_candidates.start()
        self.patcher_cache.start()
        self.addCleanup(self.patcher_candidates.stop)
        self.addCleanup(self.patcher_cache.stop)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def _get(self, path: str):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def test_map_endpoint_clusters_and_direct_ats_filter(self):
        status, data = self._get("/api/offers/map?direct_ats=1")
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["total_offers"], 1)
        self.assertEqual(data["offers"][0]["key"], "offer-md-1")
        self.assertEqual(data["offers"][0]["hiring_jurisdiction"], "Remoto · España (Madrid)")
        self.assertEqual(data["clusters"][0]["id"], "es-madrid")

    def test_map_endpoint_pagination_offset_and_has_more(self):
        status, p0 = self._get("/api/offers/map?limit=1&offset=0")
        self.assertEqual(status, 200)
        self.assertEqual(len(p0["offers"]), 1)
        self.assertEqual(p0["offset"], 0)
        self.assertTrue(p0["has_more"])

        status, p1 = self._get("/api/offers/map?limit=1&offset=1")
        self.assertEqual(status, 200)
        self.assertEqual(len(p1["offers"]), 1)
        self.assertEqual(p1["offset"], 1)
        self.assertFalse(p1["has_more"])
        self.assertNotEqual(p0["offers"][0]["key"], p1["offers"][0]["key"])

    def test_describe_endpoint_returns_scan_and_404_when_missing(self):
        status, data = self._get("/api/offers/describe?key=offer-md-1")
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["offer"]["company"], "Glovo")
        self.assertIn("coverage_pct", data["keyword_scan"])

        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/offers/describe?key=does-not-exist")
        self.assertEqual(ctx.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
