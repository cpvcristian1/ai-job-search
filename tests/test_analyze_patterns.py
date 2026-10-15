#!/usr/bin/env python3
"""Tests for tools/analyze_patterns.py.

analyze() is pure over pre-built row dicts, so every rule is pinned without a
tracker file. The archive merge is exercised against a temp directory.

The weight sits on the exclusion rules. Counting drafted rows, or computing the
rejection rate off the Rejected/Closed bucket, silently inflates or deflates
every number the user acts on.
"""

import os
import sys
import tempfile
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))

import analyze_patterns as ap


def row(company="Acme", role="Data Analyst", status="applied", sector="Tech",
        channel="portal", when="2026-01-10", **extra):
    r = {"company": company, "role": role, "status": status, "sector": sector,
         "channel": channel, "date": when, "notes": "", "_status": ap.normalize_status(status),
         "_date": ap.parse_date(when), "_sector": sector,
         "_channel": channel.lower(), "_company": company, "_archive": None}
    r.update(extra)
    return r


class TestStatusNormalization(unittest.TestCase):
    def test_canonical_passthrough(self):
        for value in ap.CANONICAL:
            self.assertEqual(ap.normalize_status(value), value)

    def test_legacy_space_forms_read_as_canonical(self):
        self.assertEqual(ap.normalize_status("no response"), "no_response")
        self.assertEqual(ap.normalize_status("offer declined"), "offer_declined")

    def test_case_insensitive(self):
        self.assertEqual(ap.normalize_status("Rejected"), "rejected")

    def test_unknown_returns_empty(self):
        self.assertEqual(ap.normalize_status("maybe"), "")
        self.assertEqual(ap.normalize_status(""), "")
        self.assertEqual(ap.normalize_status(None), "")

    def test_archive_enum_value_is_not_a_tracker_status(self):
        # interview_only belongs to outcome.md, never to the CSV column.
        self.assertEqual(ap.normalize_status("interview_only"), "")


class TestParseDate(unittest.TestCase):
    def test_iso(self):
        self.assertEqual(ap.parse_date("2026-01-10"), date(2026, 1, 10))

    def test_year_only(self):
        self.assertEqual(ap.parse_date("2025"), date(2025, 1, 1))

    def test_unparseable_is_none(self):
        self.assertIsNone(ap.parse_date("last month"))
        self.assertIsNone(ap.parse_date(None))


class TestDraftedExclusion(unittest.TestCase):
    def test_drafted_rows_excluded_from_every_stat(self):
        rows = [row(status="applied"), row(status="drafted"), row(status="drafted")]
        result = ap.analyze(rows)
        self.assertEqual(result["totals"]["sent"], 1)
        self.assertEqual(result["totals"]["drafted_excluded"], 2)
        self.assertEqual(result["funnel"]["Applied"], 1)

    def test_drafted_still_counted_in_the_breakdown(self):
        result = ap.analyze([row(status="applied"), row(status="drafted")])
        self.assertEqual(result["status_breakdown"].get("drafted"), 1)

    def test_drafted_never_counts_as_rejection(self):
        result = ap.analyze([row(status="drafted")])
        self.assertEqual(result["rejections"], 0)
        self.assertEqual(result["resolved"], 0)


class TestRejectionRate(unittest.TestCase):
    def test_denominator_is_resolved_rows_only(self):
        # Two rejected, one still interviewing: the interview is not a rejection
        # and must not be in the denominator either.
        rows = [row(status="rejected"), row(status="rejected"), row(status="interview")]
        result = ap.analyze(rows)
        self.assertEqual(result["resolved"], 2)
        self.assertEqual(result["rejection_rate"], 100.0)

    def test_offer_declined_excluded_from_numerator(self):
        rows = [row(status="rejected"), row(status="offer_declined"), row(status="hired")]
        result = ap.analyze(rows)
        self.assertEqual(result["rejections"], 1)
        self.assertEqual(result["rejection_rate"], 33.3)

    def test_withdrawn_excluded_from_numerator(self):
        rows = [row(status="withdrawn"), row(status="hired")]
        result = ap.analyze(rows)
        self.assertEqual(result["rejections"], 0)
        self.assertEqual(result["rejection_rate"], 0.0)

    def test_no_resolved_rows_is_none_not_zero(self):
        result = ap.analyze([row(status="applied")])
        self.assertIsNone(result["rejection_rate"])

    def test_legacy_space_status_still_resolves(self):
        rows = [row(status="no response"), row(status="hired")]
        result = ap.analyze(rows)
        self.assertEqual(result["rejections"], 1)


