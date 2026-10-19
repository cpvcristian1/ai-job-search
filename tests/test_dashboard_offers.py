"""Tests for .opencode/dashboard/profile_skills.py - matched/missing chips (Fase 2).

freehire-search already returns structured `skills[]` per offer; the
dashboard diffs them against the profile so the Offers tab can show
green matched / red missing chips. LinkedIn offers carry no skills and
show no chips; an empty profile (no /setup yet) shows a hint instead.
"""
import json
import os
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

    def test_offers_expose_location_and_remote(self):
        """The offer list is the product: without the place, "remote jobs
        worldwide" is a claim the UI cannot show or filter on."""
        import server
        path = self.tmp / "seen_jobs.json"
        path.write_text(json.dumps({"seen": {
            "acme-1": {"title": "AI Engineer", "company": "Acme",
                       "location": "Remote - Worldwide", "remote": True},
            "acme-2": {"title": "Data Scientist", "company": "Acme",
                       "location": "Berlin, Germany", "remote": False},
        }}), encoding="utf-8")
        offers = server.read_offers(str(path))
        by_title = {o["title"]: o for o in offers}
        self.assertEqual(by_title["AI Engineer"]["location"], "Remote - Worldwide")
        self.assertTrue(by_title["AI Engineer"]["remote"])
        self.assertEqual(by_title["Data Scientist"]["location"], "Berlin, Germany")
        self.assertFalse(by_title["Data Scientist"]["remote"])

    def test_a_missing_remote_flag_is_not_remote(self):
        import server
        path = self.tmp / "seen_jobs.json"
        path.write_text(json.dumps({"seen": {
            "acme-1": {"title": "AI Engineer", "company": "Acme"},
        }}), encoding="utf-8")
        offers = server.read_offers(str(path))
        self.assertFalse(offers[0]["remote"])
        self.assertIsNone(offers[0]["location"])


class SeenJobsPathCase(unittest.TestCase):
    """The Offers tab is empty unless the dashboard reads the file the
    scraper actually writes.

    The job-scraper skill resolves `job_scraper/` relative to its own
    directory, so the live state file is under
    `.claude/skills/job-scraper/job_scraper/`. A dashboard that looks in the
    repository root finds nothing, and the tab shows "no offers" after a
    successful scrape.
    """

    def setUp(self):
        import server
        self.server = server

    def test_the_skill_directory_comes_first(self):
        first = self.server.SEEN_JOBS_CANDIDATES[0]
        self.assertIn(
            os.path.join(".claude", "skills", "job-scraper", "job_scraper"),
            first,
            "the scraper writes its state next to the skill, not at the repo root",
        )

    def test_the_first_existing_candidate_wins(self):
        with TemporaryDirectory() as tmp:
            a = os.path.join(tmp, "a.json")
            b = os.path.join(tmp, "b.json")
            open(b, "w").close()
            self.assertEqual(
                self.server.seen_jobs_path([a, b]), b,
                "a candidate that does not exist must be skipped",
            )

    def test_none_when_no_candidate_exists(self):
        with TemporaryDirectory() as tmp:
            missing = os.path.join(tmp, "nope.json")
            self.assertIsNone(self.server.seen_jobs_path([missing]))


class ResolveDocumentCase(unittest.TestCase):
    """The app serves the CV and cover letter the tracker points at.

    The path comes from a CSV the agent wrote, so it is still untrusted
    input: it must stay inside the document roots and cannot traverse out.
    """

    def setUp(self):
        import server
        self.server = server

    def test_accepts_a_document_inside_the_roots(self):
        target = REPO / "cv" / "_document_test.pdf"
        target.write_bytes(b"%PDF-1.4 test")
        self.addCleanup(target.unlink, missing_ok=True)
        path = self.server.resolve_document("cv/_document_test.pdf")
        self.assertTrue(path.endswith("_document_test.pdf"))

    def test_refuses_traversal(self):
        for bad in ("../secrets.txt", "cv/../../etc/passwd", "cv/..\\..\\secrets"):
            with self.subTest(path=bad):
                with self.assertRaises(ValueError):
                    self.server.resolve_document(bad)

    def test_refuses_a_path_outside_the_roots(self):
        for bad in ("job_search_tracker.csv", "tools/verify_pdf.py", ".env"):
            with self.subTest(path=bad):
                with self.assertRaises(ValueError):
                    self.server.resolve_document(bad)

    def test_refuses_an_absolute_path(self):
        with self.assertRaises(ValueError):
            self.server.resolve_document("C:/Windows/win.ini")

    def test_a_missing_file_is_not_found(self):
        with self.assertRaises(FileNotFoundError):
            self.server.resolve_document("cv/does_not_exist.pdf")


if __name__ == "__main__":
    unittest.main()
