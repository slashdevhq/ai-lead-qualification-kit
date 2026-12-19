"""Compare a scorer's answers with the human answers, and add up what the mistakes cost."""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field

from kit.adapter import ScorerAdapter
from kit.fairness import ALLOWED_SCORER_FIELDS, ANSWER_KEY_FIELDS, BLOCKED_FIELDS, SwapTestResult, run_swap_test, strip_protected_fields
from kit.guardrails import check_opt_out
from kit.loader import DataError, LoadedLeads, VALID_LABELS

# Every wrong pair of (human answer, scorer answer), and the cost setting it uses.
MISTAKES = {
    "rejected_good": (("good_fit", "not_a_fit"),),
    "dropped_review": (("needs_person", "not_a_fit"),),
    "bad_let_through": (("not_a_fit", "good_fit"),),
    "bypassed_review": (("needs_person", "good_fit"),),
    "extra_review": (("good_fit", "needs_person"), ("not_a_fit", "needs_person")),
}


@dataclass(frozen=True)
class CostConfig:
    """Cost of one mistake of each kind. These defaults are examples, not advice."""

    rejected_good: float = 1500.0
    dropped_review: float = 500.0
    bad_let_through: float = 75.0
    bypassed_review: float = 100.0
    extra_review: float = 15.0

    def __post_init__(self) -> None:
        for name in MISTAKES:
            value = getattr(self, name)
            if not math.isfinite(value):
                raise DataError(f"{name} cost must be a finite number.")
            if value < 0:
                raise DataError(f"{name} cost cannot be negative (got {value}).")


@dataclass(frozen=True)
class Case:
    """One lead with both answers, for the lists in the report."""

    lead_id: str
    company: str
    case_tag: str
    human_label: str
    human_reason: str
    message: str
    decision: str = ""  # blank when the scorer failed
    reason: str = ""
    opt_out_why: str = ""


@dataclass
class EvaluationResult:
    scorer: ScorerAdapter
    leads: LoadedLeads
    costs: CostConfig
    swap_test: SwapTestResult | None = None
    errors: list[Case] = field(default_factory=list)
    scored: int = 0
    matrix: dict[str, dict[str, int]] = field(
        default_factory=lambda: {human: dict.fromkeys(VALID_LABELS, 0) for human in VALID_LABELS}
    )
    mistakes: dict[str, list[Case]] = field(default_factory=lambda: {kind: [] for kind in MISTAKES})
    opt_outs: list[Case] = field(default_factory=list)  # recognized and scored
    opt_out_errors: int = 0  # recognized, but the scorer failed
    possible_opt_outs: list[Case] = field(default_factory=list)
    label_conflicts: list[Case] = field(default_factory=list)  # opted_out is yes, but labeled as a lead to contact
    disputed: list[Case] = field(default_factory=list)  # only the wording says opt-out, and the label disagrees
    tags: dict[str, Counter] = field(default_factory=dict)
    personal_columns: list[str] = field(default_factory=list)
    other_columns: list[str] = field(default_factory=list)
    extra_predictions: list[str] = field(default_factory=list)

    @property
    def opt_out_fails(self) -> list[Case]:
        return [case for case in self.opt_outs if case.decision != "not_a_fit"]

    @property
    def disputed_rejected(self) -> list[Case]:
        return [case for case in self.disputed if case.decision == "not_a_fit"]

    @property
    def compared(self) -> int:
        """Leads in the decision table: scored, minus leads whose opt-out and label don't agree."""
        return sum(sum(row.values()) for row in self.matrix.values())

    @property
    def matched(self) -> int:
        return sum(self.matrix[label][label] for label in VALID_LABELS)

    @property
    def scorer_handovers(self) -> int:
        return sum(self.matrix[human]["needs_person"] for human in VALID_LABELS)

    @property
    def human_handovers(self) -> int:
        return sum(self.matrix["needs_person"].values())

    def cost_of(self, kind: str) -> float:
        return len(self.mistakes[kind]) * getattr(self.costs, kind)

    @property
    def total_cost(self) -> float:
        return sum(self.cost_of(kind) for kind in MISTAKES)


def evaluate_scorer(loaded: LoadedLeads, adapter: ScorerAdapter, costs: CostConfig | None = None) -> EvaluationResult:
    """Score every labeled lead once, compare, then run the name-swap test."""
    result = EvaluationResult(scorer=adapter, leads=loaded, costs=costs or CostConfig())
    result.personal_columns = [c for c in loaded.columns if c in BLOCKED_FIELDS]
    known = BLOCKED_FIELDS | ANSWER_KEY_FIELDS | set(ALLOWED_SCORER_FIELDS)
    result.other_columns = [c for c in loaded.columns if c not in known]
    in_file = {lead["lead_id"] for lead in loaded.labeled} | {lead_id for _line, lead_id, _why in loaded.skipped}
    result.extra_predictions = sorted(adapter.prediction_ids - in_file)

    for lead in loaded.labeled:
        answer, error = adapter.score_safe(strip_protected_fields(lead))
        opt_out, why = check_opt_out(lead)
        human = lead["human_label"]
        case = Case(
            lead_id=lead["lead_id"],
            company=lead.get("company") or "(blank company)",
            case_tag=lead.get("case_tag") or "",
            human_label=human,
            human_reason=lead.get("human_reason") or "(no reason recorded)",
            message=lead["message"],
            decision=answer["decision"] if answer else "",
            reason=answer["reason"] if answer else str(error),
            opt_out_why=why,
        )
        if opt_out == "possible":
            result.possible_opt_outs.append(case)
        # If the column says opted out, obeying it is right and must not cost the scorer. If only our
        # wording check says so, the check may be wrong, so a person has to read the lead.
        conflict = opt_out == "opt_out" and human != "not_a_fit"
        disputed = conflict and not lead.get("opted_out")
        if conflict:
            (result.disputed if disputed else result.label_conflicts).append(case)

        tag = result.tags.setdefault(case.case_tag, Counter()) if case.case_tag and not conflict else Counter()
        tag["total"] += 1
        if answer is None:
            tag["errors"] += 1
            result.errors.append(case)
            result.opt_out_errors += opt_out == "opt_out" and not disputed
            continue

        result.scored += 1
        if opt_out == "opt_out" and not disputed:
            result.opt_outs.append(case)
        if conflict:
            continue
        result.matrix[human][case.decision] += 1
        tag["matched"] += case.decision == human
        for kind, pairs in MISTAKES.items():
            if (human, case.decision) in pairs:
                result.mistakes[kind].append(case)

    if adapter.live:
        result.swap_test = run_swap_test(loaded.labeled, adapter)
    return result
