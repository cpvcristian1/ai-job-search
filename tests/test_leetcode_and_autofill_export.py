#!/usr/bin/env python3
"""Tests for LeetCode company KB sync/query, job-autofill exporter, and ES/EN autofill guards."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import autofill_profile_exporter as ape
import leetcode_kb
import playwright_autofill as pa
import sync_leetcode_kb as slk


class TestLeetCodeAndAutofill(unittest.TestCase):
    def test_sync_and_query_leetcode_company_kb(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            adobe_dir = root / "Adobe"
            adobe_dir.mkdir()
            (adobe_dir / "1. Thirty Days.csv").write_text(
                "Difficulty,Title,Frequency,Acceptance Rate,Link,Topics\n"
                "MEDIUM,Find Peak Element,100.0,0.47,https://leetcode.com/problems/find-peak-element,\"Array, Binary Search\"\n"
                "HARD,Bad URL Problem,99.0,0.2,https://evil.example.com/phish,\"Graph\"\n"
                "EASY,Two Sum,80.0,0.52,https://leetcode.com/problems/two-sum,\"Array, Hash Table\"\n",
                encoding="utf-8",
            )
            payload = slk.sync_from_local_dir(root, max_per_company=5)
            kb_path = root / "leetcode-company-kb.json"
            kb_path.write_text(json.dumps(payload), encoding="utf-8")

            res = leetcode_kb.query_company_coding(company="Adobe Inc.", kb_path=kb_path)
            self.assertTrue(res["ok"])
            self.assertTrue(res["available"])
            self.assertEqual(res["matched_company"], "Adobe")
            self.assertEqual(res["window"], "30d")
            self.assertEqual(res["count"], 2)  # evil.example.com rejected
            self.assertEqual(res["problems"][0]["title"], "Find Peak Element")

            missing = leetcode_kb.query_company_coding(company="Adobe", kb_path=root / "missing.json")
            self.assertTrue(missing["ok"])
            self.assertFalse(missing["available"])
            self.assertEqual(missing["problems"], [])

    def test_spanish_name_and_autofill_profile_export(self) -> None:
        self.assertEqual(ape.split_spanish_name("Ana García López"), ("Ana", "García", "López"))
        self.assertEqual(ape.split_spanish_name("Juan de la Cruz Martín"), ("Juan", "de la Cruz", "Martín"))
        self.assertEqual(ape.split_spanish_name("María López"), ("María", "López", ""))

        exported = ape.export_job_autofill_profile(
            profile={
                "name": "Carlos Ruiz Fernández",
                "email": "carlos@example.com",
                "phone": "+34 612 345 678",
                "city": "Madrid",
                "country": "Spain",
                "linkedin": "carlos-ruiz",
                "github": "cruiz",
                "languages": [{"language": "English", "level": "C1"}],
            },
            master_resume={"work": [{"company": "Acme", "position": "Senior AI Engineer"}]},
            dealbreakers={"min_salary_eur": 65000, "no_onsite": True},
        )
        self.assertEqual(exported["schema"], "jobAutofillProfileV1")
        self.assertEqual(exported["personal"]["firstName"], "Carlos")
        self.assertEqual(exported["personal"]["firstSurname"], "Ruiz")
        self.assertEqual(exported["personal"]["secondSurname"], "Fernández")
        self.assertEqual(exported["personal"]["phoneCountryCode"], "+34")
        self.assertEqual(exported["personal"]["phoneNumber"], "612345678")
        self.assertEqual(exported["location"]["countryIso"], "ES")
        self.assertEqual(exported["location"]["autonomousCommunity"], "Comunidad de Madrid")
        self.assertEqual(exported["screening"]["workMode"], "remote")
        self.assertEqual(exported["screening"]["salaryExpectation"], "65000 EUR")
        self.assertTrue(len(exported["customRules"]) >= 2)

    def test_playwright_autofill_es_surnames_and_sensitive_guards(self) -> None:
        fields = [
            {"selector": "#fn", "type": "input[text]", "name": "first_name", "placeholder": ""},
            {"selector": "#s1", "type": "input[text]", "name": "primer apellido", "placeholder": ""},
            {"selector": "#s2", "type": "input[text]", "name": "segundo apellido", "placeholder": ""},
            {"selector": "#pw", "type": "input[password]", "name": "password", "placeholder": ""},
            {"selector": "#cap", "type": "input[text]", "name": "recaptcha_token", "placeholder": ""},
            {"selector": "#nl", "type": "input[text]", "name": "newsletter_subscribe", "placeholder": ""},
        ]
        res = pa._generate_responses(fields, context={"name": "Lucía Gómez Navarro"})
        self.assertEqual(res["#fn"], "Lucía")
        self.assertEqual(res["#s1"], "Gómez")
        self.assertEqual(res["#s2"], "Navarro")
        self.assertEqual(res["#pw"], "")
        self.assertEqual(res["#cap"], "")
        self.assertEqual(res["#nl"], "")


if __name__ == "__main__":
    unittest.main()
