"""Guidance tests for the Rezi-inspired Fase 2 rules.

Item 2: every experience bullet carries a real metric (action verb + what
+ stack + number). Item 3: condensed ATS checklist in /apply's
verification (single column, no tables, standard fonts, short bullets).
"""
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CV_TEMPLATES = (REPO / ".claude" / "skills" / "job-application-assistant" /
                "05-cv-templates.md")
CLAUDE_MD = REPO / "CLAUDE.md"


class ReziGuidanceCase(unittest.TestCase):
    def test_cv_templates_require_metric_per_bullet(self):
        text = CV_TEMPLATES.read_text(encoding="utf-8")
        self.assertIn("métrica", text)
        self.assertIn("verbo", text)

    def test_cv_templates_forbid_invented_metrics(self):
        text = CV_TEMPLATES.read_text(encoding="utf-8")
        self.assertRegex(text, r"(?i)prohibido inventar|never invent|no invent")

    def test_apply_checklist_has_condensed_ats_rules(self):
        text = CLAUDE_MD.read_text(encoding="utf-8")
        self.assertIn("1 columna", text)
        self.assertIn("sin tablas", text)


if __name__ == "__main__":
    unittest.main()
