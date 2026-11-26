#!/usr/bin/env python3
"""Offline unit tests for tools/spain_salary_sync.py."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import spain_salary_sync as sss

SAMPLE_DATA = {
    "companies": [
        {
            "name": "Abacum",
            "web": "https://abacum.ai",
            "linkedin": "https://linkedin.com/company/abacum",
            "cities": ["Barcelona"],
            "size": "51-200",
            "employees": 110,
            "n": 8,
            "about": {"es": "Planificación financiera.", "en": "FP&A software."},
            "latest": {"es": "Abacum lanzó Abra.", "date": "2026-11-02", "source": "Test", "url": "https://example.com"},
        }
    ],
    "cells": {
        "software-engineer||": {"n": 4967, "median": 55000, "p25": 42000, "p75": 72000, "total": 60000}
    },
    "company_cells": {
        "software-engineer||": [
            {"c": 0, "n": 8, "median": 75000, "p25": 65000, "p75": 90000, "total": 78000}
        ]
    },
}


class TestSpainSalarySync(unittest.TestCase):
    def test_normalize_company_name_strips_spanish_suffixes(self):
        self.assertEqual(sss.normalize_company_name("Abacum Technologies S.L.U."), "abacum")
        self.assertEqual(sss.normalize_company_name("Indra Sistemas S.A."), "indrasistemas")

    def test_lookup_company_intel_from_fixture_and_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "spain_salaries_cache.json"
            raw = json.dumps(SAMPLE_DATA).encode("utf-8")
            res = sss.lookup_company_intel(
                "Abacum S.L.",
                role="software-engineer",
                cache_path=cache,
                opener=lambda _u: raw,
            )
            self.assertTrue(res["found"])
            self.assertEqual(res["company"], "Abacum")
            self.assertEqual(res["salary"]["median_eur"], 75000)
            self.assertEqual(res["market_benchmark"]["median_eur"], 55000)
            self.assertIn("CC BY-SA 4.0", res["attribution"])
            self.assertTrue(cache.is_file())


if __name__ == "__main__":
    unittest.main()
