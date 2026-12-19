"""Measure a lead scorer against leads a person already judged.

    python3 evaluate.py                               demo: plain rules, and a script written to fail
    python3 evaluate.py --scorer name_biased          demo: see the name-swap test catch something
    python3 evaluate.py --csv my_leads.csv --scorer-file my_scorer.py
    python3 evaluate.py --csv my_leads.csv --predictions my_outputs.csv

The kit reads files and prints a report. It writes no files and makes no network
calls. A scorer file you plug in is your own code and can do anything.
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True  # or Python would write __pycache__ next to your scorer file

import argparse
from pathlib import Path

from kit.adapter import ScorerAdapter, load_predictions_csv, load_scorer_file
from kit.loader import DataError, load_leads_csv
from kit.metrics import MISTAKES, CostConfig, evaluate_scorer
from kit.report import format_comparison, format_report
from kit.scorers import name_biased_scorer, rules_scorer, scripted_mistakes_scorer

DEMO_CSV = Path(__file__).resolve().parent / "data" / "demo_leads.csv"
BUILT_IN = {
    "rules": ScorerAdapter("rules", rules_scorer.score_lead),
    "scripted_mistakes": ScorerAdapter(
        "scripted_mistakes",
        scripted_mistakes_scorer.score_lead,
        note="no AI was run. This script was written to fail. Don't compare its cost with the rules.",
    ),
    "name_biased": ScorerAdapter(
        "name_biased",
        name_biased_scorer.score_lead,
        note="written to be unfair on purpose, to show what the name-swap test catches.",
    ),
}
COST_OPTIONS = {
    "rejected_good": ("--missed-good-cost", "a good lead rejected"),
    "dropped_review": ("--dropped-review-cost", "a needs_person lead rejected"),
    "bad_let_through": ("--bad-let-through-cost", "a bad lead marked good_fit"),
    "bypassed_review": ("--bypassed-review-cost", "a needs_person lead marked good_fit"),
    "extra_review": ("--review-cost", "a person reviewing one hand-over"),
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Measure a lead scorer against leads a person already judged.")
    parser.add_argument("--csv", metavar="FILE", default=str(DEMO_CSV), help="your labeled leads (default: the demo file)")
    which = parser.add_mutually_exclusive_group()
    which.add_argument("--scorer", choices=BUILT_IN, help="run one built-in demo scorer")
    which.add_argument("--scorer-file", metavar="FILE", help="your Python file with a score_lead(lead) function")
    which.add_argument("--predictions", metavar="FILE", help="a CSV of answers: lead_id, decision, optional reason")
    for kind, (option, meaning) in COST_OPTIONS.items():
        default = getattr(CostConfig, kind)
        parser.add_argument(option, dest=kind, type=float, help=f"cost of {meaning} (example value: {default:g})")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    entered = {kind: getattr(args, kind) for kind in MISTAKES if getattr(args, kind) is not None}
    try:
        costs = CostConfig(**entered)
        loaded = load_leads_csv(args.csv)
        if args.scorer_file:
            adapters = [load_scorer_file(args.scorer_file)]
        elif args.predictions:
            adapters = [load_predictions_csv(args.predictions)]
        elif args.scorer:
            adapters = [BUILT_IN[args.scorer]]
        else:
            adapters = [BUILT_IN["rules"], BUILT_IN["scripted_mistakes"]]
    except DataError as exc:
        print(f"Could not run: {exc}", file=sys.stderr)
        return 1

    if Path(args.csv).resolve() == DEMO_CSV:
        print(f"DEMO DATA: {loaded.total_rows} made-up leads for an invented company (Harborline Ops).")
        print("They prove nothing about your own leads.\n")
    example = [COST_OPTIONS[kind][0] for kind in MISTAKES if kind not in entered]
    if example:
        print(f"Example costs are used for: {', '.join(example)}. Enter your own.\n")

    results = [evaluate_scorer(loaded, adapter, costs) for adapter in adapters]
    if len(results) > 1:
        print(format_comparison(results) + "\n")
    print(("\n\n" + "-" * 72 + "\n\n").join(format_report(result) for result in results))

    unscored = [result.scorer.name for result in results if not result.scored]
    if unscored:
        print(f"Nothing was scored by: {', '.join(unscored)}. See SCORER ERRORS.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
