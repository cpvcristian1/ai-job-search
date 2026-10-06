"""Tests for .opencode/dashboard/profile_skills.py - matched/missing chips (Fase 2).

freehire-search already returns structured `skills[]` per offer; the
dashboard diffs them against the profile so the Offers tab can show
green matched / red missing chips. LinkedIn offers carry no skills and
show no chips; an empty profile (no /setup yet) shows a hint instead.
"""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / ".opencode" / "dashboard"))

from profile_skills import load_profile_skills, match_offer_skills


class MatchCase(unittest.TestCase):
    def test_match_offer_skills_splits_matched_missing(self):
        res = match_offer_skills(["Python", "Go", "Rust"], ["python", "rust"])
        self.assertEqual(res, {"matched": ["Python", "Rust"],
                               "missing": ["Go"]})

    def test_match_is_case_insensitive(self):
        res = match_offer_skills(["TypeScript"], ["typescript"])
        self.assertEqual(res["matched"], ["TypeScript"])
        self.assertEqual(res["missing"], [])

    def test_empty_offer_skills(self):
        res = match_offer_skills([], ["python"])
        self.assertEqual(res, {"matched": [], "missing": []})


class LoadCase(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def _profile(self, body):
        prof = (self.tmp / ".claude" / "skills" / "job-application-assistant")
        prof.mkdir(parents=True)
        (prof / "01-candidate-profile.md").write_text(body, encoding="utf-8")

    def test_load_profile_skills_empty_without_setup(self):
        self.assertEqual(load_profile_skills(str(self.tmp)), [])

    def test_loads_technical_skills(self):
        self._profile("### Technical Skills\n- **Primary:** Python, Go\n"
                      "- **Software:** Docker, Postgres\n")
        skills = load_profile_skills(str(self.tmp))
        for want in ("Python", "Go", "Docker", "Postgres"):
            self.assertIn(want, skills)

    def test_ignores_placeholder_tokens(self):
        self._profile("### Technical Skills\n"
                      "- **Primary:** [YOUR_PRIMARY_SKILLS]\n"
                      "- **Software:** Docker, [YOUR_TOOLS]\n")
        skills = load_profile_skills(str(self.tmp))
        self.assertEqual(skills, ["Docker"])


class ReadOffersCase(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_corrupt_seen_jobs_returns_empty(self):
        import server
        bad = self.tmp / "seen_jobs.json"
        bad.write_text("{no es json", encoding="utf-8")
        self.assertEqual(server.read_offers(str(bad)), [])


if __name__ == "__main__":
    unittest.main()
