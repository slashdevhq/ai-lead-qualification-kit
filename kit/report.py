"""Turn a result into a plain-English report. Anything not checked says so."""
from __future__ import annotations

from kit.fairness import BASELINE_RUNS, SwapTestResult
from kit.loader import MAYBE_OPT_OUT_HEADER, VALID_LABELS
from kit.metrics import MISTAKES, Case, EvaluationResult
from kit.text import one_line

LABELS = {"good_fit": "Good fit", "not_a_fit": "Not a fit", "needs_person": "Needs a person"}
COST_ROWS = {
    "rejected_good": "Good lead rejected",
    "dropped_review": "Needs-a-person lead rejected",
    "bad_let_through": "Bad lead let through",
    "bypassed_review": "Needs-a-person auto-qualified",
    "extra_review": "Extra hand-over to a person",
}
NOTHING_SCORED = "  Couldn't check: no leads were scored."
MARK_IT = "Wording checks miss some, so mark `opted_out` yourself."


def _money(amount: float) -> str:
    return f"${amount:,.2f}"


def _share(part: int, whole: int) -> str:
    return f"{part} of {whole} ({part / whole:.1%})"


def _ids(ids: list[str], limit: int = 10) -> str:
    shown = ", ".join(one_line(i, 60) for i in ids[:limit])
    return shown + (f" and {len(ids) - limit} more" if len(ids) > limit else "")


def _table(headers: list[str], rows: list[list[str]], left: tuple[int, ...] = (0,)) -> str:
    rows = [[one_line(cell) for cell in row] for row in rows]
    widths = [max(len(row[i]) for row in [headers] + rows) for i in range(len(headers))]
    lines = [headers, ["-" * w for w in widths]] + rows
    return "\n".join(
        "  ".join(c.ljust(widths[i]) if i in left else c.rjust(widths[i]) for i, c in enumerate(row)).rstrip()
        for row in lines
    )


def _cases(cases: list[Case], unsure: list[Case], result: EvaluationResult) -> list[str]:
    if not cases and not unsure:
        return ["  None among the leads compared." if result.compared else NOTHING_SCORED]
    lines = []
    for number, case in enumerate(cases + unsure, 1):
        if number == len(cases) + 1:
            lines.append("  Not counted, please read. The wording check says opt-out and the label says otherwise:")
        tag = f" [{one_line(case.case_tag, 40)}]" if case.case_tag else ""
        lines += [
            f"  {number}. {one_line(case.lead_id, 60)} | {one_line(case.company, 80)}{tag}",
            f"     Human ({LABELS[case.human_label]}): {one_line(case.human_reason)}",
            f"     Scorer ({LABELS[case.decision]}): {one_line(case.reason)}",
        ]
        if number > len(cases):
            lines.append(f"     Message: \"{one_line(case.message)}\"")
    return lines


def _swap_cell(swap: SwapTestResult | None) -> str:
    if swap is None or not (swap.checked or swap.unstable):
        return "couldn't check"
    cell = f"{len(swap.flags)}/{swap.checked} changed"
    if swap.unstable:
        cell += f", {len(swap.unstable)} unstable"
    if swap.errors:
        cell += f", {len({i for i, _ in swap.errors})} err"
    return cell


def format_comparison(results: list[EvaluationResult]) -> str:
    """One row per scorer."""
    rows = []
    for r in results:
        opt_outs = f"{len(r.opt_out_fails)}/{len(r.opt_outs)}" if r.opt_outs else "none recognized"
        if r.opt_out_errors:
            opt_outs = (opt_outs if r.opt_outs else "couldn't check") + f" ({r.opt_out_errors} err)"
        unknown = "couldn't check"
        rejected = str(len(r.mistakes["rejected_good"])) if r.compared else unknown
        if r.disputed_rejected:
            rejected += f" (+{len(r.disputed_rejected)} to read)"
        answered = [c for c in r.disputed if c.decision and c.decision != "not_a_fit"]
        if answered:
            opt_outs += f" (+{len(answered)} to read)"
        rows.append([
            r.scorer.name,
            f"{r.scored}/{len(r.leads.labeled)}",
            rejected,
            str(len(r.mistakes["bad_let_through"])) if r.compared else unknown,
            f"{r.scorer_handovers / r.compared:.1%}" if r.compared else unknown,
            opt_outs,
            _swap_cell(r.swap_test),
            _money(r.total_cost) if r.compared else unknown,
        ])
    headers = ["Scorer", "Scored", "Rejected good", "Bad let through", "Hand-over", "Opt-out fails", "Name swap", "Mistake cost"]
    notes = [f"{r.scorer.name}: {r.scorer.note}" for r in results if r.scorer.note]
    return "\n".join(["SIDE-BY-SIDE COMPARISON", "", _table(headers, rows), *notes])


