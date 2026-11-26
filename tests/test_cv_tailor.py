#!/usr/bin/env python3
"""Offline unit tests for tools/cv_tailor.py."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import cv_tailor as ct


SAMPLE_TYP = """#set page(paper: "a4")
#let section(title) = [#title]
#let entry(date, role, org, place) = [#date #role #org #place]

#section("Profile")
Original generic profile summary.

#section("Experience")
#entry("2022-2026", "Backend Engineer", "Acme Corp", "Remote")
- Built REST APIs in Python.
- Maintained PostgreSQL databases.

#section("Education")
#entry("2018-2022", "BSc Computer Science", "State University", "Madrid")
"""


class TestCVTailor(unittest.TestCase):
    def test_escape_typst_special_chars(self):
        raw = "C# & $100 *bold* _sub_ @ref arr[0] 2020--2024"
        escaped = ct.escape_typst(raw)
        self.assertIn(r"\#", escaped)
        self.assertIn(r"\$", escaped)
        self.assertIn(r"\*", escaped)
        self.assertIn(r"\_", escaped)
        self.assertIn(r"\@", escaped)
        self.assertIn(r"\[0\]", escaped)
        self.assertNotIn("--", escaped)

    def test_gbnf_grammar_exists(self):
        gbnf = ct.load_gbnf_grammar()
        self.assertIn("profile_summary", gbnf)
        self.assertIn("experience_bullets", gbnf)

    def test_profile_gate_blocks_placeholders(self):
        with self.assertRaises(ct.CVTailorError):
            ct.check_profile_ready("# Profile for [YOUR_NAME]\nEmail: [YOUR_EMAIL]")

    def test_apply_tailored_slots_preserves_dates_and_companies(self):
        tailored = {
            "profile_summary": "Python engineer focused on local AI & C# systems [v2].",
            "highlighted_skills": ["Python", "llama.cpp", "Typst"],
            "experience_bullets": [
                {
                    "role_index": 0,
                    "bullets": [
                        "Designed local-first APIs in Python with 99.9% uptime.",
                        "Migrated pipelines to Typst & SQLite.",
                    ],
                }
            ],
        }
        result = ct.apply_tailored_slots(SAMPLE_TYP, tailored)
        self.assertIn(r"local AI & C\# systems \[v2\]", result)
        self.assertIn('#entry("2022-2026", "Backend Engineer", "Acme Corp", "Remote")', result)
        self.assertIn('#entry("2018-2022", "BSc Computer Science", "State University", "Madrid")', result)
        self.assertIn("Designed local-first APIs in Python", result)

    def test_tailor_cv_end_to_end_with_mock_gateway(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prof = root / ".claude" / "skills" / "job-application-assistant" / "01-candidate-profile.md"
            prof.parent.mkdir(parents=True)
            prof.write_text("# Profile for Ana\nEmail: ana@example.com\nPython, Typst", encoding="utf-8")

            base_cv = root / "cv" / "main_example.typ"
            base_cv.parent.mkdir(parents=True)
            base_cv.write_text(SAMPLE_TYP, encoding="utf-8")

            mock_gw = MagicMock()
            mock_gw.generate.return_value = json.dumps({
                "profile_summary": "Tailored summary for Python role.",
                "highlighted_skills": ["Python", "Typst"],
                "experience_bullets": [{"role_index": 0, "bullets": ["Built local Python services."]}],
            })

            res = ct.tailor_cv(
                {"title": "Python Engineer", "company": "Beta Labs", "description": "Need Python."},
                root=root,
                gateway=mock_gw,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["typ_relpath"], "cv/main_beta_labs_python_engineer.typ")
            self.assertTrue((root / res["typ_relpath"]).is_file())
            # Verify grammar was passed to local gateway
            self.assertTrue(mock_gw.generate.call_args.kwargs.get("grammar"))
            self.assertFalse(res.get("fallback_used"))

    def test_extract_json_handles_think_tags_and_quoted_schema(self):
        raw = (
            '<think>First I will inspect {"profile_summary": str} and format carefully.\n'
            'Looks good.</think>\n```json\n'
            '{"profile_summary": "Backend engineer in Madrid.", '
            '"highlighted_skills": ["Python", "SQL",], '
            '"experience_bullets": [{"role_index": 0, "bullets": ["Built APIs."]}]}\n```'
        )
        parsed = ct._extract_json_object(raw)
        self.assertEqual(parsed["profile_summary"], "Backend engineer in Madrid.")
        self.assertEqual(parsed["highlighted_skills"], ["Python", "SQL"])

        with self.assertRaises(ct.CVTailorError):
            ct._extract_json_object("No JSON object anywhere in this text.")

    def test_tailor_cv_falls_back_cleanly_when_gateway_returns_invalid_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prof = root / ".claude" / "skills" / "job-application-assistant" / "01-candidate-profile.md"
            prof.parent.mkdir(parents=True)
            prof.write_text("# Profile for Ana\nEmail: ana@example.com\nPython, Typst", encoding="utf-8")

            base_cv = root / "cv" / "main_example.typ"
            base_cv.parent.mkdir(parents=True)
            base_cv.write_text(SAMPLE_TYP, encoding="utf-8")

            mock_gw = MagicMock()
            mock_gw.generate.return_value = "Lo siento, aquí tienes texto plano sin JSON."

            res = ct.tailor_cv(
                {"title": "Python Engineer", "company": "Beta Labs", "description": "Need Python."},
                root=root,
                gateway=mock_gw,
                confirmed_skills=["FastAPI", "Docker"],
                forbidden_skills=["Docker"],
            )
            self.assertTrue(res["ok"])
            self.assertTrue(res["fallback_used"])
            self.assertIn("FastAPI", res["tailored"]["highlighted_skills"])
            self.assertNotIn("Docker", res["tailored"]["highlighted_skills"])
            self.assertEqual(mock_gw.generate.call_count, 2)


if __name__ == "__main__":
    unittest.main()
