"""Guards for the reply_classify -> /outcome triage wiring (plan 1.4).

`/outcome` with no arguments must be able to (a) run reply_classify over the
employer replies that already exist, (b) propose a tracker status, and (c) list
the follow-ups that are overdue and in progress - without the caller having to
remember any of the three rules. The logic lives in
`tools/reply_classify.py --triage`; this file pins the invariants that would
otherwise corrupt the tracker silently:

- Only replies /gmail-sync actually logged are read. A user's guess in chat is
  not data, and a note from any other writer must not be mistaken for a reply.
- A proposal is never a write. The tool has no write path at all.
- `no_response` is never proposed: a received email is evidence the
  application is open, not evidence it was ignored.
- A reply that contradicts a closed row is a conflict for /outcome to resolve by
  hand, never an automatic overwrite.
- The follow-up half of the digest is due_followups' own output, so the digest
  and Step 2b can never list different applications.
"""

import csv
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import analyze_patterns as ap  # noqa: E402
import due_followups as df  # noqa: E402
import reply_classify as rc  # noqa: E402

OUTCOME = REPO / ".claude" / "commands" / "outcome.md"

HEADER = ("date,company,sector,role,role_type,channel,status,contact_person,"
          "fit_rating,notes,cv_file,cover_letter_file,source,deadline").split(",")

TODAY = date(2026, 10, 9)


def write_tracker(path, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=HEADER)
        writer.writeheader()
        for row in rows:
            writer.writerow({name: row.get(name, "") for name in HEADER})


def application(status="applied", when="2026-09-01", notes="", company="Acme", role="Analyst"):
    row = {name: "" for name in HEADER}
    row.update({"date": when, "company": company, "sector": "tech", "role": role,
                "role_type": "full-time", "channel": "portal", "status": status,
                "notes": notes})
    return row


class TestLoggedReplies(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "job_search_tracker.csv")

    def test_reads_the_subject_gmail_sync_logged(self):
        write_tracker(self.path, [application(
            notes='2026-10-02 gmail-sync: interview ("Invitation to interview - phone screen")')])
        rows, _ = ap.load_rows(self.path)
        replies = rc.logged_replies(rows, 30, TODAY)
        self.assertEqual(len(replies), 1)
        self.assertEqual(replies[0]["company"], "Acme")
        self.assertEqual(replies[0]["result"]["status"], "interview")

    def test_ignores_replies_older_than_the_window(self):
        write_tracker(self.path, [application(
            notes='2026-01-02 gmail-sync: rejected ("Unfortunately we decided to move on")')])
        rows, _ = ap.load_rows(self.path)
        self.assertEqual(rc.logged_replies(rows, 30, TODAY), [])

    def test_ignores_notes_from_other_writers(self):
        # A follow-up marker and a plain quote carry no reply, so neither is one.
        write_tracker(self.path, [application(
            notes='followed up 2026-10-05 "deadline extended" said the recruiter')])
        rows, _ = ap.load_rows(self.path)
        self.assertEqual(rc.logged_replies(rows, 365, TODAY), [])

    def test_no_replies_is_not_an_error(self):
        write_tracker(self.path, [application()])
        rows, _ = ap.load_rows(self.path)
        result = rc.triage(rows, 30, TODAY)
        self.assertEqual(result["proposals"], [])
        self.assertIn("No employer replies logged", rc.format_report(result))


class TestProposals(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "job_search_tracker.csv")

    def triage(self, rows):
        write_tracker(self.path, rows)
        loaded, _ = ap.load_rows(self.path)
        return rc.triage(loaded, 30, TODAY)

    def test_proposes_the_status_from_a_logged_reply(self):
        result = self.triage([application(
            notes='2026-10-02 gmail-sync: interview ("Invitation to interview - phone screen")')])
        self.assertEqual(len(result["proposals"]), 1)
        proposal = result["proposals"][0]
        self.assertEqual((proposal["current"], proposal["proposed"]), ("applied", "interview"))
        self.assertEqual(proposal["category"], "interview")

    def test_proposal_never_touches_the_tracker(self):
        # The tool has no write path: a triage run leaves the file byte-identical.
        write_tracker(self.path, [application(
            notes='2026-10-02 gmail-sync: rejected ("Unfortunately we have decided to move on")')])
        before = Path(self.path).read_bytes()
        loaded, _ = ap.load_rows(self.path)
        result = rc.triage(loaded, 30, TODAY)
        self.assertEqual(len(result["proposals"]), 1)
        self.assertEqual(Path(self.path).read_bytes(), before)

    def test_no_response_is_never_proposed(self):
        result = self.triage([application(
            notes='2026-10-02 gmail-sync: info ("Out of office - automatic reply")')])
        self.assertEqual(result["proposals"], [])

    def test_offer_proposal_needs_the_users_decision(self):
        result = self.triage([application(
            notes='2026-10-02 gmail-sync: offer ("We are pleased to offer you the position")')])
        self.assertEqual([p["proposed"] for p in result["proposals"]], ["offer"])

    def test_a_reply_against_a_closed_row_is_a_conflict(self):
        result = self.triage([application(status="rejected",
            notes='2026-10-02 gmail-sync: interview ("Invitation to interview - phone screen")')])
        self.assertEqual(result["proposals"], [])
        self.assertEqual(len(result["conflicts"]), 1)
        self.assertEqual(result["conflicts"][0]["status"], "rejected")

    def test_newest_reply_wins_per_application(self):
        # Two replies in one window: the tracker follows the latest signal.
        result = self.triage([application(
            notes='2026-10-01 gmail-sync: interview ("Invitation to interview") '
                  '2026-10-05 gmail-sync: rejected ("Unfortunately we decided to move on")')])
        self.assertEqual(len(result["proposals"]), 1)
        self.assertEqual(result["proposals"][0]["proposed"], "rejected")

    def test_a_status_that_already_matches_is_not_reproposed(self):
        result = self.triage([application(status="interview",
            notes='2026-10-05 gmail-sync: interview ("Invitation to interview - phone screen")')])
        self.assertEqual(result["proposals"], [])


