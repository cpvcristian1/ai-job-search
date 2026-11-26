"""Tests for the canonical AutoJob Lifecycle & State Machine Engine."""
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

import lifecycle as lc


class TestStatusNormalization(unittest.TestCase):
    def test_canonical_statuses(self):
        for status in lc.CANONICAL_STATES:
            self.assertEqual(lc.normalize_status(status), status)

    def test_legacy_space_aliases(self):
        self.assertEqual(lc.normalize_status("no response"), "no_response")
        self.assertEqual(lc.normalize_status("offer declined"), "offer_declined")
        self.assertEqual(lc.normalize_status("NO RESPONSE"), "no_response")
        self.assertEqual(lc.normalize_status("OFFER DECLINED"), "offer_declined")

    def test_final_states_membership(self):
        for s in ("rejected", "no_response", "withdrawn", "offer_declined", "hired"):
            self.assertTrue(lc.is_final_status(s))
            self.assertTrue(lc.is_final_status(s.replace("_", " ")))
        for s in ("drafted", "applied", "interview", "offer"):
            self.assertFalse(lc.is_final_status(s))


class TestTransitionValidation(unittest.TestCase):
    def test_valid_forward_transitions(self):
        # drafted -> applied
        res = lc.validate_transition("drafted", "applied")
        self.assertTrue(res.allowed)

        # applied -> interview
        res = lc.validate_transition("applied", "interview")
        self.assertTrue(res.allowed)

        # interview -> offer
        res = lc.validate_transition("interview", "offer")
        self.assertTrue(res.allowed)

        # offer -> hired
        res = lc.validate_transition("offer", "hired")
        self.assertTrue(res.allowed)
        self.assertTrue(res.is_terminal)

    def test_invalid_jumps(self):
        # drafted -> hired (illegal jump)
        res = lc.validate_transition("drafted", "hired")
        self.assertFalse(res.allowed)
        self.assertTrue(res.requires_override)

        # applied -> hired (cannot hire without offer)
        res = lc.validate_transition("applied", "hired")
        self.assertFalse(res.allowed)

    def test_final_state_locks(self):
        # rejected cannot transition back to applied
        res = lc.validate_transition("rejected", "applied")
        self.assertFalse(res.allowed)
        self.assertTrue(res.requires_override)

        # but force override works
        res_forced = lc.validate_transition("rejected", "applied", force=True)
        self.assertTrue(res_forced.allowed)

    def test_no_response_can_reopen_on_late_contact(self):
        # no_response -> interview (allowed when employer replies late)
        res = lc.validate_transition("no_response", "interview")
        self.assertTrue(res.allowed)


class TestFollowupCadence(unittest.TestCase):
    def test_fresh_application(self):
        today = date(2026, 11, 9)
        row = {"date": "2026-11-05", "status": "applied", "notes": ""}
        cad = lc.evaluate_followup_cadence(row, threshold_days=10, today=today)
        self.assertEqual(cad["state"], lc.FollowupCadenceState.FRESH.value)
        self.assertFalse(cad["is_due"])
        self.assertEqual(cad["days_quiet"], 4)

    def test_due_followup_1(self):
        today = date(2026, 11, 9)
        row = {"date": "2026-10-25", "status": "applied", "notes": ""}
        cad = lc.evaluate_followup_cadence(row, threshold_days=10, today=today)
        self.assertEqual(cad["state"], lc.FollowupCadenceState.DUE_FOLLOWUP_1.value)
        self.assertTrue(cad["is_due"])
        self.assertEqual(cad["days_quiet"], 15)

    def test_waiting_and_due_followup_2(self):
        today = date(2026, 11, 9)
        # Follow-up sent 3 days ago -> waiting
        row = {
            "date": "2026-10-15",
            "status": "applied",
            "notes": "followed up 2026-11-06 (email)"
        }
        cad = lc.evaluate_followup_cadence(row, threshold_days=10, today=today)
        self.assertEqual(cad["state"], lc.FollowupCadenceState.WAITING_FOLLOWUP_1.value)
        self.assertFalse(cad["is_due"])
        self.assertEqual(cad["days_quiet"], 3)

        # Follow-up sent 12 days ago -> due followup 2
        row["notes"] = "followed up 2026-10-28 (email)"
        cad2 = lc.evaluate_followup_cadence(row, threshold_days=10, today=today)
        self.assertEqual(cad2["state"], lc.FollowupCadenceState.DUE_FOLLOWUP_2.value)
        self.assertTrue(cad2["is_due"])

    def test_exhausted_followups(self):
        today = date(2026, 11, 9)
        row = {
            "date": "2026-10-01",
            "status": "applied",
            "notes": "followed up 2026-10-12 (email) | followed up 2026-10-25 (email)"
        }
        cad = lc.evaluate_followup_cadence(row, threshold_days=10, today=today)
        self.assertEqual(cad["state"], lc.FollowupCadenceState.EXHAUSTED.value)
        self.assertFalse(cad["is_due"])
        self.assertEqual(cad["followups_sent"], 2)


class TestTrackerMutations(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.tracker_path = Path(self.tmp.name) / "tracker.csv"
        rows = [
            {
                "date": "2026-10-20",
                "company": "Acme",
                "sector": "tech",
                "role": "Engineer",
                "role_type": "full-time",
                "channel": "portal",
                "status": "applied",
                "contact_person": "Jane",
                "fit_rating": "Strong Fit",
                "notes": "",
                "cv_file": "cv/acme.pdf",
                "cover_letter_file": "cover_letters/acme.pdf",
                "source": "remoteok",
                "deadline": "2026-11-30",
            }
        ]
        lc.save_tracker(rows, self.tracker_path)

    def test_apply_transition_success(self):
        today = date(2026, 11, 9)
        res = lc.apply_transition(
            company="Acme",
            role="Engineer",
            to_status="interview",
            note="Phone screen with recruiter",
            path=self.tracker_path,
            today=today
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["new_status"], "interview")

        # Verify on disk
        loaded = lc.load_tracker(self.tracker_path)
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0]["status"], "interview")
        self.assertIn("Phone screen with recruiter", loaded[0]["notes"])
        self.assertIn("2026-11-09", loaded[0]["notes"])

    def test_apply_transition_rejects_illegal(self):
        with self.assertRaises(ValueError):
            lc.apply_transition(
                company="Acme",
                role="Engineer",
                to_status="hired",  # cannot jump applied -> hired
                path=self.tracker_path
            )

    def test_record_followup(self):
        today = date(2026, 11, 9)
        res = lc.record_followup(
            company="Acme",
            role="Engineer",
            channel="email",
            path=self.tracker_path,
            today=today
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["followups_sent"], 1)

        loaded = lc.load_tracker(self.tracker_path)
        self.assertIn("followed up 2026-11-09 (email)", loaded[0]["notes"])


class TestCliInterface(unittest.TestCase):
    def test_validate_cli(self):
        proc = subprocess.run(
            [sys.executable, str(REPO / "tools" / "lifecycle.py"), "validate", "--from", "applied", "--to", "interview"],
            capture_output=True, text=True
        )
        self.assertEqual(proc.returncode, 0)
        data = json.loads(proc.stdout)
        self.assertTrue(data["allowed"])

    def test_validate_cli_invalid(self):
        proc = subprocess.run(
            [sys.executable, str(REPO / "tools" / "lifecycle.py"), "validate", "--from", "drafted", "--to", "hired"],
            capture_output=True, text=True
        )
        self.assertEqual(proc.returncode, 1)
        data = json.loads(proc.stdout)
        self.assertFalse(data["allowed"])


if __name__ == "__main__":
    unittest.main()
