#!/usr/bin/env python3
"""Tests for tools/due_followups.py and tools/reply_classify.py.

Both decide things that get written into the tracker, so the exclusion rules and
the ordering rules carry the weight: a follow-up offered on a draft, a third
follow-up offered after two, or a rejection recorded from a subject that only
mentions an application, all corrupt data the user acts on.
"""

import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))

import analyze_patterns as ap
import due_followups as df
import reply_classify as rc


def row(status="applied", when="2026-01-01", notes="", company="Acme", role="Analyst"):
    return {"company": company, "role": role, "status": status, "notes": notes,
            "date": when, "channel": "email", "contact_person": "",
            "_status": ap.normalize_status(status), "_date": ap.parse_date(when)}


TODAY = date(2026, 3, 1)


class TestFollowupsSent(unittest.TestCase):
    def test_counts_markers(self):
        r = row(notes="followed up 2026-02-01 and followed up 2026-02-20")
        self.assertEqual(df.followups_sent(r), 2)

    def test_zero_when_absent(self):
        self.assertEqual(df.followups_sent(row(notes="rejected - no feedback")), 0)


class TestLastContact(unittest.TestCase):
    def test_uses_row_date(self):
        self.assertEqual(df.last_contact_date(row(when="2026-02-10")), date(2026, 2, 10))

    def test_a_followup_marker_resets_the_clock(self):
        # The employer is not silent about a message sent last week.
        r = row(when="2026-01-01", notes="followed up 2026-02-25")
        self.assertEqual(df.last_contact_date(r), date(2026, 2, 25))

    def test_uses_the_latest_of_the_two(self):
        r = row(when="2026-02-10", notes="followed up 2026-01-05")
        self.assertEqual(df.last_contact_date(r), date(2026, 2, 10))

    def test_unparseable_date_yields_none(self):
        self.assertIsNone(df.last_contact_date(row(when="whenever")))


class TestDueCandidates(unittest.TestCase):
    def test_due_after_threshold(self):
        rows = [row(when="2026-02-10")]
        due = df.due_candidates(rows, threshold=10, today=TODAY)
        self.assertTrue(due[0]["due"])
        self.assertEqual(due[0]["days_quiet"], 19)

    def test_not_due_before_threshold(self):
        due = df.due_candidates([row(when="2026-02-25")], threshold=10, today=TODAY)
        self.assertFalse(due[0]["due"])

    def test_drafts_are_never_chased(self):
        # Nothing was sent, so nobody is late replying.
        due = df.due_candidates([row(status="drafted", when="2020-01-01")], today=TODAY)
        self.assertEqual(due, [])

    def test_final_rows_excluded(self):
        for status in ap.FINAL:
            due = df.due_candidates([row(status=status, when="2020-01-01")], today=TODAY)
            self.assertEqual(due, [], status)

    def test_legacy_space_status_still_excluded(self):
        due = df.due_candidates([row(status="offer declined", when="2020-01-01")], today=TODAY)
        self.assertEqual(due, [])

    def test_third_followup_never_offered(self):
        r = row(when="2026-01-01", notes="followed up 2026-01-10 followed up 2026-01-20")
        result = df.summarize([r], today=TODAY)
        self.assertEqual(result["due"], [])
        self.assertEqual(len(result["exhausted"]), 1)

    def test_undated_row_is_unknown_not_due(self):
        r = row(when="whenever")
        result = df.summarize([r], today=TODAY)
        self.assertEqual(result["due"], [])
        self.assertEqual(len(result["unknown_date"]), 1)
        self.assertIsNone(result["unknown_date"][0]["days_quiet"])

    def test_quietest_first(self):
        rows = [row(company="A", when="2026-02-27"), row(company="B", when="2026-01-05")]
        due = df.due_candidates(rows, today=TODAY)
        self.assertEqual(due[0]["company"], "B")


class TestDueReport(unittest.TestCase):
    def test_says_when_nothing_is_open(self):
        self.assertIn("No open applications", df.format_report(df.summarize([], today=TODAY)))

    def test_names_the_exhausted_rows(self):
        r = row(when="2026-01-01", notes="followed up 2026-01-10 followed up 2026-01-20")
        text = df.format_report(df.summarize([r], today=TODAY))
        self.assertIn("do NOT offer a third", text)

    def test_reports_unknown_dates(self):
        text = df.format_report(df.summarize([row(when="nope")], today=TODAY))
        self.assertIn("Unknown quiet time", text)


class TestReplyClassify(unittest.TestCase):
    def test_offer(self):
        r = rc.classify("We are pleased to offer you the position")
        self.assertEqual(r["status"], "offer")

    def test_danish_offer(self):
        self.assertEqual(rc.classify("Tilbud: Dataanalytiker hos Acme")["status"], "offer")

    def test_interview(self):
        self.assertEqual(rc.classify("Invitation to interview - phone screen")["status"], "interview")

    def test_danish_interview(self):
        self.assertEqual(rc.classify("Invitation til telefonsamtale")["status"], "interview")

    def test_hired(self):
        self.assertEqual(rc.classify("Welcome aboard the team")["status"], "hired")

    def test_danish_hired(self):
        self.assertEqual(rc.classify("Vi er glade vi har valgt dig")["status"], "hired")

    def test_rejected(self):
        self.assertEqual(rc.classify("Unfortunately we have decided to move on")["status"], "rejected")

    def test_danish_rejected(self):
        self.assertEqual(rc.classify("Desvaerre, vi har valgt en anden kandidat")["status"], "rejected")

    def test_confirmation_is_not_a_status_change(self):
        # The most common subject in the inbox must not move the pipeline.
        r = rc.classify("We have received your application")
        self.assertEqual(r["category"], "info")
        self.assertIsNone(r["status"])

    def test_under_review_is_not_no_response(self):
        r = rc.classify("Your application is under review")
        self.assertIsNone(r["status"])
        self.assertNotEqual(r["category"], "no_response")

    def test_ambiguous_returns_unknown(self):
        r = rc.classify("Following up on our conversation last week")
        self.assertEqual(r["category"], "unknown")
        self.assertIsNone(r["status"])

    def test_empty_subject(self):
        self.assertEqual(rc.classify("")["category"], "unknown")

    def test_case_insensitive(self):
        self.assertEqual(rc.classify("UNFORTUNATELY")["status"], "rejected")

    def test_statuses_are_canonical_only(self):
        # Anything written back must be a value /outcome defines.
        subjects = ["offer sent", "interview tomorrow", "unfortunately not", "welcome aboard",
                    "we received your application", "hello there", ""]
        for s in subjects:
            status = rc.classify(s)["status"]
            if status is not None:
                self.assertIn(status, ap.CANONICAL, s)


class TestReplyOrder(unittest.TestCase):
    def test_offer_beats_generic_mention(self):
        # "application" appears in both; the offer must win.
        r = rc.classify("Your application: we can make you an offer")
        self.assertEqual(r["status"], "offer")

    def test_interview_beats_info(self):
        r = rc.classify("We received your application - next step is an interview")
        self.assertEqual(r["status"], "interview")

    def test_no_response_never_inferred(self):
        # A received email is not evidence of being ignored.
        for s in ("automatic reply", "out of office", "we received your application"):
            self.assertNotEqual(rc.classify(s)["category"], "no_response", s)


if __name__ == "__main__":
    unittest.main()