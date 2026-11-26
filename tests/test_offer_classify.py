#!/usr/bin/env python3
"""Offline unit tests for tools/offer_classify.py."""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import offer_classify as oc


class TestOfferClassify(unittest.TestCase):
    def test_normalize_words_preserves_cpp_csharp_and_spanish_gender(self):
        norm = oc.normalize_words("Ingeniero/a C++ y Desarrollador(a) C# Senior!")
        self.assertEqual(norm, "ingeniero c++ y desarrollador c# senior")

    def test_extract_regions_spain(self):
        self.assertEqual(oc.extract_regions("Vigo, Galicia"), ["GA"])
        self.assertEqual(oc.extract_regions("Madrid / Barcelona"), ["CT", "MD"])

    def test_extract_workplace_seniority_years(self):
        self.assertEqual(oc.extract_workplace("Backend Engineer (Remote)", "Spain"), "remote")
        self.assertEqual(oc.extract_workplace("Frontend Engineer", "Madrid (Hybrid)"), "hybrid")
        self.assertEqual(oc.extract_seniority("Senior AI Engineer"), "senior")
        self.assertEqual(oc.extract_seniority("Tech Lead C++"), "lead")
        self.assertEqual(oc.extract_years("At least 4-6 years of experience in Python"), {"min": 4, "max": 6})
        self.assertEqual(oc.extract_years("Mínimo 3 años en sistemas embebidos"), {"min": 3, "max": None})

    def test_extract_pay_eur_with_context_guard(self):
        desc_ok = "We offer a base salary of 55.000 - 70.000 EUR gross per year plus bonus."
        pay = oc.extract_pay_eur(desc_ok)
        self.assertEqual(pay, {"min": 55000, "max": 70000, "currency": "EUR", "period": "year"})

        desc_perk = "Annual learning budget of 2.000 EUR and equipment budget of 1.500 EUR."
        self.assertIsNone(oc.extract_pay_eur(desc_perk))

    def test_extract_conditions_marks_untrusted(self):
        desc = "Must have EU work authorization and overlap CET timezone. Base salary is 65k-80k EUR."
        cond = oc.extract_conditions(desc)
        self.assertTrue(cond["untrusted"])
        self.assertEqual(len(cond["pay"]), 1)
        self.assertEqual(len(cond["location"]), 1)


if __name__ == "__main__":
    unittest.main()
