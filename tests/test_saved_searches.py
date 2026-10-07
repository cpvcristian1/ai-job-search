"""Tests for tools/saved_searches.py - saved searches CRUD.

Personal data lives in job_scraper/saved_searches.json (gitignored);
these pin the create/list/toggle/delete contract, validation, and
tolerance of a missing or corrupt state file.
"""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

from saved_searches import (
    SAVED_FILE,
    delete_search,
    list_searches,
    save_search,
    set_enabled,
    update_last_run,
)


class SavedSearchesCase(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def base(self):
        return str(self.tmp)

    def test_save_and_list_roundtrip(self):
        created = save_search(self.base(), "AI Engineer", "ai engineer remote")
        listed = list_searches(self.base())
        self.assertEqual(len(listed), 1)
        row = listed[0]
        self.assertEqual(row["id"], created["id"])
        self.assertEqual(row["name"], "AI Engineer")
        self.assertEqual(row["query"], "ai engineer remote")
        self.assertTrue(row["enabled"])
        self.assertIsNone(row["last_run"])
        self.assertTrue(row["created"])

    def test_save_rejects_empty_and_duplicate(self):
        save_search(self.base(), "AI", "ai")
        with self.assertRaises(ValueError):
            save_search(self.base(), "", "x")
        with self.assertRaises(ValueError):
            save_search(self.base(), "  ", "x")
        with self.assertRaises(ValueError):
            save_search(self.base(), "AI", "other query")
        self.assertEqual(len(list_searches(self.base())), 1)

    def test_delete_and_toggle(self):
        s = save_search(self.base(), "Data", "data engineer")
        self.assertTrue(set_enabled(self.base(), s["id"], False))
        self.assertFalse(list_searches(self.base())[0]["enabled"])
        self.assertTrue(delete_search(self.base(), s["id"]))
        self.assertEqual(list_searches(self.base()), [])
        self.assertFalse(delete_search(self.base(), "nope"))

    def test_toggle_missing_returns_false(self):
        self.assertFalse(set_enabled(self.base(), "nope", True))

    def test_list_tolerates_missing_and_corrupt(self):
        self.assertEqual(list_searches(self.base()), [])
        corrupt = self.tmp / SAVED_FILE
        corrupt.parent.mkdir(parents=True, exist_ok=True)
        corrupt.write_text("{nope", encoding="utf-8")
        self.assertEqual(list_searches(self.base()), [])

    def test_update_last_run(self):
        s = save_search(self.base(), "Q", "query")
        update_last_run(self.base(), s["id"], "2026-10-07")
        self.assertEqual(list_searches(self.base())[0]["last_run"],
                         "2026-10-07")

    def test_ids_unique(self):
        a = save_search(self.base(), "One", "q1")
        b = save_search(self.base(), "Two", "q2")
        self.assertNotEqual(a["id"], b["id"])

    def test_writes_are_atomic_no_tmp_left(self):
        """Torn writes must not wipe state: writers go through tmp+replace."""
        save_search(self.base(), "A", "q")
        leftover = self.tmp / "job_scraper" / "saved_searches.json.tmp"
        leftover.parent.mkdir(parents=True, exist_ok=True)
        leftover.write_text("garbage", encoding="utf-8")
        save_search(self.base(), "B", "q2")
        self.assertFalse(leftover.exists())
        self.assertEqual(len(list_searches(self.base())), 2)


if __name__ == "__main__":
    unittest.main()