class TestFunnel(unittest.TestCase):
    def test_status_alone_undercounts_and_archive_repairs_it(self):
        # Rejected after a final round: status alone says only "sent". Reading it
        # that way reports a search in which nobody ever interviewed, which is
        # the structural undercount the archive merge exists to repair.
        rows = [row(status="rejected")]
        without = ap.analyze(rows)["funnel"]
        self.assertEqual(without["Interview"], 0)
        self.assertEqual(without["Offer"], 0)

        with temp_archive("acme_data-analyst", TICKED_THROUGH_FINAL) as folder:
            rows[0]["_archive"] = folder
            merged = ap.analyze(rows)["funnel"]
        self.assertEqual(merged["Interview"], 1)
        self.assertEqual(merged["Offer"], 0)

    def test_unticked_archive_does_not_raise_the_mark(self):
        rows = [row(status="rejected")]
        with temp_archive("acme_data-analyst", ARCHIVE_ALL_OPEN) as folder:
            rows[0]["_archive"] = folder
            self.assertEqual(ap.analyze(rows)["funnel"]["Interview"], 0)

    def test_interview_status_counts(self):
        result = ap.analyze([row(status="interview")])
        self.assertEqual(result["funnel"]["Interview"], 1)
        self.assertEqual(result["funnel"]["Offer"], 0)

    def test_hired_counts_every_stage(self):
        result = ap.analyze([row(status="hired")])
        for name in ap.STAGES:
            self.assertEqual(result["funnel"][name], 1, name)

    def test_offer_counts_up_to_offer(self):
        result = ap.analyze([row(status="offer")])
        self.assertEqual(result["funnel"]["Interview"], 1)
        self.assertEqual(result["funnel"]["Offer"], 1)
        self.assertEqual(result["funnel"]["Hired"], 0)


def with_archive_stub(rows):
    return ap.analyze(rows)


ARCHIVE_ALL_OPEN = """**Status:** in_progress

- [ ] Phone screen
- [ ] Technical interview
"""

TICKED_THROUGH_FINAL = """**Status:** rejected

- [x] Phone screen
- [x] Technical interview
- [x] Final round
- [ ] Offer received
"""


class temp_archive:
    """Point the module's ARCHIVES at a temp tree holding one outcome.md."""

    def __init__(self, folder, text):
        self.folder = folder
        self.text = text
        self.tmp = None
        self.saved = None

    def __enter__(self):
        self.tmp = tempfile.mkdtemp()
        self.folder_path = os.path.join(self.tmp, self.folder)
        os.makedirs(self.folder_path)
        with open(os.path.join(self.folder_path, "outcome.md"), "w",
                  encoding="utf-8") as f:
            f.write(self.text)
        self.saved = ap.ARCHIVES
        ap.ARCHIVES = self.tmp
        return self.folder_path

    def __exit__(self, *exc):
        ap.ARCHIVES = self.saved
        for base, dirs, files in os.walk(self.tmp, topdown=False):
            for name in files:
                os.unlink(os.path.join(base, name))
            for name in dirs:
                os.rmdir(os.path.join(base, name))
        os.rmdir(self.tmp)
        return False


class TestArchiveStages(unittest.TestCase):
    TEXT_TICKED = """**Status:** rejected

- [x] Phone screen
- [x] Technical interview
- [x] Final round
- [ ] Offer received
"""
    TEXT_UNCHECKED = """**Status:** in_progress

- [ ] Phone screen
- [ ] Technical interview
"""

    def test_ticked_boxes_raise_the_mark(self):
        # Phone, technical and final are all interview stages; no offer ticked.
        self.assertEqual(ap.stages_from_archive(self.TEXT_TICKED), 2)

    def test_ticked_offer_raises_to_offer(self):
        self.assertEqual(ap.stages_from_archive("- [x] Offer received"), 3)

    def test_unticked_boxes_do_not_lower_it(self):
        # An archive that stops at "Final round" left open is unknown, not a
        # record that the stage never happened.
        self.assertEqual(ap.stages_from_archive(self.TEXT_UNCHECKED), 0)

    def test_capital_x_counts(self):
        self.assertEqual(ap.stages_from_archive("- [X] Offer received"), 3)

    def test_danish_offer_line(self):
        self.assertEqual(ap.stages_from_archive("- [x] Tilbud modtaget"), 3)

    def test_reached_stage_takes_the_max(self):
        self.assertEqual(ap.reached_stage("rejected", 3), 3)
        self.assertEqual(ap.reached_stage("hired", 1), 4)
        self.assertEqual(ap.reached_stage("applied", 0), 1)


