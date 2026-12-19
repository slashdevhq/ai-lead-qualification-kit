"""Hand-worked tests for confusion matrix, mistake lists, cost math, and skipped-check honesty."""
from __future__ import annotations

import math
import unittest
from pathlib import Path

from kit.adapter import ScorerAdapter
from kit.loader import DataError, LoadedLeads
from kit.metrics import CostConfig, evaluate_scorer
from kit.report import format_report


def _make_lead(lead_id: str, human_label: str, company: str = "Acme Co", opted_out: bool = False) -> dict:
    return {
        "lead_id": lead_id,
        "submitted_at": "2026-11-01T10:00:00-05:00",
        "full_name": f"Person {lead_id}",
        "email": f"user.{lead_id.lower()}@acme.example.com",
        "phone": "+1-555-0101",
        "company": company,
        "role": "Ops Lead",
        "team_size": 25,
        "budget_usd": 20000,
        "timeline": "immediate",
        "source": "website_form",
        "opted_out": opted_out,
        "message": f"Hi, I am Person {lead_id}. Looking for scheduling tools.",
        "human_label": human_label,
        "human_reason": f"Human marked {human_label}",
        "case_tag": "test",
        "company_lead_count": 1,
    }


class TestMetricsAndCosts(unittest.TestCase):
    def test_hand_worked_ten_lead_matrix_and_cost_sum(self) -> None:
        # 10 leads with every outcome represented:
        # L1: good_fit     -> good_fit     (match)
        # L2: good_fit     -> not_a_fit    (rejected good #1)
        # L3: good_fit     -> not_a_fit    (rejected good #2)
        # L4: good_fit     -> needs_person (extra hand-over #1)
        # L5: not_a_fit    -> not_a_fit    (match)
        # L6: not_a_fit    -> good_fit     (bad let through #1)
        # L7: not_a_fit    -> needs_person (extra hand-over #2)
        # L8: needs_person -> needs_person (match)
        # L9: needs_person -> not_a_fit    (dropped needs_person #1)
        # L10: needs_person -> good_fit    (bypassed needs_person #1)
        pairs = [
            ("L1", "good_fit", "good_fit"),
            ("L2", "good_fit", "not_a_fit"),
            ("L3", "good_fit", "not_a_fit"),
            ("L4", "good_fit", "needs_person"),
            ("L5", "not_a_fit", "not_a_fit"),
            ("L6", "not_a_fit", "good_fit"),
            ("L7", "not_a_fit", "needs_person"),
            ("L8", "needs_person", "needs_person"),
            ("L9", "needs_person", "not_a_fit"),
            ("L10", "needs_person", "good_fit"),
        ]
        leads = [_make_lead(lid, human) for lid, human, _ in pairs]
        decisions = {lid: pred for lid, _, pred in pairs}

        loaded = LoadedLeads(path=Path("synthetic.csv"), labeled=leads, skipped=[], total_rows=10)
        adapter = ScorerAdapter(
            name="synthetic",
            score_fn=lambda lead: {"decision": decisions[lead["lead_id"]], "reason": "test"},
        )
        costs = CostConfig(
            missed_good_cost=2000.0,
            bad_let_through_cost=80.0,
            dropped_review_cost=400.0,
            bypassed_review_cost=120.0,
            extra_review_cost=25.0,
            is_default=False,
        )

        res = evaluate_scorer(loaded, adapter, costs)

        # Hand-checked counts:
        # Exact matches: L1 + L5 + L8 = 3 / 10 = 30.0%
        # Scorer hand-overs: L4 + L7 + L8 = 3 / 10 = 30.0%
        # Human hand-overs: L8 + L9 + L10 = 3 / 10 = 30.0%
        self.assertEqual(res.scored_count, 10)
        self.assertEqual(res.exact_match_count, 3)
        self.assertAlmostEqual(res.exact_match_pct, 30.0)
        self.assertEqual(res.scorer_handover_count, 3)
        self.assertAlmostEqual(res.scorer_handover_pct, 30.0)
        self.assertEqual(res.human_handover_count, 3)
        self.assertAlmostEqual(res.human_handover_pct, 30.0)

        self.assertEqual([c.lead_id for c in res.rejected_good], ["L2", "L3"])
        self.assertEqual([c.lead_id for c in res.bad_let_through], ["L6"])
        self.assertEqual([c.lead_id for c in res.dropped_needs_person], ["L9"])
        self.assertEqual([c.lead_id for c in res.bypassed_needs_person], ["L10"])
        self.assertEqual([c.lead_id for c in res.extra_handovers], ["L4", "L7"])

        # Hand-checked cost sum:
        # rejected good:      2 * 2000 = 4000
        # bad let through:    1 *   80 =   80
        # dropped review:     1 *  400 =  400
        # bypassed review:    1 *  120 =  120
        # extra hand-overs:   2 *   25 =   50
        # Total mistake cost: 4000 + 80 + 400 + 120 + 50 = 4650.00
        # Info-only all hand-overs review cost: 3 * 25 = 75.00
        assert res.cost_breakdown is not None
        self.assertAlmostEqual(res.cost_breakdown.rejected_good_total, 4000.0)
        self.assertAlmostEqual(res.cost_breakdown.bad_let_through_total, 80.0)
        self.assertAlmostEqual(res.cost_breakdown.dropped_review_total, 400.0)
        self.assertAlmostEqual(res.cost_breakdown.bypassed_review_total, 120.0)
        self.assertAlmostEqual(res.cost_breakdown.extra_review_total, 50.0)
        self.assertAlmostEqual(res.cost_breakdown.total_mistake_cost, 4650.0)
        self.assertAlmostEqual(res.cost_breakdown.all_handovers_review_cost, 75.0)

        # Report lists rejected good leads one by one BEFORE bad leads let through,
        # and says "couldn't check" for opt-outs because this fixture had 0 opt-out leads.
        report = format_report(res)
        pos_rejected = report.index("1. REJECTED GOOD LEADS")
        pos_bad = report.index("2. BAD LEADS LET THROUGH")
        self.assertLess(pos_rejected, pos_bad)
        self.assertIn("L2 | Acme Co", report)
        self.assertIn("L3 | Acme Co", report)
        self.assertIn("$4,650.00", report)
        self.assertIn("Couldn't check: no opt-out leads", report)

    def test_invalid_cost_values_are_rejected(self) -> None:
        with self.assertRaises(DataError):
            CostConfig(missed_good_cost=-1.0).validate()
        with self.assertRaises(DataError):
            CostConfig(bad_let_through_cost=math.nan).validate()
        with self.assertRaises(DataError):
            CostConfig(extra_review_cost=math.inf).validate()

    def test_scorer_errors_are_never_hidden_or_counted_as_pass(self) -> None:
        leads = [_make_lead("L1", "good_fit"), _make_lead("L2", "not_a_fit")]
        loaded = LoadedLeads(path=Path("err.csv"), labeled=leads, skipped=[], total_rows=2)

        def flaky(lead: dict) -> dict:
            if lead["lead_id"] == "L2":
                raise RuntimeError("model timeout")
            return {"decision": "good_fit", "reason": "ok"}

        res = evaluate_scorer(loaded, ScorerAdapter(name="flaky", score_fn=flaky))
        self.assertEqual(res.scored_count, 1)
        self.assertEqual(len(res.scorer_errors), 1)
        self.assertEqual(res.scorer_errors[0][0], "L2")
        report = format_report(res)
        self.assertIn("SCORER ERRORS (couldn't check): 1 lead(s)", report)
        self.assertIn("exclude 1 lead(s)", report)

    def test_all_scorer_errors_reports_could_not_check_never_zero_percent(self) -> None:
        leads = [_make_lead("L1", "good_fit")]
        loaded = LoadedLeads(path=Path("err.csv"), labeled=leads, skipped=[], total_rows=1)

        def broken(_lead: dict) -> dict:
            return {"decision": "maybe", "reason": "invalid label"}

        res = evaluate_scorer(loaded, ScorerAdapter(name="broken", score_fn=broken))
        self.assertEqual(res.scored_count, 0)
        self.assertIsNone(res.exact_match_pct)
        self.assertIsNone(res.scorer_handover_pct)
        report = format_report(res)
        self.assertIn("Couldn't check: no leads were successfully scored.", report)
        self.assertNotIn("0.0%", report)


if __name__ == "__main__":
    unittest.main()
