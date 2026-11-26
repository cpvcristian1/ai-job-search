"""Tests for mobile health endpoint, CORS support, and bind options."""
import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / ".opencode" / "dashboard"))

import server


class TestMobileApi(unittest.TestCase):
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

    def test_health_returns_ok_and_version(self):
        url = f"http://127.0.0.1:{self.port}/api/health"
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(data.get("ok"))
            self.assertEqual(data.get("name"), "AutoJob")
            self.assertEqual(data.get("version"), "1.0.0")

    def test_cors_allows_capacitor_android(self):
        url = f"http://127.0.0.1:{self.port}/api/health"
        req = urllib.request.Request(url, headers={"Origin": "https://localhost"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.headers.get("Access-Control-Allow-Origin"), "https://localhost")
            self.assertEqual(resp.headers.get("Vary"), "Origin")

    def test_cors_allows_capacitor_ios(self):
        url = f"http://127.0.0.1:{self.port}/api/health"
        req = urllib.request.Request(url, headers={"Origin": "capacitor://localhost"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.headers.get("Access-Control-Allow-Origin"), "capacitor://localhost")

    def test_cors_denies_unlisted_origin(self):
        url = f"http://127.0.0.1:{self.port}/api/health"
        req = urllib.request.Request(url, headers={"Origin": "https://malicious-site.com"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIsNone(resp.headers.get("Access-Control-Allow-Origin"))

    def test_options_preflight_allows_capacitor(self):
        url = f"http://127.0.0.1:{self.port}/api/jobs"
        req = urllib.request.Request(url, method="OPTIONS", headers={"Origin": "https://localhost"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            self.assertEqual(resp.status, 204)
            self.assertEqual(resp.headers.get("Access-Control-Allow-Origin"), "https://localhost")
            self.assertIn("POST", resp.headers.get("Access-Control-Allow-Methods", ""))

    def test_tracker_lifecycle_endpoint(self):
        url = f"http://127.0.0.1:{self.port}/api/tracker/lifecycle"
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertIn("empty", data)
            self.assertIn("rows", data)

    def test_ai_status_endpoint(self):
        url = f"http://127.0.0.1:{self.port}/api/ai/status"
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertIn(data.get("mode"), ("local_only", "api_first", "local_first", "api_only"))
            self.assertIn("cloud_api", data)
            self.assertEqual(data["cloud_api"].get("default_provider"), "nvidia_nim")
            self.assertIn("tier1_vector_engine", data)
            self.assertIn("tier2_local_slm", data)
            self.assertIn("llamacpp", data["tier2_local_slm"])

    def test_ai_vector_profile_endpoint(self):
        url = f"http://127.0.0.1:{self.port}/api/ai/vector-profile"
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertIn("mode", data)
            self.assertIn("digest", data)
            self.assertIn("sparse_terms_count", data)

    def test_ai_vector_rank_endpoint(self):
        url = f"http://127.0.0.1:{self.port}/api/ai/vector-rank"
        payload = json.dumps({
            "jobs": [
                {"title": "Backend Python Engineer", "company": "Acme", "description": "Python, APIs"}
            ]
        }).encode("utf-8")
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertIn("ranked", data)
            self.assertEqual(data.get("total_ranked"), 1)
            self.assertIn("vector_similarity", data["ranked"][0])

    def test_mobile_config_js_is_served(self):
        url = f"http://127.0.0.1:{self.port}/mobile-config.js"
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("application/javascript", resp.headers.get("Content-Type", ""))
            body = resp.read().decode("utf-8")
            self.assertIn("MobileConfig", body)

    def test_payload_too_large_returns_413(self):
        url = f"http://127.0.0.1:{self.port}/api/settings"
        oversized = b'{"model":"' + (b"x" * (1024 * 1024 + 64)) + b'"}'
        req = urllib.request.Request(
            url, data=oversized,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(ctx.exception.code, 413)

    def test_bearer_token_auth_when_configured(self):
        import os
        old = os.environ.get("AUTOJOB_API_TOKEN")
        os.environ["AUTOJOB_API_TOKEN"] = "test-secret-token"
        try:
            # /api/health stays accessible and reports auth_required
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/health", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertTrue(json.loads(resp.read().decode("utf-8")).get("auth_required"))

            # /api/jobs without token is rejected with 401
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/jobs", timeout=5)
            self.assertEqual(ctx.exception.code, 401)

            # /api/jobs with valid Bearer token succeeds
            req = urllib.request.Request(
                f"http://127.0.0.1:{self.port}/api/jobs",
                headers={"Authorization": "Bearer test-secret-token"},
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
        finally:
            if old is None:
                os.environ.pop("AUTOJOB_API_TOKEN", None)
            else:
                os.environ["AUTOJOB_API_TOKEN"] = old

    def test_salary_endpoint_requires_company_or_returns_attribution(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/salary", timeout=5)
        self.assertEqual(ctx.exception.code, 400)

        from unittest.mock import patch
        with patch.object(server.spain_salary_sync, "load_spain_data", return_value={"companies": [], "cells": {}, "company_cells": {}}):
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/salary?company=Acme", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(data.get("ok"))
                self.assertIn("CC BY-SA 4.0", data.get("attribution", ""))

    def test_inspect_form_endpoint(self):
        url = f"http://127.0.0.1:{self.port}/api/offer/inspect-form"
        payload = json.dumps({"url": "https://example.com/jobs/1"}).encode("utf-8")
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(data.get("provider"), "unsupported")

    def test_favorites_toggle_and_describe_details(self):
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            sample_offer = {
                "key": "fav-test-1",
                "title": "Senior AI Engineer",
                "company": "VigoTech",
                "location": "Vigo, España",
                "hiring_jurisdiction": "España (Remoto)",
                "remote": True,
                "salary": "55.000 - 70.000 €",
                "portal": "greenhouse",
                "date": "2026-11-25",
                "url": "https://example.com/jobs/fav-test-1",
                "description": "<p>Buscamos <b>Python</b> y LLM locales.</p><ul><li>Teletrabajo 100%</li></ul>",
                "skills": ["Python", "LLMs"],
            }
            with patch.object(server, "ROOT", tmp), \
                 patch.object(server, "read_offers", return_value=[sample_offer]):
                # 1. Initially empty favorites
                with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/favorites", timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    d0 = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(d0.get("favorites"), [])

                # 2. Toggle favorite ON
                req_add = urllib.request.Request(
                    f"http://127.0.0.1:{self.port}/api/favorites/toggle",
                    data=json.dumps({"offer": sample_offer}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req_add, timeout=5) as resp:
                    d1 = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(d1.get("favorited"))
                    self.assertIn("fav-test-1", d1.get("keys", []))

                # 3. Describe returns clean details & is_favorite=True
                with urllib.request.urlopen(
                    f"http://127.0.0.1:{self.port}/api/offers/describe?key=fav-test-1",
                    timeout=5,
                ) as resp:
                    desc = json.loads(resp.read().decode("utf-8"))
                    details = desc.get("details") or {}
                    self.assertTrue(details.get("is_favorite"))
                    self.assertIn("Python", details.get("description_text", ""))
                    self.assertNotIn("<b>", details.get("description_text", ""))
                    self.assertEqual(details.get("salary"), "55.000 - 70.000 €")

                # 4. Toggle favorite OFF
                req_rm = urllib.request.Request(
                    f"http://127.0.0.1:{self.port}/api/favorites/toggle",
                    data=json.dumps({"key": "fav-test-1"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req_rm, timeout=5) as resp:
                    d2 = json.loads(resp.read().decode("utf-8"))
                    self.assertFalse(d2.get("favorited"))
                    self.assertEqual(d2.get("favorites"), [])

    def test_format_salary_handles_dicts_without_object_repr(self):
        intel_dict = {
            "median_eur": 84000,
            "p25_eur": 81000,
            "p75_eur": 100000,
            "total_eur": 101000,
        }
        self.assertEqual(server._format_salary(intel_dict), "81.000 - 100.000 €/año (mediana 84.000 €)")
        self.assertEqual(server._format_salary({"min": 50000, "max": 70000, "currency": "EUR"}), "50.000 - 70.000 €")
        self.assertEqual(server._format_salary("{'raw': 1}"), "")

    def test_spain_and_remote_filters_are_combinable(self):
        from unittest.mock import patch

        sample = [
            {
                "key": "es-rem",
                "title": "AI Engineer",
                "company": "Indra",
                "location": "Madrid, España",
                "remote": True,
            },
            {
                "key": "es-onsite",
                "title": "Embedded C",
                "company": "Navantia",
                "location": "Vigo, España",
                "remote": False,
            },
            {
                "key": "us-rem",
                "title": "Platform Eng",
                "company": "Acme US",
                "location": "Remote (US)",
                "remote": True,
            },
        ]
        with patch.object(server, "read_offers", return_value=sample):
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/offers?spain=1&remote=1", timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                keys = [o["key"] for o in data.get("offers", [])]
                self.assertEqual(keys, ["es-rem"])

            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/offers/map?spain=1&remote=1&compact=1", timeout=5) as resp:
                mdata = json.loads(resp.read().decode("utf-8"))
                mkeys = [o["key"] for o in mdata.get("offers", [])]
                self.assertEqual(mkeys, ["es-rem"])
                self.assertEqual(mdata.get("total_offers"), 1)


if __name__ == "__main__":
    unittest.main()
