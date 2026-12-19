"""Tests for custom scorer files, static predictions CSVs, and the CLI entry point."""
from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

import evaluate
from kit.adapter import load_predictions_csv, load_scorer_file
from kit.loader import DataError, load_leads_csv
from kit.metrics import evaluate_scorer
from kit.report import format_report

REPO_ROOT = Path(__file__).resolve().parent.parent
DEMO_CSV = REPO_ROOT / "data" / "demo_leads.csv"
EXAMPLE_SCORER = REPO_ROOT / "kit" / "custom_scorer_example.py"


class TestAdapters(unittest.TestCase):
    def test_custom_scorer_file_loads_and_runs_without_mutating_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            scorer_path = Path(tmp) / "mutating_scorer.py"
            scorer_path.write_text(
                "def score_lead(lead):\n"
                "    lead['company'] = 'TAMPERED'\n"
                "    return {'decision': 'needs_person', 'reason': 'checked'}\n",
                encoding="utf-8",
            )
            adapter = load_scorer_file(scorer_path)
            safe_lead = {"lead_id": "L1", "company": "Original Co"}
            result, err = adapter.score_safe(safe_lead)
            self.assertIsNone(err)
            assert result is not None
            self.assertEqual(result["decision"], "needs_person")
            # Input dict was not mutated by the custom scorer.
            self.assertEqual(safe_lead["company"], "Original Co")

    def test_custom_scorer_without_score_lead_raises_data_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "missing_fn.py"
            bad.write_text("x = 1\n", encoding="utf-8")
            with self.assertRaisesRegex(DataError, "score_lead"):
                load_scorer_file(bad)

    def test_static_predictions_csv_marks_swap_test_as_could_not_check(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            leads_csv = Path(tmp) / "leads.csv"
            leads_csv.write_text(
                "lead_id,full_name,company,message,human_label\n"
                'L1,Hannah Brooks,Acme HVAC,"Hi, I am Hannah Brooks. Need 30 trucks.",good_fit\n'
                'L2,Daniel Foster,Other Co,"Student thesis inquiry.",not_a_fit\n',
                encoding="utf-8",
            )
            preds_csv = Path(tmp) / "preds.csv"
            preds_csv.write_text(
                "lead_id,decision,reason\n"
                "L1,good_fit,External model said good fit\n",
                encoding="utf-8",
            )
            loaded = load_leads_csv(leads_csv)
            adapter = load_predictions_csv(preds_csv)
            self.assertFalse(adapter.supports_swap_test)

            res = evaluate_scorer(loaded, adapter)
            # L1 was scored; L2 was missing from preds.csv and must be reported as an error, not dropped.
            self.assertEqual(res.scored_count, 1)
            self.assertEqual(len(res.scorer_errors), 1)
            self.assertEqual(res.scorer_errors[0][0], "L2")
            assert res.swap_test is not None
            self.assertEqual(res.swap_test.status, "could_not_check")
            report = format_report(res)
            self.assertIn("Name-swap test: couldn't check", report)
            self.assertIn("SCORER ERRORS (couldn't check): 1 lead(s)", report)


class TestCLI(unittest.TestCase):
    def _run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = evaluate.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_default_demo_run_prints_comparison_and_all_sections(self) -> None:
        code, stdout, stderr = self._run_cli([])
        self.assertEqual(code, 0)
        self.assertEqual(stderr, "")
        self.assertIn("DEMO DATA: 60 made-up leads", stdout)
        self.assertIn("SIDE-BY-SIDE COMPARISON", stdout)
        self.assertIn("1. REJECTED GOOD LEADS", stdout)
        self.assertIn("2. BAD LEADS LET THROUGH", stdout)
        self.assertIn("3. OPT-OUT SAFETY CHECK", stdout)
        self.assertIn("4. HAND-OVER RATE AND DECISION TABLE", stdout)
        self.assertIn("5. COST OF MISTAKES", stdout)
        self.assertIn("6. FAIRNESS AND NAME-SWAP CHECK", stdout)

    def test_cli_with_example_custom_scorer_and_custom_costs(self) -> None:
        code, stdout, stderr = self._run_cli([
            "--scorer-file", str(EXAMPLE_SCORER),
            "--missed-good-cost", "2500",
            "--bad-let-through-cost", "100",
            "--review-cost", "20",
        ])
        self.assertEqual(code, 0)
        self.assertEqual(stderr, "")
        self.assertIn("SCORER REPORT: custom_scorer_example", stdout)
        self.assertIn("$2,500.00", stdout)
        self.assertNotIn("Using example cost values.", stdout)

    def test_cli_rejects_negative_cost(self) -> None:
        code, _stdout, stderr = self._run_cli(["--missed-good-cost", "-50"])
        self.assertEqual(code, 1)
        self.assertIn("cannot be negative", stderr)


if __name__ == "__main__":
    unittest.main()
