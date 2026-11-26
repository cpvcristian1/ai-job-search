#!/usr/bin/env python3
"""Offline unit tests for tools/linkedin_intake.py."""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import linkedin_intake as li

SAMPLE_HTML = """
<html>
  <body>
    <h2 class="top-card-layout__title">Senior Python Engineer</h2>
    <a class="topcard__org-name-link">Acme Remote</a>
    <span class="topcard__flavor topcard__flavor--bullet">Worldwide (Remote)</span>
    <div class="show-more-less-html__markup">
      <p>We are looking for a Senior Python Engineer with Typst and Linux experience.</p>
      <ul><li>Build local-first AI tools</li><li>Write clean tests</li></ul>
    </div>
  </body>
</html>
"""

CLOSED_HTML = SAMPLE_HTML + "<figcaption>No longer accepting applications</figcaption>"


class TestLinkedInIntake(unittest.TestCase):
    def test_extracts_id_from_mobile_share_text(self):
        shared = "Mira este empleo en Acme Remote: https://www.linkedin.com/jobs/view/senior-python-engineer-4012345678/?trackingId=xyz&trk=public"
        self.assertEqual(li.extract_linkedin_job_id(shared), "4012345678")

    def test_extracts_id_from_urn_and_query_param(self):
        self.assertEqual(li.extract_linkedin_job_id("urn:li:jobPosting:9876543210"), "9876543210")
        self.assertEqual(
            li.extract_linkedin_job_id("https://www.linkedin.com/jobs/collections/recommended/?currentJobId=1234567890"),
            "1234567890",
        )

    def test_rejects_lookalike_and_userinfo_urls(self):
        self.assertIsNone(li.extract_linkedin_job_id("https://linkedin.com.evil.io/jobs/view/1234567890"))
        self.assertIsNone(li.extract_linkedin_job_id("https://linkedin.com@evil.io/jobs/view/1234567890"))

    def test_fetch_linkedin_job_offline_fixture(self):
        job = li.fetch_linkedin_job(
            "https://www.linkedin.com/jobs/view/4012345678",
            opener=lambda _url: SAMPLE_HTML,
        )
        self.assertEqual(job["id"], "4012345678")
        self.assertEqual(job["title"], "Senior Python Engineer")
        self.assertEqual(job["company"], "Acme Remote")
        self.assertEqual(job["location"], "Worldwide (Remote)")
        self.assertTrue(job["isActive"])
        self.assertIn("Build local-first AI tools", job["description"])

    def test_detects_closed_posting(self):
        job = li.fetch_linkedin_job(
            "4012345678",
            opener=lambda _url: CLOSED_HTML,
        )
        self.assertFalse(job["isActive"])


if __name__ == "__main__":
    unittest.main()
