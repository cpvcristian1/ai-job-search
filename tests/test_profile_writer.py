"""Tests for the dashboard's profile writer.

The writer edits two files that the framework reads: CLAUDE.md's Candidate
Profile block and the skill's 01-candidate-profile.md. Three things have to
hold, and each of them has broken in a way a test catches:

- A section runs to the next heading *of the same or a higher level*. A
  `###` block that ran to the next `##` swallowed every sibling block, so
  the form read the whole profile as if it were the identity.
- Writing the form's fields must not touch the parts a person wrote by
  hand: the experience, the education, the comments.
- The workflow's gate looks for `[YOUR_...]` placeholders in the identity
  block. A form that filled name and email but left the languages table
  empty has not opened the gate, and must not claim to have.
"""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / ".opencode" / "dashboard"))

import profile_writer as pw

CLAUDE_MD = """# Project

## Candidate Profile

### Identity
- **Name:** [YOUR_NAME]
- **Location:** [YOUR_CITY], [YOUR_COUNTRY] ([YOUR_COMMUTE_CONSTRAINTS])
- **Phone:** [YOUR_PHONE]
- **Email:** [YOUR_EMAIL]
- **Status:** [YOUR_EMPLOYMENT_STATUS]
- **CV language:** [YOUR_CV_LANGUAGE]
- **LinkedIn headline:** "[YOUR_LINKEDIN_HEADLINE]"

**Languages:**

| Language | Level |
|----------|-------|
| [LANGUAGE] | [LEVEL] |

### Education
<!-- List your degrees, most recent first -->
- **[DEGREE_LEVEL] in [FIELD]** ([YEAR_START]-[YEAR_END]) - [INSTITUTION]

### Professional Experience
- **[JOB_TITLE]** ([START_DATE] - [END_DATE]) - **[COMPANY]**
  - [KEY_RESPONSIBILITY_1]

### Technical Skills
- **Primary:** [YOUR_PRIMARY_SKILLS]
- **Secondary:** [YOUR_SECONDARY_SKILLS]
- **Domain:** [YOUR_DOMAIN_EXPERTISE]
- **Software:** [YOUR_TOOLS_AND_SOFTWARE]

### What Excites You
- [PASSION_1]

### Target Sectors
- [SECTOR_1]: [EXAMPLE_COMPANIES]

### Deal-breakers
- [DEALBREAKER_1]

## Repo Structure
- `cv/` - untouched by the form
"""

SKILL_PROFILE = """---
framework_version: 1.1.1
---

# Candidate Profile

## Identity
- **Name:** [YOUR_NAME]
- **Location:** [YOUR_ADDRESS]
- **Email:** [YOUR_EMAIL]

### Languages
| Language | Level | Notes |
|----------|-------|-------|
| [LANGUAGE] | [LEVEL] | [optional] |

## Education

| Degree | Period | Institution |
|--------|--------|-------------|

## Technical Skills
- **[LANGUAGE]** ([PROFICIENCY]): [FRAMEWORKS]

## Independent Projects
- **[PROJECT_NAME]**: [DESCRIPTION]
"""


class SectionCase(unittest.TestCase):
    def test_a_section_stops_at_the_next_heading_of_the_same_level(self):
        text = "### A\nline a\n### B\nline b\n"
        self.assertEqual(pw.section_body(text, "A").strip(), "line a")
        self.assertEqual(pw.section_body(text, "B").strip(), "line b")

    def test_a_section_stops_at_a_higher_level(self):
        text = "### A\nline a\n## B\nline b\n"
        self.assertEqual(pw.section_body(text, "A").strip(), "line a")

    def test_a_section_includes_its_subsections(self):
        text = "## A\nline a\n### Sub\nsub line\n## B\nline b\n"
        self.assertIn("sub line", pw.section_body(text, "A"))
        self.assertNotIn("line b", pw.section_body(text, "A"))

    def test_a_missing_section_is_empty(self):
        self.assertEqual(pw.section_body("## A\nx\n", "Nope"), "")

    def test_replacing_a_section_keeps_the_rest(self):
        text = "### A\nold\n### B\nkeep\n"
        out = pw.replace_section(text, "A", "new")
        self.assertIn("new", out)
        self.assertIn("### B", out)
        self.assertIn("keep", out)
        self.assertNotIn("old", out)


