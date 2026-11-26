#!/usr/bin/env python3
"""Unit tests for tools/keyword_scanner.py."""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import keyword_scanner as ks  # noqa: E402


class TestKeywordScanner(unittest.TestCase):
    def test_extracts_two_tiers_and_cleans_explicit_tokens(self):
        jd = (
            "Requirements:\n"
            "Strong experience with Python, C++, Docker, FastAPI, FastAPI.\n"
            "Nice to have:\n"
            "Kubernetes or Terraform experience is a bonus.\n"
        )
        out = ks.extract_job_keywords(
            job_title="Senior AI Engineer (Remote)",
            job_description=jd,
            explicit_skills=["como Valgrind", "SonarQube u otras similares"],
        )
        self.assertEqual(out["exact_title"], "Senior AI Engineer")
        for req_kw in ("AI Engineering", "Python", "C++", "Docker", "FastAPI", "Valgrind", "SonarQube"):
            self.assertIn(req_kw, out["high_priority"])
        self.assertIn("Kubernetes", out["remaining"])
        self.assertIn("Terraform", out["remaining"])

    def test_boundary_accuracy_prevents_c_and_go_false_positives(self):
        resume = "Backend engineer working with Python, Docker, Company tools. Used to go to meetings."
        scan = ks.scan_resume_against_job(
            resume,
            job_title="Backend Systems Engineer",
            job_description="Requirements: Python, Go, C, C++, C#, .NET, CI/CD.",
        )
        self.assertIn("Python", scan["matched_skills"])
        self.assertIn("Go", scan["gap_skills"])
        self.assertIn("C", scan["gap_skills"])
        self.assertIn("C++", scan["gap_skills"])
        self.assertIn("C#", scan["gap_skills"])
        self.assertIn(".NET", scan["gap_skills"])
        self.assertIn("CI/CD", scan["gap_skills"])

    def test_matches_special_tokens_c_cpp_csharp_dotnet(self):
        resume = "AI Engineer experienced in C/C++, C#, .NET Core, CI/CD, and PyTorch."
        scan = ks.scan_resume_against_job(
            resume,
            job_title="AI Engineer",
            job_description="Requirements: C, C++, C#, .NET, CI/CD, PyTorch.",
        )
        self.assertTrue(scan["exact_title_present"])
        self.assertEqual(scan["coverage_pct"], 100.0)
        self.assertEqual(scan["match_tier"], "strong")
        self.assertEqual(scan["gap_skills"], [])


if __name__ == "__main__":
    unittest.main()
