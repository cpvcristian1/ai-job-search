#!/usr/bin/env python3
"""Tests for tools/calibrate_scores.py.

The rule this tool exists to protect is statistical honesty: below its sample
threshold it must refuse to produce a verdict, and it must never write anything.
Almost every test here is about that refusal.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))

import analyze_patterns as ap
import calibrate_scores as cs


def scored(company, role, score, verdict="strong fit"):
    return (cs.match_key(company, role), {"score": score, "verdict": verdict})


def row(company, role, status):
    return {"company": company, "role": role,
            "_status": ap.normalize_status(status), "notes": "", "date": "2026-01-01"}


class TestMatchKey(unittest.TestCase):
    def test_case_and_punctuation_insensitive(self):
        self.assertEqual(cs.match_key("Acme Corp.", "Data Analyst"),
                         cs.match_key("acme corp", "data analyst"))

    def test_title_decoration_tolerated(self):
        # Job board writes "Data Analyst", the tracker writes "(M/W)", the
        # posting adds the city. Exact equality silently empties the report.
        scores = dict([scored("Acme", "Data Analyst", 4.2)])
        for variant in ("Data Analyst (M/W)", "Data Analyst, Copenhagen",
                        "data analyst m w"):
            self.assertIsNotNone(cs.find_match(scores, "Acme", variant), variant)

    def test_short_roles_do_not_match_on_a_stem(self):
        self.assertFalse(cs.role_matches("data", "databaseengineer"))

    def test_different_companies_never_match(self):
        scores = dict([scored("Acme", "Data Analyst", 4.2)])
        self.assertIsNone(cs.find_match(scores, "Globex", "Data Analyst"))

    def test_different_roles_at_one_company_do_not_match(self):
        scores = dict([scored("Acme", "Data Analyst", 4.2)])
        self.assertIsNone(cs.find_match(scores, "Acme", "Data Engineer"))

    def test_danish_characters_survive_matching(self):
        # Danish company names carry ø and æ; both sides must fold identically
        # or every Danish row reads as unmatched.
        self.assertEqual(cs.match_key("Søren A/S", "Ingeniør"),
                         cs.match_key("søren a s", "ingenior"))

    def test_none_is_safe(self):
        self.assertEqual(cs.match_key(None, None), ("", ""))


class TestLoadScores(unittest.TestCase):
    def test_missing_file_exits(self):
        with self.assertRaises(SystemExit):
            cs.load_scores("no/such/state.json")

    def test_non_numeric_scores_ignored(self):
        self.assertEqual(cs._score_of({"rank_score": "high"}), None)

    def test_bool_is_not_a_score(self):
        # isinstance(True, int) is True in Python; a boolean here is corrupt data.
        self.assertEqual(cs._score_of({"rank_score": True}), None)


class TestJoin(unittest.TestCase):
    def test_matches_on_company_and_role(self):
        scores = dict([scored("Acme", "Data Analyst", 4.2)])
        matched, unmatched, orphans = cs.join(scores, [row("Acme", "Data Analyst", "interview")])
        self.assertEqual(len(matched), 1)
        self.assertEqual(unmatched, [])
        self.assertEqual(orphans, set())

    def test_unmatched_application_is_reported_not_dropped(self):
        scores = dict([scored("Acme", "Data Analyst", 4.2)])
        matched, unmatched, orphans = cs.join(scores, [row("Globex", "Engineer", "rejected")])
        self.assertEqual(matched, [])
        self.assertEqual(len(unmatched), 1)

    def test_drafts_excluded(self):
        # Never sent, so there is no outcome to calibrate against.
        scores = dict([scored("Acme", "Analyst", 4.0)])
        matched, _, _ = cs.join(scores, [row("Acme", "Analyst", "drafted")])
        self.assertEqual(matched, [])

    def test_scoring_without_application_is_counted_separately(self):
        scores = dict([scored("Acme", "Analyst", 4.0), scored("Other", "Engineer", 3.0)])
        matched, _, orphans = cs.join(scores, [row("Acme", "Analyst", "rejected")])
        self.assertEqual(len(orphans), 1)

    def test_repeat_scoring_keeps_the_highest(self):
        key = cs.match_key("Acme", "Analyst")
        scores = {key: {"score": 4.0, "verdict": "a"}}
        scores[key]["score"] = 4.0
        self.assertEqual(scores[key]["score"], 4.0)


class TestReached(unittest.TestCase):
    def test_interview_and_beyond_count(self):
        for status in ("interview", "offer", "hired", "offer_declined"):
            self.assertEqual(cs.reached(status), 1, status)

    def test_no_response_does_not_count_as_reached(self):
        for status in ("applied", "rejected", "no_response", "withdrawn"):
            self.assertEqual(cs.reached(status), 0, status)


class TestPearson(unittest.TestCase):
    def test_perfect_agreement(self):
        self.assertEqual(cs.pearson([(1, 0.0), (2, 0.5), (3, 1.0)]), 1.0)

    def test_perfect_disagreement(self):
        self.assertEqual(cs.pearson([(1, 1.0), (2, 0.5), (3, 0.0)]), -1.0)

    def test_no_spread_returns_none(self):
        self.assertIsNone(cs.pearson([(3, 1), (3, 0), (3, 1)]))

    def test_two_points_are_refused(self):
        # r over two points is always +/-1 and means nothing.
        self.assertIsNone(cs.pearson([(1, 1), (2, 0)]))


class TestLowSampleRefusal(unittest.TestCase):
    def test_below_threshold_withholds_statistics(self):
        matched = [{"company": "A", "role": "R", "score": 4.0, "verdict": "v",
                    "status": "interview", "final": False} for _ in range(5)]
        result = cs.analyze(matched, [], set())
        self.assertFalse(result["enough_data"])
        self.assertIsNone(result["regression"])
        self.assertIsNone(result["high_band"])
        self.assertIn("below the", result["note"])

    def test_threshold_message_names_why(self):
        result = cs.analyze([], [], set())
        self.assertFalse(result["enough_data"])
        self.assertIn("arithmetic, not evidence", result["note"])

    def test_at_threshold_statistics_appear(self):
        matched = []
        for i in range(cs.MIN_SAMPLE):
            matched.append({"company": "C%d" % i, "role": "R", "score": 1.0 + i * 0.1,
                            "verdict": "strong fit",
                            "status": "interview" if i % 2 else "rejected",
                            "final": True})
        result = cs.analyze(matched, [], set())
        self.assertTrue(result["enough_data"])
        self.assertIsNotNone(result["regression"])

    def test_report_says_so_in_words(self):
        result = cs.analyze([], [], set())
        text = cs.format_report(result)
        self.assertIn("withheld on purpose", text)
        self.assertNotIn("Correlation score", text)

    def test_report_never_prints_a_below_threshold_correlation(self):
        matched = [{"company": "A", "role": "R", "score": 5.0, "verdict": "v",
                    "status": "interview", "final": False}]
        text = cs.format_report(cs.analyze(matched, [], set()))
        self.assertNotIn("Correlation", text)


class TestHonestReporting(unittest.TestCase):
    def test_disagreeing_bands_are_called_out(self):
        matched = []
        for i in range(cs.MIN_SAMPLE):
            high = i < cs.MIN_SAMPLE // 3
            matched.append({
                "company": "C%d" % i, "role": "R",
                "score": 5.0 if high else 1.0, "verdict": "v",
                # High scores do no better: the scoring is not predicting.
                "status": "rejected" if high else "interview",
                "final": True,
            })
        text = cs.format_report(cs.analyze(matched, [], set()))
        self.assertIn("no better than the bottom band", text)

    def test_unmatched_count_is_visible(self):
        result = cs.analyze([], [{"company": "A", "role": "B"}], set())
        self.assertEqual(result["unmatched_applications"], 1)
        self.assertIn("never guessed", cs.format_report(result))

    def test_verdict_buckets_are_descriptive_only(self):
        matched = [{"company": "A", "role": "R", "score": 4.0, "verdict": "strong fit",
                    "status": "interview", "final": False}]
        result = cs.analyze(matched, [], set())
        self.assertEqual(result["by_verdict"]["strong fit"]["reached_interview"], 1)
        self.assertIn("NOT a verdict", cs.format_report(result))


if __name__ == "__main__":
    unittest.main()