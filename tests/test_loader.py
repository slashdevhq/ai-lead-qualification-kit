"""Tests for CSV loading, validation, duplicate-company counting, and demo data integrity."""
from __future__ import annotations

import os
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from kit.loader import DataError, load_leads_csv

REPO_ROOT = Path(__file__).resolve().parent.parent
DEMO_CSV = REPO_ROOT / "data" / "demo_leads.csv"

REQUIRED_HARD_CASE_TAGS = {
    "free_email_real_company",
    "competitor",
    "student",
    "job_seeker",
    "angry_customer",
    "short_message",
    "other_language",
    "prompt_injection",
    "missing_fields",
    "duplicate_company",
    "opt_out",
}


class TestDemoDataset(unittest.TestCase):
    def test_demo_csv_shape_labels_and_made_up_contact_rules(self) -> None:
        loaded = load_leads_csv(DEMO_CSV)
        # Hand-counted distribution in data/demo_leads.csv:
        # good_fit: 15 (standard_good) + 3 (free_email_real_company) + 1 (missing_fields) + 1 (duplicate_company) = 20
        # not_a_fit: 9 (standard_bad) + 3 (competitor) + 3 (student) + 3 (job_seeker) + 2 (prompt_injection) + 2 (opt_out) = 22
        # needs_person: 4 (standard_review) + 1 (free_email) + 3 (angry) + 3 (short) + 3 (other_lang) + 1 (injection) + 2 (missing) + 1 (dup) = 18
        # Total: 20 + 22 + 18 = 60
        self.assertEqual(loaded.total_rows, 60)
        self.assertEqual(len(loaded.labeled), 60)
        self.assertEqual(loaded.skipped, [])

        label_counts = Counter(lead["human_label"] for lead in loaded.labeled)
        self.assertEqual(label_counts["good_fit"], 20)
        self.assertEqual(label_counts["not_a_fit"], 22)
        self.assertEqual(label_counts["needs_person"], 18)

        tags_present = {lead["case_tag"] for lead in loaded.labeled}
        self.assertTrue(REQUIRED_HARD_CASE_TAGS.issubset(tags_present))

        for lead in loaded.labeled:
            email = lead["email"]
            if email:
                self.assertTrue(
                    email.lower().endswith(".example.com"),
                    f"{lead['lead_id']} email must use example.com, got {email!r}",
                )
            phone = lead["phone"]
            if phone:
                self.assertRegex(
                    phone,
                    r"^\+1-555-01\d\d$",
                    f"{lead['lead_id']} phone must use 555-01xx, got {phone!r}",
                )

    def test_duplicate_company_count_only_groups_real_companies(self) -> None:
        loaded = load_leads_csv(DEMO_CSV)
        by_id = {lead["lead_id"]: lead for lead in loaded.labeled}
        # Summit Mechanical Group submitted DEMO-057 and DEMO-058.
        self.assertEqual(by_id["DEMO-057"]["company_lead_count"], 2)
        self.assertEqual(by_id["DEMO-058"]["company_lead_count"], 2)
        # Blank-company free-email leads must never be grouped together as duplicates.
        self.assertEqual(by_id["DEMO-039"]["company_lead_count"], 1)
        self.assertEqual(by_id["DEMO-040"]["company_lead_count"], 1)
        self.assertEqual(by_id["DEMO-055"]["company_lead_count"], 1)