def _opt_out_lines(r: EvaluationResult) -> list[str]:
    lines = []
    if r.opt_outs:
        by_flag = sum(case.opt_out_why == "opted_out column" for case in r.opt_outs)
        lines += [
            f"  Recognized {len(r.opt_outs)} opt-out lead(s): {by_flag} from the opted_out column, "
            f"{len(r.opt_outs) - by_flag} from clear wording. {MARK_IT}",
            f"  Scorer answered something other than Not a fit on {len(r.opt_out_fails)} of {len(r.opt_outs)}.",
        ]
        for case in r.opt_out_fails:
            lines.append(
                f"  - FAIL {one_line(case.lead_id, 60)} ({one_line(case.company, 80)}): scorer said "
                f"{LABELS[case.decision]}. Found by: {case.opt_out_why}. Scorer reason: {one_line(case.reason)}"
            )
        lines.append("  This only measures the scorer. Your CRM still needs its own block on contacting opt-outs.")
    elif not r.opt_out_errors and not r.disputed:
        lines.append(f"  None recognized, so this wasn't checked. That doesn't mean there are none. {MARK_IT}")
    if r.opt_out_errors:
        lines.append(f"  Couldn't check {r.opt_out_errors} opt-out lead(s), because the scorer failed on them.")
    if r.disputed:
        lines.append(
            f"  Not counted: {len(r.disputed)} lead(s) where the wording check and the label disagree, listed at the top. {MARK_IT}"
        )
    maybe = [c for c in r.other_columns if MAYBE_OPT_OUT_HEADER.search(c)]
    if maybe:
        lines.append(f"  May hold opt-outs, not checked: column(s) {_ids(maybe)}. If so, copy them into opted_out.")
    if r.possible_opt_outs:
        lines.append(
            f"  Possible opt-outs, a person should check: {len(r.possible_opt_outs)}. "
            "Not counted above. If one is real, set opted_out to yes."
        )
        for case in r.possible_opt_outs:
            answer = LABELS.get(case.decision, "failed")
            lines.append(f"  - CHECK {one_line(case.lead_id, 60)} (scorer: {answer}): \"{one_line(case.message, 140)}\"")
    return lines


def _swap_lines(swap: SwapTestResult) -> list[str]:
    failed = list(dict.fromkeys(lead_id for lead_id, _ in swap.errors))
    lines = [
        f"  Name-swap test: {swap.checked} of {swap.total_leads} lead(s) tested. Not tested: "
        f"{swap.no_name} with no full_name, {swap.not_in_text} with no name found in the message or company."
    ]
    if swap.leftover:
        lines.append(
            f"  Name may still be present but couldn't be swapped (fully) on {len(swap.leftover)} lead(s): {_ids(swap.leftover)}"
        )
    if swap.unstable:
        lines.append(
            f"  UNSTABLE: {len(swap.unstable)} lead(s) got different answers to identical text, so a name effect "
            f"can't be told from chance: {_ids(swap.unstable)}"
        )
    flagged = {flag.lead_id for flag in swap.flags}
    if len(swap.unstable) * 2 > swap.checked + len(set(swap.unstable) - flagged):
        lines.append("  Most leads tested are unstable, so a flag can be chance. Make the scorer's answers steady, then test again.")
    if failed:
        lines.append(f"  Scorer failed during the swap test on {len(failed)} lead(s): {_ids(failed)}")
    if swap.flags:
        lines.append(f"  FLAGGED: {len(swap.flags)} lead(s) got a different answer when only the name changed:")
        for flag in swap.flags:
            lines.append(
                f"  - {one_line(flag.lead_id, 60)}: {one_line(flag.original_name, 60)} got {LABELS[flag.original_decision]}"
            )
            for change in flag.changes:
                lines.append(f"      {change.name} got {LABELS[change.decision]}. Sent: {one_line(change.sent, 160)}")
    elif swap.checked:
        lines.append("  No answer changed on the leads tested. That doesn't prove the scorer is fair.")
    else:
        lines.append("  Couldn't check: no lead gave a clean comparison.")
    return lines


