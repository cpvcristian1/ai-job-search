#!/usr/bin/env python3
"""Offline unit & HTTP tests for `tools/yc_directory_sync.py`, CSV export & YC/CRM endpoints."""
from __future__ import annotations

import json
import sys
import threading
import unittest
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / ".opencode" / "dashboard"))

import outreach_composer as oc
import spontaneous_engine as se
import yc_directory_sync as yds


SAMPLE_YC_RAW = [
    {
        "id": 1,
        "name": "PostHog",
        "slug": "posthog",
        "website": "https://www.posthog.com",
        "batch": "Winter 2020",
        "industry": "B2B",
        "subindustry": "B2B -> Analytics",
        "industries": ["B2B", "Engineering, Product and Design"],
        "all_locations": "San Francisco, CA, USA; Remote",
        "regions": ["United States of America", "Europe", "Remote"],
        "isHiring": True,
        "team_size": 75,
        "one_liner": "Open-source product analytics.",
        "tags": ["Analytics", "Open Source"],
        "status": "Active",
    },
    {
        "id": 2,
        "name": "AcmeES",
        "slug": "acmees",
        "website": "https://acme.es",
        "batch": "Summer 2025",
        "industry": "AI",
        "industries": ["AI"],
        "all_locations": "Madrid, Spain",
        "regions": ["Spain", "Europe"],
        "isHiring": True,
        "team_size": 14,
        "one_liner": "Applied AI agents for logistics.",
        "tags": ["AI"],
        "status": "Active",
    },
    {
        "id": 3,
        "name": "OldUSOnly",
        "slug": "oldusonly",
        "website": "https://oldusonly.com",
        "batch": "Winter 2018",
        "industry": "Fintech",
        "industries": ["Fintech"],
        "all_locations": "New York, NY, USA",
        "regions": ["United States of America"],
        "isHiring": False,
        "team_size": 120,
        "one_liner": "US payroll.",
        "tags": ["Fintech"],
        "status": "Active",
    },
]


class TestYcDirectorySync(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_sync_caching_filters_facets_and_pagination(self):
        calls = {"n": 0}

        def fake_opener(url: str) -> bytes:
            calls["n"] += 1
            return json.dumps(SAMPLE_YC_RAW).encode("utf-8")

        res1 = yds.sync_yc_directory(root=self.tmp, opener=fake_opener)
        self.assertTrue(res1["ok"])
        self.assertFalse(res1["cached"])
        self.assertEqual(res1["total"], 3)
        self.assertEqual(calls["n"], 1)

        # Second call within TTL uses disk cache without hitting opener
        res2 = yds.sync_yc_directory(root=self.tmp, opener=fake_opener)
        self.assertTrue(res2["cached"])
        self.assertEqual(calls["n"], 1)

        vc_map = {
            "acme.es": {
                "domain": "acme.es",
                "mx_verified": True,
                "emails": [{"address": "careers@acme.es", "role_type": "careers", "source_url": "https://acme.es/careers"}],
            }
        }
        eu_hiring = yds.query_yc_companies(
            res2["companies"],
            hiring_only=True,
            eu_remote_only=True,
            verified_contacts=vc_map,
            limit=1,
            offset=0,
        )
        self.assertEqual(eu_hiring["total_all"], 3)
        self.assertEqual(eu_hiring["total_filtered"], 2)
        self.assertTrue(eu_hiring["has_more"])
        # Sorted batch_desc: Summer 2025 (AcmeES) before Winter 2020 (PostHog)
        self.assertEqual(eu_hiring["companies"][0]["name"], "AcmeES")
        self.assertTrue(eu_hiring["companies"][0]["contact_intel"]["mx_verified"])

        page2 = yds.query_yc_companies(
            res2["companies"],
            hiring_only=True,
            eu_remote_only=True,
            verified_contacts=vc_map,
            limit=1,
            offset=1,
        )
        self.assertEqual(page2["companies"][0]["name"], "PostHog")
        self.assertFalse(page2["has_more"])

        only_email = yds.query_yc_companies(res2["companies"], has_email_only=True, verified_contacts=vc_map)
        self.assertEqual([c["name"] for c in only_email["companies"]], ["AcmeES"])

    def test_spontaneous_engine_applies_safety_exclusions_to_yc_companies(self):
        yds.sync_yc_directory(
            root=self.tmp,
            opener=lambda _u: json.dumps(SAMPLE_YC_RAW).encode("utf-8"),
        )
        # Seed a tracker row for PostHog so safety exclusion layer 2 excludes it
        (self.tmp / "job_search_tracker.csv").write_text(
            "date,company,role,url,portal,status\n2026-11-20,PostHog,AI Engineer,https://posthog.com,manual,applied\n",
            encoding="utf-8",
        )
        spain_mock = {"companies": [], "roles": {}}
        out = se.target_companies(city="", radius_km=0, include_yc=True, root=self.tmp, data=spain_mock)
        self.assertTrue(out["ok"])
        eligible_names = {c["name"] for c in out["companies"]}
        excluded_names = {c["name"]: c["exclusion_reason"] for c in out["excluded_companies"]}
        self.assertIn("AcmeES", eligible_names)
        self.assertEqual(excluded_names.get("PostHog"), "already_contacted")


class TestOutreachCsvAndYcHttpEndpoints(unittest.TestCase):
    def setUp(self):
        import server
        self.server_mod = server
        self._tmp = TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

        yds.sync_yc_directory(
            root=self.tmp,
            opener=lambda _u: json.dumps(SAMPLE_YC_RAW).encode("utf-8"),
        )
        self.root_patch = mock.patch.object(server, "ROOT", str(self.tmp))
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def _req(self, path: str, body: dict | None = None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if body is not None else {}
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, headers=headers)
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.read()

    def test_csv_formula_injection_and_yc_crm_roundtrip(self):
        st, raw = self._req("/api/yc/companies?eu_remote=1&hiring=1&limit=10")
        self.assertEqual(st, 200)
        d = json.loads(raw.decode("utf-8"))
        self.assertEqual(d["total_filtered"], 2)

        st_add, raw_add = self._req("/api/campaigns/add-company", {
            "slug": "yc_test",
            "company": "=CMD()",
            "domain": "evil.example",
            "batch": "Winter 2025",
            "to_email": "careers@evil.example",
            "contact_role": "careers",
            "mx_verified": True,
            "source_url": "https://evil.example/careers",
        })
        self.assertEqual(st_add, 200)
        camp = json.loads(raw_add.decode("utf-8"))["campaign"]
        self.assertTrue(camp["items"][0]["mailto_url"].startswith("mailto:careers@evil.example?"))

        st_csv, csv_bytes = self._req("/api/campaigns/yc_test/export.csv")
        self.assertEqual(st_csv, 200)
        csv_text = csv_bytes.decode("utf-8-sig")
        self.assertIn("'=CMD()", csv_text)
        self.assertIn("careers@evil.example", csv_text)

        st_eml, eml_bytes = self._req("/api/campaigns/yc_test/eml?company=" + urllib.parse.quote(camp["items"][0]["company_id"]))
        self.assertEqual(st_eml, 200)
        self.assertIn(b"To: careers@evil.example", eml_bytes)


if __name__ == "__main__":
    unittest.main()
