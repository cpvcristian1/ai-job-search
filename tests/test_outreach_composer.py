#!/usr/bin/env python3
"""Tests for Phase 8: tools/outreach_composer.py (variables, .eml export, campaign CRUD)."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / ".opencode" / "dashboard"))

import outreach_composer as oc_comp

SAMPLE_DATA = {
    "companies": [
        {
            "name": "Cabify",
            "cities": ["Madrid"],
            "size": "501-1000",
            "employees": 800,
            "n": 45,
            "web": "https://cabify.com",
            "about": {"es": "Plataforma de movilidad urbana con logística en tiempo real."},
        },
        {
            "name": "Factorial HR",
            "cities": ["Barcelona"],
            "size": "501-1000",
            "employees": 900,
            "n": 25,
            "web": "https://factorialhr.com",
            "about": {"es": "Plataforma SaaS cloud de recursos humanos B2B."},
        },
        {
            "name": "Marine Instruments",
            "cities": ["Nigrán", "Vigo"],
            "size": "51-200",
            "employees": 140,
            "n": 3,
            "web": "https://marineinstruments.es",
            "about": {"es": "Desarrollo de hardware embebido y drones."},
        },
    ],
    "company_cells": {},
}


class TestOutreachComposer(unittest.TestCase):
    def test_render_outreach_sample_substitutes_all_variables_and_builds_eml(self):
        resume = {
            "header": {"name": "Cristian Pereira", "email": "cristian@example.com", "linkedin": "https://linkedin.com/in/test"},
            "skills": [{"category": "Primary", "items": ["C++", "Python", "llama.cpp"], "enabled": True}],
            "projects": [{"name": "VOXLOCAL", "tech": "C++, Whisper", "bullets": ["Latencia -75%."], "enabled": True}],
            "experience": [],
        }
        comp = {
            "id": "cabify",
            "name": "Cabify",
            "cities": ["Madrid"],
            "sector": "E-commerce & Marketplace",
            "about_es": "Plataforma de movilidad urbana con ingeniería de datos en tiempo real.",
            "web": "https://cabify.com",
        }
        res = oc_comp.render_outreach_sample(comp, role_title="Senior AI Engineer", resume=resume, language="es", use_ai=False)
        self.assertEqual(res["company"], "Cabify")
        self.assertIn("Cabify", res["subject"])
        self.assertIn("Senior AI Engineer", res["subject"])
        self.assertIn("VOXLOCAL", res["body"])
        self.assertIn("Cristian Pereira", res["body"])
        self.assertNotIn("{{", res["body"])
        self.assertTrue(res["mailto_url"].startswith("mailto:?subject="))

        eml = oc_comp.build_eml_bytes(res["subject"], res["body"], sender_name="Cristian Pereira", sender_email="cristian@example.com")
        eml_txt = eml.decode("utf-8", errors="replace")
        self.assertIn("X-Unsent: 1", eml_txt)
        self.assertIn("X-AutoJob-Human-Review: required", eml_txt)

    def test_campaign_lifecycle_exclusion_and_manual_send_tracker_sync(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            camp = oc_comp.create_campaign(
                role_title="Backend Engineer",
                city="",
                radius_km=0,
                language="es",
                sample_limit=2,
                use_ai=False,
                slug="camp_test_1",
                root=root,
                data=SAMPLE_DATA,
            )
            self.assertEqual(camp["slug"], "camp_test_1")
            self.assertEqual(camp["stats"]["by_status"]["ready"], 2)
            self.assertGreaterEqual(len(camp["items"]), 3)

            # Confirm one manually sent and verify CSV tracker sync
            first_id = camp["items"][0]["company_id"]
            updated = oc_comp.update_campaign_item_status(
                "camp_test_1",
                company_id=first_id,
                status="sent_manual",
                sync_tracker=True,
                root=root,
            )
            self.assertEqual(updated["stats"]["by_status"]["sent_manual"], 1)
            self.assertEqual(updated["stats"]["actioned_count"], 1)
            tracker = root / "job_search_tracker.csv"
            self.assertTrue(tracker.is_file())
            self.assertIn("spontaneous-outreach", tracker.read_text(encoding="utf-8"))

            listed = oc_comp.list_campaigns(root=root)
            self.assertEqual(len(listed), 1)
            self.assertEqual(listed[0]["slug"], "camp_test_1")


class TestCampaignsHttpEndpoints(unittest.TestCase):
    def setUp(self):
        import server
        self._tmp = TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

        js_dir = self.tmp / "job_scraper"
        js_dir.mkdir(parents=True)
        (js_dir / "spain_salaries_cache.json").write_text(json.dumps(SAMPLE_DATA), encoding="utf-8")

        import threading
        from http.server import ThreadingHTTPServer
        from unittest import mock

        self.patch_root = mock.patch.object(server, "ROOT", str(self.tmp))
        self.patch_root.start()
        self.addCleanup(self.patch_root.stop)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def _req(self, method: str, path: str, body: dict | None = None):
        import urllib.request
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, headers=headers, method=method)
        with urllib.request.urlopen(r, timeout=10) as resp:
            raw = resp.read()
            ctype = resp.headers.get("Content-Type", "")
            return resp.status, (json.loads(raw.decode("utf-8")) if "json" in ctype else raw)

    def test_campaign_api_full_flow_and_eml_download(self):
        st, prev = self._req("POST", "/api/campaigns/preview-market", {
            "role_title": "AI Engineer",
            "city": "",
            "radius_km": 0,
        })
        self.assertEqual(st, 200)
        self.assertTrue(prev["ok"])
        self.assertEqual(prev["market_highlights"]["eligible_count"], 3)
        self.assertGreaterEqual(len(prev["samples"]), 1)

        st_c, created = self._req("POST", "/api/campaigns/create", {
            "role_title": "AI Engineer",
            "city": "",
            "radius_km": 0,
            "slug": "http_camp_1",
            "sample_limit": 2,
        })
        self.assertEqual(st_c, 200)
        camp = created["campaign"]
        self.assertEqual(camp["stats"]["by_status"]["ready"], 2)

        first_cid = camp["items"][0]["company_id"]
        st_e, eml_bytes = self._req("GET", f"/api/campaigns/http_camp_1/eml?company={first_cid}")
        self.assertEqual(st_e, 200)
        self.assertIn(b"X-Unsent: 1", eml_bytes)

        st_u, upd = self._req("POST", "/api/campaigns/http_camp_1/item-status", {
            "company_id": first_cid,
            "status": "sent_manual",
        })
        self.assertEqual(st_u, 200)
        self.assertEqual(upd["campaign"]["stats"]["by_status"]["sent_manual"], 1)

        st_x, excl = self._req("POST", "/api/campaigns/http_camp_1/exclusions", {
            "sectors_excluded": ["Industria & IoT"],
        })
        self.assertEqual(st_x, 200)
        self.assertEqual(excl["campaign"]["exclusions_summary"]["counts"]["sector"], 1)


if __name__ == "__main__":
    unittest.main()