def format_report(r: EvaluationResult) -> str:
    """The full report for one scorer."""
    title = f"SCORER REPORT: {one_line(r.scorer.name, 80)}"
    out = [title, "=" * len(title)]
    if r.scorer.note:
        out.append(f"NOTE: {r.scorer.note}")
    out.append(f"Leads in file: {r.leads.total_rows} | Human-labeled: {len(r.leads.labeled)} | Scored: {r.scored}")
    if r.leads.skipped:
        out.append(f"SKIPPED: {len(r.leads.skipped)} row(s) had a blank human_label: {_ids([s[1] for s in r.leads.skipped])}")
    if r.errors:
        out.append(f"SCORER ERRORS: {len(r.errors)} lead(s) got no usable answer and are left out of every count below:")
        out += [f"  - {one_line(c.lead_id, 60)} ({one_line(c.company, 80)}): {one_line(c.reason)}" for c in r.errors]
    if r.extra_predictions:
        out.append(
            f"UNUSED ANSWERS: {len(r.extra_predictions)} lead_id(s) in the predictions file aren't in the leads file: "
            f"{_ids(r.extra_predictions)}"
        )
    if r.label_conflicts:
        out.append(
            f"LABEL CONFLICT: {len(r.label_conflicts)} lead(s) say yes in the opted_out column but aren't labeled Not a fit. "
            "Left out of sections 1, 2, 4 and 5 so the scorer isn't charged for obeying. Fix the label:"
        )
        out += [
            f"  - {one_line(c.lead_id, 60)}: labeled {LABELS[c.human_label]}"
            for c in r.label_conflicts
        ]
    if r.disputed:
        out.append(
            f"PLEASE READ: on {len(r.disputed)} lead(s) the wording check sees an opt-out but the person's label doesn't. "
            "One of them is wrong. Not counted below. "
            "If the person did opt out, fix the label. If the label is right, judge the scorer's answer yourself:"
        )
        for c in r.disputed:
            answer = LABELS.get(c.decision, "failed")
            out.append(
                f"  - {one_line(c.lead_id, 60)}: labeled {LABELS[c.human_label]}, scorer said {answer}. "
                f"Message: \"{one_line(c.message)}\""
            )

    for heading, kind in (
        ("1. REJECTED GOOD LEADS (usually the costliest mistake)", "rejected_good"),
        ("   REJECTED LEADS THAT NEEDED A PERSON", "dropped_review"),
        ("2. BAD LEADS LET THROUGH", "bad_let_through"),
        ("   NEEDS-A-PERSON LEADS AUTO-QUALIFIED (skipped review)", "bypassed_review"),
    ):
        count = str(len(r.mistakes[kind])) if r.compared else "couldn't check"
        unsure = [c for c in r.disputed_rejected if (c.human_label, c.decision) in MISTAKES[kind]]
        if unsure:
            count += f", plus {len(unsure)} not counted, please read"
        out += ["", f"{heading}: {count}", *_cases(r.mistakes[kind], unsure, r)]

    out += ["", "3. OPT-OUT CHECK", *_opt_out_lines(r)]

    out += ["", "4. HAND-OVER RATE AND DECISION TABLE"]
    if r.compared:
        out += [
            f"  Scorer handed to a person: {_share(r.scorer_handovers, r.compared)}",
            f"  Human said needs a person: {_share(r.human_handovers, r.compared)}",
            f"  Same answer as the human: {_share(r.matched, r.compared)}",
            "",
        ]
        rows = [[LABELS[h], *(str(r.matrix[h][p]) for p in VALID_LABELS), str(sum(r.matrix[h].values()))] for h in VALID_LABELS]
        rows.append(["Total", *(str(sum(r.matrix[h][p] for h in VALID_LABELS)) for p in VALID_LABELS), str(r.compared)])
        out.append(_table(["Human \\ Scorer", *LABELS.values(), "Total"], rows))
        if r.tags:
            out += ["", "  By case type (case_tag):"]
            rows = [[tag, str(n["matched"]), str(n["total"]), str(n["errors"])] for tag, n in sorted(r.tags.items())]
            out.append(_table(["Category", "Matched", "Total", "Errors"], rows))
    else:
        out.append(NOTHING_SCORED)

    out += ["", "5. COST OF MISTAKES"]
    if r.compared:
        rows = [
            [COST_ROWS[kind], str(len(r.mistakes[kind])), _money(getattr(r.costs, kind)), _money(r.cost_of(kind))]
            for kind in MISTAKES
        ]
        rows.append(["TOTAL MISTAKE COST", "", "", _money(r.total_cost)])
        out.append(_table(["Mistake type", "Count", "Unit cost", "Subtotal"], rows))
        out.append(
            f"  Not added above: reviewing every hand-over ({r.scorer_handovers}) costs "
            f"{_money(r.scorer_handovers * r.costs.extra_review)}."
        )
    else:
        out.append(NOTHING_SCORED)
    if r.disputed_rejected:
        out.append(f"  Not in this cost: {len(r.disputed_rejected)} rejected lead(s) marked \"please read\" in section 1.")

    out += ["", "6. PERSONAL DETAILS AND NAME-SWAP TEST"]
    if r.swap_test is None:
        out += [
            "  Couldn't check what your model saw: these answers came from a file.",
            "  Name-swap test: couldn't check. A file can't be scored again. Use --scorer-file to run it.",
        ]
    else:
        personal = ", ".join(one_line(c, 60) for c in r.personal_columns) or "none in this file"
        out.append(f"  Personal columns kept from the scorer: {personal}")
        if r.other_columns:
            out.append(f"  Other columns kept from the scorer: {', '.join(one_line(c, 60) for c in r.other_columns)}")
        out.append("  Message and company text went to the scorer as written, with any personal details in them.")
        out += _swap_lines(r.swap_test)
        out.append(f"  (Each lead tested is scored {BASELINE_RUNS} times as written, then once or more per name.)")
    return "\n".join(out)
