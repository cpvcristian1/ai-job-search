#!/usr/bin/env python3
"""Offline unit tests for tools/form_inspector.py."""

import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import form_inspector as fi

GREENHOUSE_FORM = {
    "content": "<p>Salary is 60,000 - 75,000 EUR per year. Must be authorized to work in Spain.</p>",
    "questions": [
        {"label": "First Name", "required": True, "fields": [{"name": "first_name", "type": "input_text"}]},
        {"label": "Email", "required": True, "fields": [{"name": "email", "type": "input_text"}]},
        {"label": "Do you require visa sponsorship?", "required": True, "fields": [{"name": "visa", "type": "multi_value_single_select", "values": [{"label": "Yes"}, {"label": "No"}]}]},
        {"label": "Desired salary in EUR", "required": False, "fields": [{"name": "sal", "type": "input_text"}]},
    ],
    "compliance": [
        {"label": "GDPR Privacy Consent", "required": True, "fields": [{"name": "gdpr", "type": "multi_value_single_select", "values": [{"label": "Yes"}]}]}
    ],
}


class TestFormInspector(unittest.TestCase):
    def test_classify_question_auto_vs_person(self):
        self.assertEqual(fi.classify_question("LinkedIn Profile (e.g. GitHub URL)")["owner"], "auto")
        self.assertEqual(fi.classify_question("I agree to the GDPR privacy policy")["category"], "consent")
        self.assertEqual(fi.classify_question("Do you have right to work in Spain?")["category"], "work_auth")
        self.assertEqual(fi.classify_question("Pretensiones salariales brutas")["category"], "salary_expectation")
        self.assertEqual(fi.classify_question("Why do you want to join Acme?")["category"], "open_opinion")

    def test_inspect_greenhouse_form_fixture(self):
        raw = json.dumps(GREENHOUSE_FORM).encode("utf-8")
        res = fi.inspect_ats_form(
            "https://boards.greenhouse.io/acme/jobs/123456",
            opener=lambda _u: raw,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["provider"], "greenhouse")
        self.assertEqual(res["auto_count"], 2)
        self.assertEqual(res["human_required_count"], 3)
        self.assertIsNotNone(res["conditions"])
        self.assertTrue(res["conditions"]["untrusted"])


if __name__ == "__main__":
    unittest.main()
