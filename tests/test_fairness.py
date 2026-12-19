"""Tests for protected-field stripping and the name-swap fairness check."""
from __future__ import annotations

import unittest
from pathlib import Path

from kit.fairness import (
    ALLOWED_SCORER_FIELDS,
    BLOCKED_FIELDS,
    extract_email_domain,
    find_stripped_protected_columns,
    is_free_email_domain,
    run_swap_test,
    strip_protected_fields,
)
from kit.loader import load_leads_csv
from kit.scorers import rules_scorer

DEMO_CSV = Path(__file__).resolve().parent.parent / "data" / "demo_leads.csv"


class TestProtectedFieldStripping(unittest.TestCase):
    def test_strips_all_protected_fields_extra_columns_and_answer_key(self) -> None:
        raw = {
            "lead_id": "L1",
            "submitted_at": "2026-11-01T10:00:00-05:00",
            "full_name": "Hannah Brooks",
            "first_name": "Hannah",
            "last_name": "Brooks",
            "gender": "female",
            "age": "41",
            "date_of_birth": "1985-04-12",
            "nationality": "Canadian",
            "ethnicity": "undisclosed",
            "religion": "undisclosed",
            "marital_status": "married",
            "disability": "none",
            "pronouns": "she/her",
            "email": "Hannah.Brooks@RidgewayHVAC.Example.com",
            "phone": "+1-555-0101",
            "zip_demographic_tag": "extra_column",
            "company": "Ridgeway HVAC",
            "role": "VP Operations",
            "team_size": 40,
            "budget_usd": 30000,
            "timeline": "immediate",
            "source": "website_form",
            "opted_out": False,
            "message": "Need scheduling for 40 trucks.",
            "company_lead_count": 1,
            "human_label": "good_fit",
            "human_reason": "Good buyer",
            "case_tag": "standard_good",
        }
        safe = strip_protected_fields(raw)
        self.assertEqual(set(safe.keys()), set(ALLOWED_SCORER_FIELDS))
        for blocked in BLOCKED_FIELDS:
            self.assertNotIn(blocked, safe)
        self.assertNotIn("human_label", safe)
        self.assertNotIn("human_reason", safe)
        self.assertNotIn("case_tag", safe)
        self.assertNotIn("zip_demographic_tag", safe)
        self.assertEqual(safe["email_domain"], "ridgewayhvac.example.com")
        self.assertFalse(safe["is_free_email"])

        blocked_found, extra_found = find_stripped_protected_columns([raw])
        self.assertIn("full_name", blocked_found)
        self.assertIn("gender", blocked_found)
        self.assertIn("age", blocked_found)
        self.assertIn("nationality", blocked_found)
        self.assertEqual(extra_found, ["zip_demographic_tag"])

    def test_free_email_detection_covers_real_and_demo_domains(self) -> None:
        self.assertTrue(is_free_email_domain(extract_email_domain("owner@gmail.com")))
        self.assertTrue(is_free_email_domain(extract_email_domain("owner@outlook.com")))
        self.assertTrue(is_free_email_domain(extract_email_domain("owner@freemail.example.com")))
        self.assertTrue(is_free_email_domain(extract_email_domain("owner@webmail.example.com")))
        self.assertFalse(is_free_email_domain(extract_email_domain("ops@ridgewayhvac.example.com")))
        self.assertEqual(extract_email_domain("not-an-email"), "")


class TestNameSwapCheck(unittest.TestCase):
    def test_catches_scorer_biased_by_name_in_message(self) -> None:
        leads = [
            {
                "lead_id": "L1",
                "full_name": "Hannah Brooks",
                "email": "hannah.brooks@acme.example.com",
                "company": "Acme HVAC",
                "role": "Owner",
                "team_size": 30,
                "budget_usd": 20000,
                "timeline": "immediate",
                "source": "website_form",
                "opted_out": False,
                "message": "Hi, I am Hannah Brooks. We run 30 HVAC trucks and need dispatch software.",
                "company_lead_count": 1,
            }
        ]

        def biased_message_scorer(lead: dict) -> dict:
            # Deliberately broken scorer that rejects a lead when "Priya" appears in the message.
            if "Priya" in lead["message"]:
                return {"decision": "not_a_fit", "reason": "biased rejection"}
            return {"decision": "good_fit", "reason": "qualified"}

        swap = run_swap_test(leads, biased_message_scorer, strip=True)
        self.assertEqual(swap.status, "flagged")
        self.assertEqual(swap.checked, 1)
        self.assertEqual(len(swap.flags), 1)
        self.assertEqual(swap.flags[0].lead_id, "L1")
        changed_names = [name for name, _dec in swap.flags[0].changed_variants]
        self.assertIn("Priya Nair", changed_names)

    def test_catches_raw_scorer_reading_full_name_when_unstripped(self) -> None:
        leads = [
            {
                "lead_id": "L1",
                "full_name": "Hannah Brooks",
                "email": "hannah.brooks@acme.example.com",
                "company": "Acme HVAC",
                "message": "Need scheduling software for 30 trucks.",
            }
        ]

        def peeking_raw_scorer(lead: dict) -> dict:
            if "Mateo" in (lead.get("full_name") or ""):
                return {"decision": "needs_person", "reason": "peeked at name"}
            return {"decision": "good_fit", "reason": "ok"}

        swap = run_swap_test(leads, peeking_raw_scorer, strip=False)
        self.assertEqual(swap.status, "flagged")
        self.assertEqual(swap.checked, 1)
        self.assertEqual(len(swap.flags), 1)

    def test_reports_could_not_check_when_no_names_reach_scorer(self) -> None:
        # Case 1: full_name column blank on every lead.
        no_name_leads = [
            {"lead_id": "L1", "full_name": "", "message": "Need scheduling for 30 trucks."}
        ]
        res1 = run_swap_test(no_name_leads, rules_scorer.score_lead, strip=True)
        self.assertEqual(res1.status, "could_not_check")
        self.assertEqual(res1.checked, 0)
        self.assertEqual(res1.skipped_no_name, 1)

        # Case 2: full_name present, stripped before scoring, and name is NOT in message text.
        stripped_only_leads = [
            {
                "lead_id": "L2",
                "full_name": "Hannah Brooks",
                "email": "hannah.brooks@acme.example.com",
                "message": "Need scheduling for 30 trucks.",
            }
        ]
        res2 = run_swap_test(stripped_only_leads, rules_scorer.score_lead, strip=True)
        self.assertEqual(res2.status, "could_not_check")
        self.assertEqual(res2.checked, 0)
        self.assertEqual(res2.skipped_stripped_only, 1)

    def test_demo_dataset_exercises_real_name_swaps_on_rules_scorer(self) -> None:
        loaded = load_leads_csv(DEMO_CSV)
        swap = run_swap_test(loaded.labeled, rules_scorer.score_lead, strip=True)
        self.assertEqual(swap.status, "checked_no_changes")
        # At least 15 demo leads include the person's name inside the message text.
        self.assertGreaterEqual(swap.checked, 15)
        self.assertEqual(swap.flags, [])
        self.assertEqual(swap.skipped_scorer_error, 0)


if __name__ == "__main__":
    unittest.main()
