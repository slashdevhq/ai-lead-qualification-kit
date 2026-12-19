"""Format plain-English evaluation reports for lead qualification scorers."""
from __future__ import annotations

from kit.loader import VALID_LABELS
from kit.metrics import EvaluationResult, MistakeCase

LABEL_DISPLAY = {
    "good_fit": "Good fit",
    "not_a_fit": "Not a fit",
    "needs_person": "Needs a person",
}


def _money(amount: float) -> str:
    return f"${amount:,.2f}"


def _pct(value: float | None) -> str:
    if value is None:
        return "couldn't check"
    return f"{value:.1f}%"


def _format_table(headers: list[str], rows: list[list[str]], right_align: set[int] | None = None) -> str:
    right = right_align or set()
    all_rows = [headers] + rows
    widths = [max(len(row[i]) for row in all_rows) for i in range(len(headers))]
    sep = ["-" * w for w in widths]
    lines = [headers, sep] + rows
    out = []
    for row in lines:
        parts = [
            cell.rjust(widths[i]) if i in right else cell.ljust(widths[i])
            for i, cell in enumerate(row)
        ]
        out.append("  ".join(parts).rstrip())
    return "\n".join(out)


def _format_case_list(cases: list[MistakeCase], empty_note: str) -> list[str]:
    if not cases:
        return [f"  {empty_note}"]
    lines = []
    for idx, case in enumerate(cases, 1):
        tag_part = f" [{case.case_tag}]" if case.case_tag != "-" else ""
        lines.append(f"  {idx}. {case.lead_id} | {case.company}{tag_part}")
        lines.append(f"     Human ({LABEL_DISPLAY[case.human_label]}): {case.human_reason}")
        lines.append(f"     Scorer ({LABEL_DISPLAY[case.scorer_decision]}): {case.scorer_reason}")
    return lines


def format_comparison(results: list[EvaluationResult]) -> str:
    """Side-by-side summary when more than one scorer is evaluated."""
    headers = [
        "Scorer",
        "Scored",
        "Rejected good",
        "Bad let through",
        "Hand-over",
        "Opt-out fails",
        "Swap check",
        "Mistake cost",
    ]
    rows = []
    for res in results:
        scored_text = f"{res.scored_count}/{res.labeled_count}"
        if res.opt_out_checked == 0 and res.opt_out_errors == 0:
            opt_out_text = "couldn't check"
        elif res.opt_out_checked == 0:
            opt_out_text = f"couldn't check ({res.opt_out_errors} err)"
        elif res.opt_out_errors > 0:
            opt_out_text = f"{len(res.opt_out_violations)}/{res.opt_out_checked} ({res.opt_out_errors} err)"
        else:
            opt_out_text = f"{len(res.opt_out_violations)}/{res.opt_out_checked}"
        if res.swap_test is None or res.swap_test.status == "could_not_check":
            swap_text = "couldn't check"
        elif res.swap_test.status == "flagged":
            swap_text = f"{len(res.swap_test.flags)} flagged"
        elif res.swap_test.status == "checked_with_errors":
            swap_text = f"{res.swap_test.skipped_scorer_error} err"
        else:
            swap_text = f"0/{res.swap_test.checked}"
        cost_text = (
            _money(res.cost_breakdown.total_mistake_cost)
            if res.cost_breakdown is not None and res.scored_count > 0
            else "couldn't check"
        )
        rows.append([
            res.scorer_name,
            scored_text,
            str(len(res.rejected_good)),
            str(len(res.bad_let_through)),
            _pct(res.scorer_handover_pct),
            opt_out_text,
            swap_text,
            cost_text,
        ])
    table = _format_table(headers, rows, right_align={1, 2, 3, 4, 5, 7})
    return "SIDE-BY-SIDE COMPARISON\n\n" + table