class TestFollowupHalf(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "job_search_tracker.csv")

    def test_digest_reuses_due_followups_own_lists(self):
        rows = [application(when="2026-08-01"), application(when="2026-10-08", company="Beta")]
        write_tracker(self.path, rows)
        loaded, _ = ap.load_rows(self.path)
        result = rc.triage(loaded, 30, TODAY)
        self.assertEqual(result["followups"]["due"], df.summarize(loaded, today=TODAY)["due"])
        self.assertEqual([c["company"] for c in result["followups"]["due"]], ["Acme"])

    def test_report_names_the_due_and_in_progress_rows(self):
        rows = [application(when="2026-08-01"),
                application(when="2026-08-01", company="Beta",
                            notes="followed up 2026-08-10 followed up 2026-08-20")]
        write_tracker(self.path, rows)
        loaded, _ = ap.load_rows(self.path)
        text = rc.format_report(rc.triage(loaded, 30, TODAY))
        self.assertIn("DUE a follow-up", text)
        self.assertIn("Acme", text)
        self.assertIn("Had two follow-ups already", text)

    def test_drafted_rows_are_never_chased_by_the_digest(self):
        rows = [application(status="drafted", when="2020-01-01")]
        write_tracker(self.path, rows)
        loaded, _ = ap.load_rows(self.path)
        result = rc.triage(loaded, 30, TODAY)
        self.assertEqual(result["followups"]["due"], [])


class TestCliTriage(unittest.TestCase):
    """The command runs in a child process, the way /outcome runs it."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "job_search_tracker.csv")
        today_str = date.today().isoformat()
        write_tracker(self.path, [application(
            notes=f'{today_str} gmail-sync: interview ("Invitation to interview - phone screen")')])

    def test_json_triage_emits_the_proposal(self):
        proc = subprocess.run(
            [sys.executable, str(REPO / "tools" / "reply_classify.py"),
             "--triage", "--tracker", self.path, "--json"],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["proposals"][0]["proposed"], "interview")
        self.assertIn("followups", payload)

    def test_text_triage_marks_proposals_and_followups(self):
        proc = subprocess.run(
            [sys.executable, str(REPO / "tools" / "reply_classify.py"),
             "--triage", "--tracker", self.path],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("PROPOSED tracker status", proc.stdout)
        self.assertIn("Open applications", proc.stdout)  # due_followups' own report

    def test_plain_subject_mode_is_unchanged(self):
        # /gmail-sync Step 5 cross-checks one subject at a time; --triage must
        # not have disturbed that contract.
        proc = subprocess.run(
            [sys.executable, str(REPO / "tools" / "reply_classify.py"),
             "--json", "We are pleased to offer you the position"],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload[0]["status"], "offer")
        self.assertIsInstance(payload, list)


class TestOutcomeSpecWiring(unittest.TestCase):
    """/outcome's spec must actually send the agent to the triage tool."""

    def setUp(self):
        self.text = OUTCOME.read_text(encoding="utf-8")

    def test_no_argument_mode_runs_the_triage_tool(self):
        self.assertIn(
            "python3 tools/reply_classify.py --triage",
            self.text,
            "/outcome's no-argument mode must call reply_classify --triage, "
            "otherwise the classifier stays wired only to /gmail-sync",
        )

    def test_digest_lists_overdue_and_in_progress_followups(self):
        self.assertIn("python3 tools/due_followups.py --json", self.text)

    def test_digest_never_writes_on_its_own(self):
        self.assertIn(
            "never write",
            self.text,
            "the digest must stay read-only - proposals are confirmed by the user first",
        )


if __name__ == "__main__":
    unittest.main()
