#!/usr/bin/env python3
"""Offline security & extraction tests for `tools/contact_verifier.py`."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import contact_verifier as cv


class TestContactVerifier(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_ssrf_blocks_localhost_private_and_link_local(self):
        bad_targets = [
            "http://127.0.0.1:8931/admin",
            "http://localhost/secret",
            "http://169.254.169.254/latest/meta-data/",
            "http://192.168.1.137:8931/",
            "http://10.0.0.5/",
            "ftp://example.com/file",
            "https://internal.local/jobs",
        ]
        for target in bad_targets:
            with self.subTest(target=target):
                with self.assertRaises(ValueError):
                    cv.validate_public_url(target, resolve_dns=False)

    def test_inbox_filtering_ats_detection_x_and_mx(self):
        pages = {
            "https://acme-ai.com/": b"""
                <html>
                  <head><meta name="twitter:site" content="@AcmeAI" /></head>
                  <body>
                    <a href="/careers">Careers</a>
                    <a href="mailto:privacy@acme-ai.com">Privacy</a>
                    <a href="mailto:noreply@acme-ai.com">NoReply</a>
                    <a href="mailto:john.dev@gmail.com">Random Gmail</a>
                    <a href="mailto:hello@acme-ai.com">General</a>
                  </body>
                </html>
            """,
            "https://acme-ai.com/careers": b"""
                <html><body>
                  <p>Apply directly via <a href="https://jobs.ashbyhq.com/acme-ai">Ashby Board</a>
                     or write to <a href="mailto:careers@acme-ai.com">careers@acme-ai.com</a>
                     or founders at founders@acme-ai.com.</p>
                </body></html>
            """,
        }

        def fake_html(url: str) -> bytes:
            return pages.get(url, b"")

        def fake_doh(url: str) -> bytes:
            return json.dumps({
                "Status": 0,
                "Answer": [{"name": "acme-ai.com", "type": 15, "data": "10 mx1.improvmx.com."}],
            }).encode("utf-8")

        res = cv.discover_company_contacts(
            "https://acme-ai.com",
            company="AcmeAI",
            root=self.tmp,
            html_opener=fake_html,
            doh_opener=fake_doh,
            robots_opener=lambda _u: b"User-agent: *\nAllow: /\n",
            resolve_dns=False,
        )
        self.assertTrue(res["ok"])
        self.assertTrue(res["mx_verified"])
        self.assertEqual(res["mx_hosts"], ["mx1.improvmx.com"])
        self.assertEqual(res["ats_provider"], "ashby")
        self.assertEqual(res["ats_token"], "acme-ai")
        self.assertEqual(res["x_handle"], "@AcmeAI")
        self.assertEqual(res["freshness"], "fresh")

        addrs = [e["address"] for e in res["emails"]]
        # Careers prioritized first, then founder, then general; privacy/noreply/gmail excluded
        self.assertEqual(addrs, ["careers@acme-ai.com", "founders@acme-ai.com", "hello@acme-ai.com"])
        self.assertEqual(res["primary_email"], "careers@acme-ai.com")

    def test_robots_disallow_prevents_page_fetch(self):
        fetched = []

        def fake_html(url: str) -> bytes:
            fetched.append(url)
            return b'<a href="mailto:careers@blocked.com">careers@blocked.com</a>'

        res = cv.discover_company_contacts(
            "https://blocked.com",
            company="BlockedCo",
            root=self.tmp,
            html_opener=fake_html,
            doh_opener=lambda _u: json.dumps({"Status": 0, "Answer": []}).encode("utf-8"),
            robots_opener=lambda _u: b"User-agent: *\nDisallow: /\n",
            resolve_dns=False,
        )
        self.assertEqual(fetched, [])
        self.assertEqual(res["emails"], [])
        self.assertFalse(res["mx_verified"])


if __name__ == "__main__":
    unittest.main()
