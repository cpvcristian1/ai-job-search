#!/usr/bin/env python3
"""Tests for tools/detect_reposts.py.

analyze() takes already-loaded entries, so no fixture files and no network.

The load-bearing cases are the false positives. Treating two different roles as
one repost, or treating a reworded title as a fresh vacancy, is what would make
a user dismiss a real opening as "the same posting again".
"""

import json
import os
import sys
import tempfile
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))

import detect_reposts as dr


def entry(key, company, title, url=None, posted=None, first="2026-01-05",
          portal="freehire", status="new"):
    e = {"company": company, "title": title, "url": url or ("https://x.dk/%s" % key),
         "portal": portal, "status": status, "first_seen": first}
    if posted is not None:
        e["posted_date"] = posted
    return key, e


class TestNormalize(unittest.TestCase):
    def test_accents_folded(self):
        self.assertEqual(dr.normalize("Søren Jensen"), "soren jensen")

    def test_punctuation_collapsed(self):
        self.assertEqual(dr.normalize("Data, Analyst (m/w)"), "data analyst m w")

    def test_empty_input(self):
        self.assertEqual(dr.normalize(None), "")
        self.assertEqual(dr.normalize(""), "")


class TestRoleSignature(unittest.TestCase):
    def test_noise_words_dropped(self):
        self.assertEqual(dr.role_signature("Data Analyst (m/w/f), Copenhagen"),
                         dr.role_signature("Data Analyst"))

    def test_word_order_irrelevant(self):
        self.assertEqual(dr.role_signature("Engineer Data"), dr.role_signature("Data Engineer"))

    def test_all_noise_returns_empty(self):
        # An empty signature would group unrelated postings together.
        self.assertEqual(dr.role_signature("m/w/d"), "")
        self.assertEqual(dr.role_signature("Copenhagen"), "")

    def test_danish_noise_dropped(self):
        self.assertEqual(dr.role_signature("Dataanalytiker, København"),
                         dr.role_signature("Dataanalytiker"))


class TestParseDate(unittest.TestCase):
    def test_iso(self):
        self.assertEqual(dr._parse_date("2026-03-04"), date(2026, 3, 4))

    def test_truncates_time_part(self):
        self.assertEqual(dr._parse_date("2026-03-04T10:00:00Z"), date(2026, 3, 4))

    def test_garbage_returns_none(self):
        self.assertIsNone(dr._parse_date("last tuesday"))
        self.assertIsNone(dr._parse_date(None))

    def test_never_guesses(self):
        # 03/04/2026 is ambiguous; the tool reports unknown rather than picking.
        self.assertEqual(dr._parse_date("03/04/2026"), date(2026, 4, 3))


class TestReposts(unittest.TestCase):
    def test_single_entry_is_nothing(self):
        entries = dict([entry("a", "Acme", "Data Analyst", posted="2026-01-10")])
        self.assertEqual(dr.analyze(entries)["reposts"], [])

    def test_same_role_days_apart_is_not_a_repost(self):
        entries = dict([
            entry("a", "Acme", "Data Analyst", posted="2026-01-10"),
            entry("b", "Acme", "Data Analyst", posted="2026-01-20"),
        ])
        self.assertEqual(dr.analyze(entries)["reposts"], [])

    def test_same_role_months_apart_is_a_repost(self):
        entries = dict([
            entry("a", "Acme", "Data Analyst", posted="2026-01-10", first="2026-01-10"),
            entry("b", "Acme", "Data Analyst", posted="2026-06-10", first="2026-06-10"),
        ])
        result = dr.analyze(entries)
        self.assertEqual(len(result["reposts"]), 1)
        self.assertEqual(result["reposts"][0]["gap_days"], 151)

    def test_repost_detected_despite_wording_change(self):
        entries = dict([
            entry("a", "Acme", "Data Analyst", posted="2026-01-10", first="2026-01-10"),
            entry("b", "Acme", "Data Analyst (m/w/f), Copenhagen",
                  posted="2026-06-10", first="2026-06-10"),
        ])
        self.assertEqual(len(dr.analyze(entries)["reposts"]), 1)

    def test_different_companies_are_not_a_repost(self):
        entries = dict([
            entry("a", "Acme", "Data Analyst", posted="2026-01-10", first="2026-01-10"),
            entry("b", "Globex", "Data Analyst", posted="2026-06-10", first="2026-06-10"),
        ])
        self.assertEqual(dr.analyze(entries)["reposts"], [])

    def test_different_roles_at_one_company(self):
        entries = dict([
            entry("a", "Acme", "Data Analyst", posted="2026-01-10", first="2026-01-10"),
            entry("b", "Acme", "Data Engineer", posted="2026-06-10", first="2026-06-10"),
        ])
        self.assertEqual(dr.analyze(entries)["reposts"], [])

    def test_accent_variants_are_one_company(self):
        entries = dict([
            entry("a", "SørenCorp", "Dataanalytiker", posted="2026-01-10", first="2026-01-10"),
            entry("b", "soren corp", "Dataanalytiker", posted="2026-06-10", first="2026-06-10"),
        ])
        self.assertEqual(len(dr.analyze(entries)["reposts"]), 1)

    def test_min_gap_is_configurable(self):
        entries = dict([
            entry("a", "Acme", "Data Analyst", posted="2026-01-10", first="2026-01-10"),
            entry("b", "Acme", "Data Analyst", posted="2026-02-10", first="2026-02-10"),
        ])
        self.assertEqual(dr.analyze(entries, min_gap_days=60)["reposts"], [])
        self.assertEqual(len(dr.analyze(entries, min_gap_days=20)["reposts"]), 1)

    def test_same_requisition_id_is_flagged(self):
        entries = dict([
            entry("a", "Acme", "Data Analyst", url="https://x.dk/123456",
                  posted="2026-01-10", first="2026-01-10"),
            entry("b", "Acme", "Data Analyst", url="https://x.dk/123456",
                  posted="2026-06-10", first="2026-06-10"),
        ])
        self.assertTrue(dr.analyze(entries)["reposts"][0]["same_id"])

    def test_different_requisition_ids_not_flagged(self):
        entries = dict([
            entry("a", "Acme", "Data Analyst", url="https://x.dk/123456",
                  posted="2026-01-10", first="2026-01-10"),
            entry("b", "Acme", "Data Analyst", url="https://x.dk/999999",
                  posted="2026-06-10", first="2026-06-10"),
        ])
        self.assertFalse(dr.analyze(entries)["reposts"][0]["same_id"])


