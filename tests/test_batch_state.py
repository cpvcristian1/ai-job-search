#!/usr/bin/env python3
"""Tests for tools/batch_state.py.

The queue's only real promise is that an interrupted run can be resumed without
re-doing finished work. Everything below is about that promise: claims are not
duplicated, stale claims come back, and `init` never destroys a queue that is
already half done.
"""

import json
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))

import batch_state as bs


def seen_file(tmp, entries):
    path = os.path.join(tmp, "seen_jobs.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"seen": entries}, f)
    return path


def entry(title="Data Analyst", company="Acme", status="new", score=None, url="https://x.dk/1"):
    e = {"title": title, "company": company, "url": url, "status": status}
    if score is not None:
        e["rank_score"] = score
    return e


class BatchCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.state = os.path.join(self.tmp, "batch_state.tsv")
        self.saved_seen = bs.SEEN
        bs.SEEN = seen_file(self.tmp, {
            "k1": entry("Data Analyst", "Acme"),
            "k2": entry("Data Engineer", "Globex"),
            "scored": entry("Already Done", "Third", score=4.0),
            "expired": entry("Gone", "Fourth", status="expired"),
        })

    def tearDown(self):
        bs.SEEN = self.saved_seen
        for name in os.listdir(self.tmp):
            os.unlink(os.path.join(self.tmp, name))
        os.rmdir(self.tmp)


class TestInit(BatchCase):
    def test_adds_only_eligible_entries(self):
        result = bs.init(path=self.state)
        self.assertEqual(result["added"], 2)

    def test_already_scored_is_not_requeued(self):
        bs.init(path=self.state)
        keys = {r["key"] for r in bs.read_rows(self.state)}
        self.assertNotIn("scored", keys)
        self.assertNotIn("expired", keys)

    def test_limit_is_respected(self):
        self.assertEqual(bs.init(limit=1, path=self.state)["added"], 1)

    def test_focus_filters(self):
        bs.init(focus="engineer", path=self.state)
        rows = bs.read_rows(self.state)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["key"], "k2")

    def test_init_twice_is_idempotent(self):
        bs.init(path=self.state)
        self.assertEqual(bs.init(path=self.state)["added"], 0)

    def test_init_preserves_progress(self):
        # Re-running init mid-batch must not resurrect finished work.
        bs.init(path=self.state)
        bs.claim_next(self.state)
        bs.finish("k1", "scored", path=self.state)
        bs.init(path=self.state)
        rows = {r["key"]: r for r in bs.read_rows(self.state)}
        self.assertEqual(rows["k1"]["state"], "done")
        self.assertEqual(rows["k1"]["outcome"], "scored")


class TestClaimNext(BatchCase):
    def test_claims_in_order(self):
        bs.init(path=self.state)
        self.assertEqual(bs.claim_next(self.state)["key"], "k1")
        self.assertEqual(bs.claim_next(self.state)["key"], "k2")

    def test_returns_none_when_drained(self):
        bs.init(path=self.state)
        bs.claim_next(self.state)
        bs.claim_next(self.state)
        self.assertIsNone(bs.claim_next(self.state))

    def test_a_claimed_item_is_not_claimed_twice(self):
        # The whole point: no work is handed out twice.
        bs.init(path=self.state)
        bs.claim_next(self.state)
        self.assertEqual(bs.claim_next(self.state)["key"], "k2")

    def test_stale_claim_is_reclaimed(self):
        bs.init(path=self.state)
        first = bs.claim_next(self.state)
        rows = bs.read_rows(self.state)
        for row in rows:
            if row["key"] == first["key"]:
                old = time.strftime("%Y-%m-%dT%H:%M:%S",
                                    time.localtime(time.time() - bs.STALE_CLAIM_SECONDS - 60))
                row["claimed_at"] = old
        bs.write_rows(rows, self.state)
        self.assertEqual(bs.claim_next(self.state)["key"], first["key"])

    def test_fresh_claim_is_not_reclaimed(self):
        bs.init(path=self.state)
        first = bs.claim_next(self.state)
        self.assertNotEqual(bs.claim_next(self.state)["key"], first["key"])


class TestFinish(BatchCase):
    def test_records_outcome(self):
        bs.init(path=self.state)
        row = bs.claim_next(self.state)
        done = bs.finish(row["key"], "scored", "4.1 strong fit", self.state)
        self.assertEqual(done["state"], "done")
        self.assertEqual(done["outcome"], "scored")
        self.assertTrue(done["finished_at"])

    def test_unknown_key_exits(self):
        bs.init(path=self.state)
        with self.assertRaises(SystemExit):
            bs.finish("nope", "scored", path=self.state)

    def test_failed_items_can_be_retried(self):
        bs.init(path=self.state)
        row = bs.claim_next(self.state)
        bs.finish(row["key"], "failed", "model timeout", self.state)
        rows = {r["key"]: r for r in bs.read_rows(self.state)}
        self.assertEqual(rows[row["key"]]["outcome"], "failed")
        self.assertEqual(rows[row["key"]]["note"], "model timeout")


class TestSummary(BatchCase):
    def test_counts_states_and_outcomes(self):
        bs.init(path=self.state)
        first = bs.claim_next(self.state)
        bs.finish(first["key"], "scored", path=self.state)
        summary = bs.summarize(self.state)
        self.assertEqual(summary["total"], 2)
        self.assertEqual(summary["states"]["done"], 1)
        self.assertEqual(summary["states"]["pending"], 1)
        self.assertEqual(summary["outcomes"]["scored"], 1)

    def test_remaining_lists_unfinished_only(self):
        bs.init(path=self.state)
        first = bs.claim_next(self.state)
        bs.finish(first["key"], "scored", path=self.state)
        remaining = bs.summarize(self.state)["remaining"]
        self.assertEqual([r["key"] for r in remaining], ["k2"])

    def test_stale_claims_counted(self):
        bs.init(path=self.state)
        first = bs.claim_next(self.state)
        rows = bs.read_rows(self.state)
        for row in rows:
            if row["key"] == first["key"]:
                row["claimed_at"] = "2000-01-01T00:00:00"
        bs.write_rows(rows, self.state)
        self.assertEqual(bs.summarize(self.state)["stale_claims"], 1)


class TestRobustness(BatchCase):
    def test_missing_state_file_is_an_empty_queue(self):
        self.assertEqual(bs.read_rows(os.path.join(self.tmp, "nope.tsv")), [])

    def test_claim_on_empty_queue_returns_none(self):
        self.assertIsNone(bs.claim_next(self.state))

    def test_missing_seen_file_exits(self):
        bs.SEEN = os.path.join(self.tmp, "absent.json")
        with self.assertRaises(SystemExit):
            bs.init(path=self.state)

    def test_seen_without_seen_key_is_empty(self):
        path = os.path.join(self.tmp, "seen_jobs.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"other": 1}, f)
        bs.SEEN = path
        self.assertEqual(bs.init(path=self.state)["added"], 0)

    def test_non_dict_entries_skipped(self):
        bs.SEEN = seen_file(self.tmp, {"a": "nope", "k1": entry()})
        self.assertEqual(bs.init(path=self.state)["added"], 1)

    def test_status_on_empty_queue_is_actionable(self):
        text = bs.format_status(bs.summarize(self.state))
        self.assertIn("init", text)


if __name__ == "__main__":
    unittest.main()