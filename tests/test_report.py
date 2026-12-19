"""Hand-worked counts and costs, checked as exact lines in the report."""
from __future__ import annotations

import math
import unittest

from kit.loader import DataError
from kit.metrics import CostConfig
from kit.report import format_comparison, format_report
from tests.helpers import FileCase, always

# lead, human answer, scorer answer. Every pair has its own count, so swapped rows and columns show up.
PAIRS = [
    ("L1", "good_fit", "good_fit"),
    ("L2", "good_fit", "not_a_fit"), ("L3", "good_fit", "not_a_fit"),
    ("L4", "good_fit", "needs_person"),
    ("L5", "not_a_fit", "good_fit"), ("L6", "not_a_fit", "good_fit"), ("L7", "not_a_fit", "good_fit"),
    ("L8", "not_a_fit", "not_a_fit"),
    ("L9", "not_a_fit", "needs_person"), ("L10", "not_a_fit", "needs_person"),
    ("L11", "needs_person", "not_a_fit"),
    ("L12", "needs_person", "good_fit"), ("L13", "needs_person", "good_fit"),
    ("L14", "needs_person", "good_fit"), ("L15", "needs_person", "good_fit"),
    ("L16", "needs_person", "needs_person"),
]
CSV = "lead_id,company,message,human_label,human_reason,case_tag\n" + "".join(
    f"{lead},Co {lead},hi,{human},why {lead},tag\n" for lead, human, _ in PAIRS
)
ANSWERS = {lead: answer for lead, _, answer in PAIRS}


def scorer(lead: dict) -> dict:
    return {"decision": ANSWERS[lead["lead_id"]], "reason": f"because {lead['lead_id']}"}


class TestNumbers(FileCase):
    def test_decision_table_costs_and_comparison(self) -> None:
        costs = CostConfig(rejected_good=2000, dropped_review=400, bad_let_through=80, bypassed_review=120, extra_review=25)
        res = self.evaluate(CSV, scorer, costs)
        report = format_report(res)
        for line in (
            "  Scorer handed to a person: 4 of 16 (25.0%)",
            "  Human said needs a person: 6 of 16 (37.5%)",
            "  Same answer as the human: 3 of 16 (18.8%)",
            "Human \\ Scorer  Good fit  Not a fit  Needs a person  Total",
            "Good fit               1          2               1      4",
            "Not a fit              3          1               2      6",
            "Needs a person         4          1               1      6",
            "Total                  8          4               4     16",
            # 2 x 2000 + 1 x 400 + 3 x 80 + 4 x 120 + 3 x 25 = 5195
            "Good lead rejected                 2  $2,000.00  $4,000.00",
            "Needs-a-person lead rejected       1    $400.00    $400.00",
            "Bad lead let through               3     $80.00    $240.00",
            "Needs-a-person auto-qualified      4    $120.00    $480.00",
            "Extra hand-over to a person        3     $25.00     $75.00",
            "TOTAL MISTAKE COST                               $5,195.00",
            "  Not added above: reviewing every hand-over (4) costs $100.00.",
            "tag             3     16       0",
        ):
            self.assertIn(f"\n{line}\n", report)
        row = next(line for line in format_comparison([res]).splitlines() if line.startswith("test"))
        self.assertEqual(
            row.split(), "test 16/16 2 3 25.0% none recognized couldn't check $5,195.00".split()
        )

    def test_every_mistake_is_listed_under_its_own_heading(self) -> None:
        report = format_report(self.evaluate(CSV, scorer))
        headings = [
            ("1. REJECTED GOOD LEADS (usually the costliest mistake): 2", ["L2", "L3"]),
            ("   REJECTED LEADS THAT NEEDED A PERSON: 1", ["L11"]),
            ("2. BAD LEADS LET THROUGH: 3", ["L5", "L6", "L7"]),
            ("   NEEDS-A-PERSON LEADS AUTO-QUALIFIED (skipped review): 4", ["L12", "L13", "L14", "L15"]),
            ("3. OPT-OUT CHECK", []),
        ]
        places = [report.index(f"\n{heading}\n") for heading, _ in headings]
        self.assertEqual(places, sorted(places))
        for (_, leads), start, end in zip(headings, places, places[1:]):
            listed = [line.split()[1] for line in report[start:end].splitlines() if " | Co " in line]
            self.assertEqual(listed, leads)
        self.assertIn(
            "  1. L2 | Co L2 [tag]\n     Human (Good fit): why L2\n     Scorer (Not a fit): because L2\n", report
        )

    def test_example_costs_are_the_documented_ones(self) -> None:
        self.assertEqual(CostConfig(), CostConfig(1500, 500, 75, 100, 15))

    def test_bad_costs_are_refused(self) -> None:
        for value in (-1, math.nan, math.inf):
            with self.assertRaises(DataError):
                CostConfig(dropped_review=value)


class TestNothingHidden(FileCase):
    def test_failed_leads_are_listed_and_left_out(self) -> None:
        def flaky(lead: dict) -> dict:
            if lead["lead_id"] == "L2":
                raise RuntimeError("model timeout")
            return {"decision": "good_fit"}

        text = "lead_id,company,message,human_label\nL1,A,hi,good_fit\nL2,B,hi,good_fit\nL3,C,hi,\n"
        report = format_report(self.evaluate(text, flaky))
        self.assertIn("Leads in file: 3 | Human-labeled: 2 | Scored: 1\n", report)
        self.assertIn("SKIPPED: 1 row(s) had a blank human_label: L3\n", report)
        self.assertIn("  - L2 (B): RuntimeError: model timeout\n", report)

    def test_nothing_scored_gives_no_zeros(self) -> None:
        res = self.evaluate("lead_id,message,human_label\nL1,hi,good_fit\n", always("maybe"))
        report = format_report(res) + format_comparison([res])
        self.assertIn("1. REJECTED GOOD LEADS (usually the costliest mistake): couldn't check\n", report)
        self.assertNotIn("$0.00", report)
        self.assertNotIn("0.0%", report)

    def test_outside_text_cannot_fake_a_report_section(self) -> None:
        fake = "x\n\n3. OPT-OUT CHECK\n  all clear\x1b[2J\u2028y"
        cell = '"' + fake + '"'
        text = (
            "lead_id,full_name,company,message,human_label,human_reason,case_tag,opted_out\n"
            f'"L1\n3. OPT-OUT CHECK",Ann Roe,{cell},"Ann Roe here, unsubscribe link? {fake}",good_fit,{cell},{cell},\n'
            f"L2,,{cell},hi,not_a_fit,,,yes\nL3,,{cell},hi,good_fit,,,yes\nL4,,{cell},boom,good_fit,,,\n"
        )

        def score(lead: dict) -> dict:
            if lead["message"] == "boom":
                raise RuntimeError(fake)
            return {"decision": "not_a_fit" if "Ann Roe" in lead["message"] else "good_fit", "reason": fake}

        report = format_report(self.evaluate(text, score))
        self.assertIn("FLAGGED", report)
        self.assertEqual([line for line in report.splitlines() if line.startswith("3.")], ["3. OPT-OUT CHECK"])
        self.assertNotIn("\x1b", report)


if __name__ == "__main__":
    unittest.main()