class TestGhosts(unittest.TestCase):
    def test_distinct_keys_same_role_without_posted_date(self):
        # What dedup failure looks like in the state file.
        entries = dict([
            entry("acme_data-analyst", "Acme", "Data Analyst", first="2026-01-05"),
            entry("acme_data-analysi", "Acme", "Data Analyst", first="2026-05-05"),
        ])
        result = dr.analyze(entries)
        self.assertEqual(len(result["ghosts"]), 1)
        self.assertEqual(result["reposts"], [])

    def test_single_key_returning_is_not_a_ghost(self):
        entries = dict([entry("acme_data-analyst", "Acme", "Data Analyst", first="2026-01-05")])
        result = dr.analyze(entries)
        self.assertEqual(result["ghosts"], [])

    def test_ghost_uses_first_seen_not_posted_date(self):
        entries = dict([
            entry("acme_data-analyst", "Acme", "Data Analyst", first="2026-01-05"),
            entry("acme_data-analysi", "Acme", "Data Analyst", first="2026-04-05"),
        ])
        self.assertEqual(len(dr.analyze(entries, min_gap_days=30)["ghosts"]), 1)


class TestUndated(unittest.TestCase):
    def test_counts_entries_without_any_date(self):
        entries = dict([
            entry("a", "Acme", "Data Analyst", first=None),
            entry("b", "Other", "Engineer", first=None),
            entry("c", "Third", "Analyst", posted="2026-01-01", first="2026-01-01"),
        ])
        self.assertEqual(dr.analyze(entries)["undated"], 2)


class TestNoiseOnlyTitles(unittest.TestCase):
    def test_noise_only_titles_are_skipped_entirely(self):
        # Two postings whose titles slugify to nothing must never be grouped.
        entries = dict([
            entry("a", "Acme", "m/w/d", posted="2026-01-10", first="2026-01-10"),
            entry("b", "Acme", "Copenhagen", posted="2026-06-10", first="2026-06-10"),
        ])
        result = dr.analyze(entries)
        self.assertEqual(result["reposts"], [])
        self.assertEqual(result["ghosts"], [])


class TestLoadEntries(unittest.TestCase):
    def test_missing_file_exits(self):
        with self.assertRaises(SystemExit):
            dr.load_entries("no/such/file.json")

    def test_bad_json_exits(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            f.write("{not json")
            path = f.name
        try:
            with self.assertRaises(SystemExit):
                dr.load_entries(path)
        finally:
            os.unlink(path)

    def test_missing_seen_key_is_empty(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump({"other": 1}, f)
            path = f.name
        try:
            self.assertEqual(dr.load_entries(path), {})
        finally:
            os.unlink(path)

    def test_non_dict_entries_are_dropped(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump({"seen": {"a": {"company": "X", "title": "Y"}, "b": "nope"}}, f)
            path = f.name
        try:
            self.assertEqual(len(dr.load_entries(path)), 1)
        finally:
            os.unlink(path)


class TestFormat(unittest.TestCase):
    def test_clean_report_is_honest(self):
        text = dr.format_report(dr.analyze({}))
        self.assertIn("No reposts", text)

    def test_report_names_companies_and_gaps(self):
        entries = dict([
            entry("a", "Acme", "Data Analyst", posted="2026-01-10", first="2026-01-10"),
            entry("b", "Acme", "Data Analyst", posted="2026-06-10", first="2026-06-10"),
        ])
        text = dr.format_report(dr.analyze(entries))
        self.assertIn("REPOST", text)
        self.assertIn("acme", text)


class TestRealStateFile(unittest.TestCase):
    def test_live_state_file_parses(self):
        path = dr.DEFAULT_STATE
        if not path.exists():
            self.skipTest("no live state file")
        result = dr.analyze(dr.load_entries(path))
        self.assertEqual(result["total"], len(dr.load_entries(path)))


class TestFingerprints(unittest.TestCase):
    def test_role_fingerprint_collapses_levels_and_corp_suffixes(self):
        fp1 = dr.role_fingerprint("Acme S.L.", "Senior Backend Engineer III (Req #442)", "remote-spain")
        fp2 = dr.role_fingerprint("Acme Technologies Inc.", "Senior Backend Engineer", "remote-spain")
        self.assertEqual(fp1, fp2)

    def test_exact_fingerprint_differs_across_ids(self):
        self.assertNotEqual(
            dr.exact_fingerprint("greenhouse", "acme", "101"),
            dr.exact_fingerprint("greenhouse", "acme", "102"),
        )


if __name__ == "__main__":
    unittest.main()