class ReadWriteCase(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.claude = self.tmp / "CLAUDE.md"
        self.skill = self.tmp / "01-candidate-profile.md"
        self.claude.write_text(CLAUDE_MD, encoding="utf-8")
        self.skill.write_text(SKILL_PROFILE, encoding="utf-8")

    def test_reading_does_not_mix_up_the_sections(self):
        profile = pw.read_profile(self.claude, self.skill)
        self.assertEqual(profile["name"], "[YOUR_NAME]")
        self.assertEqual(profile["skills"]["primary"], "[YOUR_PRIMARY_SKILLS]")
        self.assertNotIn("JOB_TITLE", profile["name"])
        self.assertNotIn("DEGREE_LEVEL", profile["name"])

    def test_writing_fills_the_identity_and_the_languages(self):
        data = {
            "name": "Ada Lovelace", "email": "ada@example.com",
            "city": "Vigo", "country": "Spain", "constraints": "remote only",
            "phone": "+34 600 000 000", "linkedin": "https://linkedin.com/in/ada",
            "github": "https://github.com/ada", "status": "employed",
            "cv_language": "English", "linkedin_headline": "Radar software engineer",
            "languages": [{"language": "Spanish", "level": "Native", "notes": ""},
                          {"language": "English", "level": "B2", "notes": "technical"}],
            "skills": {"primary": "C, MATLAB", "secondary": "Python",
                       "domain": "radar", "software": "DOORS"},
            "excites": ["embedded systems"], "sectors": ["defence"],
            "deal_breakers": ["on-site only"],
        }
        result = pw.write_profile(data, self.claude, self.skill)
        self.assertTrue(result["gate"]["ok"], result["gate"])

        profile = pw.read_profile(self.claude, self.skill)
        self.assertEqual(profile["name"], "Ada Lovelace")
        self.assertEqual(profile["email"], "ada@example.com")
        self.assertEqual(profile["skills"]["primary"], "C, MATLAB")
        self.assertEqual([l["language"] for l in profile["languages"]],
                         ["Spanish", "English"])
        self.assertEqual(profile["languages"][1]["level"], "B2")
        self.assertEqual(profile["deal_breakers"], ["on-site only"])

    def test_writing_leaves_the_hand_written_parts_alone(self):
        data = {"name": "Ada", "email": "ada@example.com", "city": "Vigo",
                "country": "Spain", "languages": [{"language": "Spanish", "level": "Native"}]}
        pw.write_profile(data, self.claude, self.skill)
        claude = self.claude.read_text(encoding="utf-8")
        self.assertIn("[DEGREE_LEVEL] in [FIELD]", claude)
        self.assertIn("[KEY_RESPONSIBILITY_1]", claude)
        self.assertIn("## Repo Structure", claude)
        skill = self.skill.read_text(encoding="utf-8")
        self.assertIn("Independent Projects", skill)

    def test_the_gate_is_not_open_while_placeholders_remain(self):
        data = {"name": "Ada", "email": "ada@example.com", "city": "Vigo",
                "country": "Spain", "languages": []}
        result = pw.write_profile(data, self.claude, self.skill)
        self.assertFalse(result["gate"]["ok"])
        self.assertTrue(result["gate"]["missing"])

    def test_the_gate_needs_a_name_an_email_and_a_language(self):
        gate = pw.gate_status({"name": "", "email": "", "languages": []})
        self.assertFalse(gate["ok"])
        self.assertIn("[YOUR_NAME]", gate["missing"])
        self.assertIn("[YOUR_EMAIL]", gate["missing"])
        self.assertIn("Languages table", gate["missing"])
