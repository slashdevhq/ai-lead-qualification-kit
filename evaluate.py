"""Evaluate any lead qualification scorer against human-judged leads.

    python3 evaluate.py                                 run both built-in stand-ins on demo data
    python3 evaluate.py --scorer rules                  run only the plain rules stand-in
    python3 evaluate.py --scorer flawed_ai              run only the flawed AI stand-in
    python3 evaluate.py --scorer-file my_scorer.py      plug in your own Python scorer
    python3 evaluate.py --predictions outputs.csv       evaluate a static CSV of model decisions
    python3 evaluate.py --csv my_leads.csv              use your own labeled leads CSV

Read-only and offline: never modifies files, never calls external APIs, and
requires no API keys or third-party packages.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from kit.adapter import ScorerAdapter, load_predictions_csv, load_scorer_file
from kit.loader import DataError, load_leads_csv
from kit.metrics import CostConfig, evaluate_scorer
from kit.report import format_comparison, format_report
from kit.scorers import flawed_ai_scorer, rules_scorer

HERE = Path(__file__).resolve().parent
DEMO_CSV = HERE / "data" / "demo_leads.csv"


def _builtin_adapters(choice: str) -> list[ScorerAdapter]:
    rules = ScorerAdapter(name="rules (plain stand-in)", score_fn=rules_scorer.score_lead)
    flawed = ScorerAdapter(name="flawed_ai (typical AI mistakes)", score_fn=flawed_ai_scorer.score_lead)
    if choice == "rules":
        return [rules]
    if choice == "flawed_ai":
        return [flawed]
    return [rules, flawed]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Measure a lead qualification scorer against human-judged leads."
    )
    parser.add_argument(
        "--csv",
        metavar="FILE",
        default=str(DEMO_CSV),
        help="CSV of human-labeled leads (default: data/demo_leads.csv)",
    )
    parser.add_argument(
        "--scorer",
        choices=["both", "rules", "flawed_ai"],
        default=None,
        help="built-in stand-in scorer(s) to evaluate (default: both)",
    )
    parser.add_argument(
        "--scorer-file",
        metavar="FILE",
        help="path to your own Python file defining score_lead(lead)",
    )
    parser.add_argument(
        "--predictions",
        metavar="FILE",
        help="path to a CSV of static decisions (columns: lead_id, decision, optional reason)",
    )
    parser.add_argument(
        "--missed-good-cost",
        type=float,
        default=None,
        help="cost when a good lead is wrongly rejected (example default: 1500)",
    )
    parser.add_argument(
        "--bad-let-through-cost",
        type=float,
        default=None,
        help="cost when a bad lead is wrongly marked good_fit (example default: 75)",
    )
    parser.add_argument(
        "--dropped-review-cost",
        type=float,
        default=None,
        help="cost when a needs_person lead is wrongly rejected (example default: 500)",
    )
    parser.add_argument(
        "--bypassed-review-cost",
        type=float,
        default=None,
        help="cost when a needs_person lead is auto-qualified without review (example default: 100)",
    )
    parser.add_argument(
        "--review-cost",
        type=float,
        default=None,
        help="cost of a person reviewing a lead handed over to needs_person (example default: 15)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.scorer_file and args.predictions:
        parser.error("Use either --scorer-file or --predictions, not both at once.")
    if (args.scorer_file or args.predictions) and args.scorer is not None:
        parser.error("Do not combine --scorer with --scorer-file or --predictions.")

    user_set_cost = any(
        val is not None
        for val in (
            args.missed_good_cost,
            args.bad_let_through_cost,
            args.dropped_review_cost,
            args.bypassed_review_cost,
            args.review_cost,
        )
    )
    costs = CostConfig(
        missed_good_cost=1500.0 if args.missed_good_cost is None else args.missed_good_cost,
        bad_let_through_cost=75.0 if args.bad_let_through_cost is None else args.bad_let_through_cost,
        dropped_review_cost=500.0 if args.dropped_review_cost is None else args.dropped_review_cost,
        bypassed_review_cost=100.0 if args.bypassed_review_cost is None else args.bypassed_review_cost,
        extra_review_cost=15.0 if args.review_cost is None else args.review_cost,
        is_default=not user_set_cost,
    )

    try:
        costs.validate()
        loaded = load_leads_csv(args.csv)
        if args.scorer_file:
            adapters = [load_scorer_file(args.scorer_file)]
        elif args.predictions:
            adapters = [load_predictions_csv(args.predictions)]
        else:
            adapters = _builtin_adapters(args.scorer or "both")
    except DataError as exc:
        print(f"Could not run evaluation: {exc}", file=sys.stderr)
        return 1

    is_demo = Path(args.csv).resolve() == DEMO_CSV.resolve()
    if is_demo:
        print(
            "DEMO DATA: 60 made-up leads for an invented company (Harborline Ops). "
            "These prove nothing about your own leads."
        )
        print("Read-only offline run. No files were changed and no external APIs were called.\n")

    results = [evaluate_scorer(loaded, adapter, costs) for adapter in adapters]

    if len(results) > 1:
        print(format_comparison(results))
        print()

    for idx, res in enumerate(results):
        if idx > 0:
            print("\n" + "-" * 72 + "\n")
        print(format_report(res))

    return 0


if __name__ == "__main__":
    sys.exit(main())