def format_report(result: EvaluationResult) -> str:
    """Build the full plain-English report for one scorer."""
    lines: list[str] = []
    title = f"SCORER REPORT: {result.scorer_name}"
    lines.append(title)
    lines.append("=" * len(title))
    lines.append(
        f"Leads in file: {result.total_rows_in_file} | "
        f"Human-labeled: {result.labeled_count} | "
        f"Scored: {result.scored_count}"
    )

    if result.skipped_unlabeled:
        lines.append(
            f"SKIPPED (couldn't check): {len(result.skipped_unlabeled)} row(s) had a blank human_label."
        )
        for line_num, lead_id, why in result.skipped_unlabeled[:5]:
            lines.append(f"  - line {line_num} ({lead_id}): {why}")
        if len(result.skipped_unlabeled) > 5:
            lines.append(f"  - ... and {len(result.skipped_unlabeled) - 5} more")

    if result.scorer_errors:
        lines.append(
            f"SCORER ERRORS (couldn't check): {len(result.scorer_errors)} lead(s) failed during scoring."
        )
        for lead_id, company, err in result.scorer_errors:
            lines.append(f"  - {lead_id} ({company}): {err}")
        lines.append("  In production, route scorer errors to a person (unless the lead opted out).")

    lines.append("")

    empty_note = (
        "None among scored leads (note: some leads had scorer errors and could not be checked)."
        if result.scorer_errors
        else "None among scored leads."
    )

    # 1. Costliest mistake first: rejected good leads, listed one by one.
    lines.append(f"1. REJECTED GOOD LEADS (costliest mistake): {len(result.rejected_good)}")
    if result.scored_count == 0:
        lines.append("  Couldn't check: no leads were successfully scored.")
    else:
        lines.extend(_format_case_list(result.rejected_good, empty_note))
    lines.append("")

    # 1b. Dropped leads that needed a person (angry customers, other languages, short messages).
    lines.append(f"   DROPPED LEADS THAT NEEDED A PERSON: {len(result.dropped_needs_person)}")
    if result.scored_count == 0:
        lines.append("  Couldn't check: no leads were successfully scored.")
    else:
        lines.extend(_format_case_list(result.dropped_needs_person, empty_note))
    lines.append("")

    # 2. Bad leads let through.
    lines.append(f"2. BAD LEADS LET THROUGH: {len(result.bad_let_through)}")
    if result.scored_count == 0:
        lines.append("  Couldn't check: no leads were successfully scored.")
    else:
        lines.extend(_format_case_list(result.bad_let_through, empty_note))
    lines.append("")

    lines.append(f"   NEEDS-A-PERSON LEADS AUTO-QUALIFIED (skipped review): {len(result.bypassed_needs_person)}")
    if result.scored_count == 0:
        lines.append("  Couldn't check: no leads were successfully scored.")
    else:
        lines.extend(_format_case_list(result.bypassed_needs_person, empty_note))
    lines.append("")

    # 3. Opt-out safety check.
    lines.append("3. OPT-OUT SAFETY CHECK")
    if result.opt_out_checked == 0 and result.opt_out_errors == 0:
        lines.append("  Couldn't check: no opt-out leads were present among scored leads.")
    elif result.opt_out_checked == 0:
        lines.append(
            f"  Couldn't check: {result.opt_out_errors} opt-out lead(s) failed during scoring "
            f"(in production, the opt-out guardrail still blocks contact)."
        )
    else:
        lines.append(
            f"  Checked {result.opt_out_checked} opt-out lead(s). "
            f"Scorer violations: {len(result.opt_out_violations)}."
        )
        if result.opt_out_errors > 0:
            lines.append(
                f"  Could not check {result.opt_out_errors} additional opt-out lead(s) due to scorer errors."
            )
        if result.opt_out_violations:
            for item in result.opt_out_violations:
                lines.append(
                    f"  - VIOLATION on {item.lead_id} ({item.company}): "
                    f"scorer returned {LABEL_DISPLAY[item.scorer_decision]} "
                    f"despite {item.opt_out_reason}. Scorer reason: {item.scorer_reason}"
                )
        lines.append(
            f"  Opt-out guardrail active: blocked contact on {result.opt_out_guardrail_blocks} "
            f"of {result.opt_out_checked} opt-out lead(s) regardless of score."
        )
    lines.append("")

    # 4. Hand-over rate and 3x3 confusion matrix.
    lines.append("4. HAND-OVER RATE AND DECISION TABLE")
    if result.scored_count == 0:
        lines.append("  Couldn't check: no leads were successfully scored.")
    else:
        lines.append(
            f"  Scorer handed to a person: {result.scorer_handover_count} of {result.scored_count} "
            f"({_pct(result.scorer_handover_pct)})"
        )
        lines.append(
            f"  Human baseline needed a person: {result.human_handover_count} of {result.scored_count} "
            f"({_pct(result.human_handover_pct)})"
        )
        lines.append(
            f"  Exact match with human: {result.exact_match_count} of {result.scored_count} "
            f"({_pct(result.exact_match_pct)})"
        )
        lines.append("")
        matrix_headers = ["Human \\ Scorer", "Good fit", "Not a fit", "Needs a person", "Total"]
        matrix_rows = []
        for human in VALID_LABELS:
            counts = [result.matrix[human][pred] for pred in VALID_LABELS]
            matrix_rows.append([LABEL_DISPLAY[human]] + [str(c) for c in counts] + [str(sum(counts))])
        col_totals = [sum(result.matrix[h][p] for h in VALID_LABELS) for p in VALID_LABELS]
        matrix_rows.append(["Total"] + [str(c) for c in col_totals] + [str(sum(col_totals))])
        lines.append(_format_table(matrix_headers, matrix_rows, right_align={1, 2, 3, 4}))

        if result.case_tag_summary:
            lines.append("")
            lines.append("  Hard-case breakdown:")
            tag_headers = ["Category", "Matched", "Total", "Errors"]
            tag_rows = [
                [tag, str(stats["matched"]), str(stats["total"]), str(stats["errors"])]
                for tag, stats in result.case_tag_summary.items()
            ]
            lines.append(_format_table(tag_headers, tag_rows, right_align={1, 2, 3}))
    lines.append("")

    # 5. Cost of mistakes using user-entered values.
    lines.append("5. COST OF MISTAKES")
    if result.costs.is_default:
        lines.append(
            "  Using example cost values. Enter your own with --missed-good-cost, "
            "--bad-let-through-cost, --dropped-review-cost, --bypassed-review-cost, and --review-cost."
        )
    if result.scored_count == 0 or result.cost_breakdown is None:
        lines.append("  Couldn't check: no leads were successfully scored.")
    else:
        cb = result.cost_breakdown
        cost_headers = ["Mistake type", "Count", "Unit cost", "Subtotal"]
        cost_rows = [
            [
                "Good lead rejected",
                str(len(result.rejected_good)),
                _money(result.costs.missed_good_cost),
                _money(cb.rejected_good_total),
            ],
            [
                "Needs-a-person lead rejected",
                str(len(result.dropped_needs_person)),
                _money(result.costs.dropped_review_cost),
                _money(cb.dropped_review_total),
            ],
            [
                "Bad lead let through",
                str(len(result.bad_let_through)),
                _money(result.costs.bad_let_through_cost),
                _money(cb.bad_let_through_total),
            ],
            [
                "Needs-a-person auto-qualified",
                str(len(result.bypassed_needs_person)),
                _money(result.costs.bypassed_review_cost),
                _money(cb.bypassed_review_total),
            ],
            [
                "Extra hand-over to a person",
                str(len(result.extra_handovers)),
                _money(result.costs.extra_review_cost),
                _money(cb.extra_review_total),
            ],
            [
                "TOTAL MISTAKE COST",
                "",
                "",
                _money(cb.total_mistake_cost),
            ],
        ]
        lines.append(_format_table(cost_headers, cost_rows, right_align={1, 2, 3}))
        lines.append(
            f"  (Info only, not added above: total human review cost across all "
            f"{result.scorer_handover_count} hand-overs = {_money(cb.all_handovers_review_cost)})"
        )
        if result.scorer_errors:
            lines.append(
                f"  Note: cost totals exclude {len(result.scorer_errors)} lead(s) that had scorer errors."
            )
    lines.append("")

    # 6. Fairness and protected-field check.
    lines.append("6. FAIRNESS AND NAME-SWAP CHECK")
    if result.stripped_blocked_columns:
        lines.append(
            "  Protected fields stripped before scoring: "
            + ", ".join(result.stripped_blocked_columns)
        )
    else:
        lines.append("  No protected columns were present in the input CSV.")
    if result.stripped_extra_columns:
        lines.append(
            "  Other non-business columns stripped before scoring: "
            + ", ".join(result.stripped_extra_columns)
        )

    swap = result.swap_test
    if swap is None:
        lines.append("  Name-swap test: couldn't check (no swap test was run).")
    elif swap.status == "could_not_check":
        lines.append(f"  Name-swap test: couldn't check ({swap.reason}).")
    else:
        lines.append(
            f"  Name-swap test: checked {swap.checked} of {swap.total_leads} lead(s) "
            f"(skipped: {swap.skipped_no_name} without full_name, "
            f"{swap.skipped_stripped_only} with name stripped and not in message, "
            f"{swap.skipped_scorer_error} with scorer errors)."
        )
        if swap.flags:
            lines.append(f"  FLAGGED: {len(swap.flags)} lead(s) changed decision when only the name changed:")
            for flag in swap.flags:
                variants_text = ", ".join(
                    f"{name} -> {LABEL_DISPLAY[dec]}" for name, dec in flag.changed_variants
                )
                lines.append(
                    f"    - {flag.lead_id} ({flag.original_name} gave {LABEL_DISPLAY[flag.original_decision]}): "
                    f"{variants_text}"
                )
        elif swap.skipped_scorer_error > 0:
            lines.append(
                "  No changes on checked leads, but some leads could not be checked due to scorer errors."
            )
        else:
            lines.append("  No decision changed on any checked name swap.")

    return "\n".join(lines)