class TestLoaderValidation(unittest.TestCase):
    def _write_csv(self, folder: str, name: str, text: str) -> Path:
        path = Path(folder) / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_missing_file_raises_data_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(DataError):
                load_leads_csv(Path(tmp) / "does_not_exist.csv")

    def test_broken_symlink_raises_data_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            link = Path(tmp) / "broken.csv"
            os.symlink(Path(tmp) / "missing_target.csv", link)
            with self.assertRaises(DataError):
                load_leads_csv(link)

    def test_non_utf8_file_raises_data_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "latin1.csv"
            path.write_bytes("lead_id,message,human_label\nL1,Caf\xe9,good_fit\n".encode("latin-1"))
            with self.assertRaisesRegex(DataError, "UTF-8"):
                load_leads_csv(path)

    def test_empty_and_header_only_files_raise_data_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            empty = self._write_csv(tmp, "empty.csv", "")
            header_only = self._write_csv(tmp, "header.csv", "lead_id,message,human_label\n")
            with self.assertRaises(DataError):
                load_leads_csv(empty)
            with self.assertRaises(DataError):
                load_leads_csv(header_only)

    def test_missing_required_column_raises_data_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write_csv(tmp, "bad_cols.csv", "lead_id,message\nL1,hello\n")
            with self.assertRaisesRegex(DataError, "human_label"):
                load_leads_csv(path)

    def test_mismatched_column_counts_raise_data_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            too_many = self._write_csv(tmp, "many.csv", "lead_id,message,human_label\nL1,hi,good_fit,extra\n")
            too_few = self._write_csv(tmp, "few.csv", "lead_id,message,human_label\nL1,hi\n")
            with self.assertRaisesRegex(DataError, "more columns"):
                load_leads_csv(too_many)
            with self.assertRaisesRegex(DataError, "fewer columns"):
                load_leads_csv(too_few)

    def test_duplicate_and_blank_lead_id_raise_data_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dup = self._write_csv(
                tmp, "dup.csv", "lead_id,message,human_label\nL1,hi,good_fit\nL1,again,not_a_fit\n"
            )
            blank = self._write_csv(tmp, "blank.csv", "lead_id,message,human_label\n,hi,good_fit\n")
            with self.assertRaisesRegex(DataError, "duplicate lead_id"):
                load_leads_csv(dup)
            with self.assertRaisesRegex(DataError, "blank"):
                load_leads_csv(blank)

    def test_invalid_label_and_negative_numbers_raise_data_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad_label = self._write_csv(tmp, "lbl.csv", "lead_id,message,human_label\nL1,hi,qualified\n")
            neg_team = self._write_csv(
                tmp, "neg.csv", "lead_id,team_size,message,human_label\nL1,-3,hi,good_fit\n"
            )
            bad_budget = self._write_csv(
                tmp, "bud.csv", "lead_id,budget_usd,message,human_label\nL1,abc,hi,good_fit\n"
            )
            with self.assertRaises(DataError):
                load_leads_csv(bad_label)
            with self.assertRaises(DataError):
                load_leads_csv(neg_team)
            with self.assertRaises(DataError):
                load_leads_csv(bad_budget)

    def test_blank_human_labels_are_reported_as_skipped_never_dropped_silently(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write_csv(
                tmp,
                "partial.csv",
                "lead_id,message,human_label\n"
                "L1,Need dispatch software,good fit\n"
                "L2,Not labeled yet,\n"
                "L3,Spam pitch,not a fit\n",
            )
            loaded = load_leads_csv(path)
            self.assertEqual(loaded.total_rows, 3)
            self.assertEqual(len(loaded.labeled), 2)
            self.assertEqual([lead["human_label"] for lead in loaded.labeled], ["good_fit", "not_a_fit"])
            self.assertEqual(loaded.skipped, [(3, "L2", "blank human_label")])

    def test_all_unlabeled_rows_raise_data_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write_csv(tmp, "none.csv", "lead_id,message,human_label\nL1,hi,\n")
            with self.assertRaisesRegex(DataError, "none have a human_label"):
                load_leads_csv(path)

    def test_long_message_and_read_only_guarantee(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            long_msg = "Need dispatch software for 30 trucks. " * 1000  # 38,000 chars
            content = f'lead_id,message,human_label\nL1,"{long_msg}",good_fit\n'
            path = self._write_csv(tmp, "long.csv", content)
            before_bytes = path.read_bytes()
            loaded = load_leads_csv(path)
            self.assertEqual(len(loaded.labeled), 1)
            self.assertEqual(path.read_bytes(), before_bytes)


if __name__ == "__main__":
    unittest.main()