class TestChannels(unittest.TestCase):
    def test_denominator_is_sent_not_total(self):
        rows = [row(status="applied", channel="portal"),
                row(status="drafted", channel="portal"),
                row(status="drafted", channel="portal")]
        result = ap.analyze(rows)
        self.assertEqual(result["channels"]["portal"]["sent"], 1)

    def test_advance_rate_per_channel(self):
        rows = [row(status="interview", channel="referral"),
                row(status="applied", channel="referral"),
                row(status="interview", channel="portal"),
                row(status="applied", channel="portal")]
        result = ap.analyze(rows)
        self.assertEqual(result["channels"]["referral"]["interview_rate"], 50.0)
        self.assertEqual(result["channels"]["portal"]["interview_rate"], 50.0)

    def test_missing_channel_is_labelled(self):
        rows = [row(status="applied", channel="")]
        self.assertIn("unspecified", ap.analyze(rows)["channels"])

    def test_rejection_rate_per_channel_uses_resolved(self):
        rows = [row(status="rejected", channel="portal"),
                row(status="rejected", channel="portal"),
                row(status="applied", channel="portal")]
        result = ap.analyze(rows)
        self.assertEqual(result["channels"]["portal"]["rejection_rate"], 100.0)


class TestLowSample(unittest.TestCase):
    def test_warns_below_threshold(self):
        result = ap.analyze([row()], min_sample=10)
        self.assertTrue(result["low_sample"])

    def test_silent_at_threshold(self):
        rows = [row(company="C%d" % i) for i in range(10)]
        self.assertFalse(ap.analyze(rows, min_sample=10)["low_sample"])


class TestSkippedRows(unittest.TestCase):
    def test_skipped_rows_are_counted_and_never_guessed(self):
        result = ap.analyze([row()], skipped=3)
        self.assertEqual(result["totals"]["skipped_unknown_status"], 3)
        self.assertIn("skipped", ap.format_report(result))


class TestReportHonesty(unittest.TestCase):
    def test_mentions_drafted_exclusion(self):
        text = ap.format_report(ap.analyze([row(status="applied"), row(status="drafted")]))
        self.assertIn("drafted", text)

    def test_warns_when_nothing_resolved(self):
        text = ap.format_report(ap.analyze([row(status="applied")]))
        self.assertIn("n/a", text)

    def test_flags_undated_rows(self):
        text = ap.format_report(ap.analyze([row(when="not a date")]))
        self.assertIn("unknown", text)

    def test_low_sample_warning_is_present(self):
        text = ap.format_report(ap.analyze([row()], min_sample=10))
        self.assertIn("do not retune", text)


class TestLoadRows(unittest.TestCase):
    def test_missing_tracker_exits(self):
        with self.assertRaises(SystemExit):
            ap.load_rows("no/such/tracker.csv")

    def test_unparseable_date_does_not_drop_the_row(self):
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False,
                                         encoding="utf-8", newline="") as f:
            f.write("date,company,role,status,sector,channel\n")
            f.write("not a date,Acme,Data Analyst,applied,Tech,portal\n")
            path = f.name
        try:
            rows, skipped = ap.load_rows(path)
            self.assertEqual(len(rows), 1)
            self.assertIsNone(rows[0]["_date"])
        finally:
            os.unlink(path)

    def test_unknown_status_is_skipped_not_reclassified(self):
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False,
                                         encoding="utf-8", newline="") as f:
            f.write("date,company,role,status,sector,channel\n")
            f.write("2026-01-01,Acme,Analyst,applied,Tech,portal\n")
            f.write("2026-01-02,Acme,Dev,mystery,Tech,portal\n")
            path = f.name
        try:
            rows, skipped = ap.load_rows(path)
            self.assertEqual(len(rows), 1)
            self.assertEqual(len(skipped), 1)
        finally:
            os.unlink(path)

    def test_empty_status_column_is_skipped(self):
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False,
                                         encoding="utf-8", newline="") as f:
            f.write("date,company,role,status,sector,channel\n")
            f.write("2026-01-01,Acme,Analyst,,Tech,portal\n")
            path = f.name
        try:
            rows, skipped = ap.load_rows(path)
            self.assertEqual((len(rows), len(skipped)), (0, 1))
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()