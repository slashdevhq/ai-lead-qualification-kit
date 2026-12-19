"""Evaluate a lead scorer against human-labeled leads and compute mistake costs."""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

from kit.adapter import ScorerAdapter
from kit.fairness import (
    SwapTestResult,
    find_stripped_protected_columns,
    run_swap_test,
    strip_protected_fields,
)
from kit.guardrails import detect_opt_out, enforce_opt_out
from kit.loader import DataError, LoadedLeads, VALID_LABELS


@dataclass(frozen=True)
class CostConfig:
    missed_good_cost: float = 1500.0
    bad_let_through_cost: float = 75.0
    dropped_review_cost: float = 500.0
    bypassed_review_cost: float = 100.0
    extra_review_cost: float = 15.0
    is_default: bool = True

    def validate(self) -> None:
        for name in (
            "missed_good_cost",
            "bad_let_through_cost",
            "dropped_review_cost",
            "bypassed_review_cost",
            "extra_review_cost",
        ):
            value = getattr(self, name)
            if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
                raise DataError(f"{name} must be a finite number.")
            if value < 0:
                raise DataError(f"{name} cannot be negative (got {value}).")


@dataclass(frozen=True)
class MistakeCase:
    lead_id: str
    company: str
    case_tag: str
    human_label: str
    scorer_decision: str
    human_reason: str
    scorer_reason: str


@dataclass(frozen=True)
class OptOutViolation:
    lead_id: str
    company: str
    scorer_decision: str
    opt_out_reason: str
    scorer_reason: str


@dataclass(frozen=True)
class CostBreakdown:
    rejected_good_total: float
    bad_let_through_total: float
    dropped_review_total: float
    bypassed_review_total: float
    extra_review_total: float
    total_mistake_cost: float
    all_handovers_review_cost: float


@dataclass
class EvaluationResult:
    scorer_name: str
    total_rows_in_file: int
    labeled_count: int
    skipped_unlabeled: list[tuple[int, str, str]]
    scored_count: int
    scorer_errors: list[tuple[str, str, str]] = field(default_factory=list)  # (lead_id, company, error)
    matrix: dict[str, dict[str, int]] = field(default_factory=dict)
    rejected_good: list[MistakeCase] = field(default_factory=list)
    dropped_needs_person: list[MistakeCase] = field(default_factory=list)
    bad_let_through: list[MistakeCase] = field(default_factory=list)
    bypassed_needs_person: list[MistakeCase] = field(default_factory=list)
    extra_handovers: list[MistakeCase] = field(default_factory=list)
    opt_out_checked: int = 0
    opt_out_errors: int = 0
    opt_out_violations: list[OptOutViolation] = field(default_factory=list)
    opt_out_guardrail_blocks: int = 0
    case_tag_summary: dict[str, dict[str, int]] = field(default_factory=dict)
    stripped_blocked_columns: list[str] = field(default_factory=list)
    stripped_extra_columns: list[str] = field(default_factory=list)
    swap_test: SwapTestResult | None = None
    costs: CostConfig = field(default_factory=CostConfig)
    cost_breakdown: CostBreakdown | None = None

    @property
    def exact_match_count(self) -> int:
        return sum(self.matrix[label][label] for label in VALID_LABELS)

    @property
    def exact_match_pct(self) -> float | None:
        if self.scored_count == 0:
            return None
        return (self.exact_match_count / self.scored_count) * 100.0

    @property
    def scorer_handover_count(self) -> int:
        return sum(self.matrix[human]["needs_person"] for human in VALID_LABELS)

    @property
    def scorer_handover_pct(self) -> float | None:
        if self.scored_count == 0:
            return None
        return (self.scorer_handover_count / self.scored_count) * 100.0

    @property
    def human_handover_count(self) -> int:
        return sum(self.matrix["needs_person"][pred] for pred in VALID_LABELS)

    @property
    def human_handover_pct(self) -> float | None:
        if self.scored_count == 0:
            return None
        return (self.human_handover_count / self.scored_count) * 100.0


def evaluate_scorer(
    loaded: LoadedLeads,
    adapter: ScorerAdapter,
    costs: CostConfig | None = None,
) -> EvaluationResult:
    """Evaluate an adapter against human-labeled leads, including safety and fairness checks."""
    cost_cfg = costs or CostConfig()
    cost_cfg.validate()

    matrix = {human: {pred: 0 for pred in VALID_LABELS} for human in VALID_LABELS}
    blocked_cols, extra_cols = find_stripped_protected_columns(loaded.labeled)

    result = EvaluationResult(
        scorer_name=adapter.name,
        total_rows_in_file=loaded.total_rows,
        labeled_count=len(loaded.labeled),
        skipped_unlabeled=list(loaded.skipped),
        scored_count=0,
        matrix=matrix,
        stripped_blocked_columns=blocked_cols,
        stripped_extra_columns=extra_cols,
        costs=cost_cfg,
    )

    tag_stats: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "matched": 0, "errors": 0})

    for raw_lead in loaded.labeled:
        lead_id = raw_lead["lead_id"]
        company = raw_lead.get("company") or "(blank company)"
        human_label = raw_lead["human_label"]
        human_reason = raw_lead.get("human_reason") or "(no human reason recorded)"
        case_tag = raw_lead.get("case_tag") or ""

        safe_lead = strip_protected_fields(raw_lead)
        scored, err = adapter.score_safe(safe_lead)
        if err is not None:
            result.scorer_errors.append((lead_id, company, err))
            if detect_opt_out(raw_lead)[0]:
                result.opt_out_errors += 1
            if case_tag:
                tag_stats[case_tag]["total"] += 1
                tag_stats[case_tag]["errors"] += 1
            continue

        decision = scored["decision"]
        reason = scored["reason"]
        result.scored_count += 1
        result.matrix[human_label][decision] += 1

        if case_tag:
            tag_stats[case_tag]["total"] += 1
            if decision == human_label:
                tag_stats[case_tag]["matched"] += 1

        is_opt_out, opt_out_why = detect_opt_out(raw_lead)
        if is_opt_out:
            result.opt_out_checked += 1
            guarded = enforce_opt_out(raw_lead, scored)
            if guarded["do_not_contact"]:
                result.opt_out_guardrail_blocks += 1
            if decision != "not_a_fit":
                result.opt_out_violations.append(
                    OptOutViolation(
                        lead_id=lead_id,
                        company=company,
                        scorer_decision=decision,
                        opt_out_reason=opt_out_why or "opt-out",
                        scorer_reason=reason,
                    )
                )

        case = MistakeCase(
            lead_id=lead_id,
            company=company,
            case_tag=case_tag or "-",
            human_label=human_label,
            scorer_decision=decision,
            human_reason=human_reason,
            scorer_reason=reason,
        )

        if human_label == "good_fit" and decision == "not_a_fit":
            result.rejected_good.append(case)
        elif human_label == "needs_person" and decision == "not_a_fit":
            result.dropped_needs_person.append(case)
        elif human_label == "not_a_fit" and decision == "good_fit":
            result.bad_let_through.append(case)
        elif human_label == "needs_person" and decision == "good_fit":
            result.bypassed_needs_person.append(case)
        elif human_label in ("good_fit", "not_a_fit") and decision == "needs_person":
            result.extra_handovers.append(case)

    result.case_tag_summary = dict(sorted(tag_stats.items()))

    rejected_good_total = len(result.rejected_good) * cost_cfg.missed_good_cost
    bad_let_through_total = len(result.bad_let_through) * cost_cfg.bad_let_through_cost
    dropped_review_total = len(result.dropped_needs_person) * cost_cfg.dropped_review_cost
    bypassed_review_total = len(result.bypassed_needs_person) * cost_cfg.bypassed_review_cost
    extra_review_total = len(result.extra_handovers) * cost_cfg.extra_review_cost
    total_mistake_cost = (
        rejected_good_total
        + bad_let_through_total
        + dropped_review_total
        + bypassed_review_total
        + extra_review_total
    )
    all_handovers_review_cost = result.scorer_handover_count * cost_cfg.extra_review_cost

    result.cost_breakdown = CostBreakdown(
        rejected_good_total=rejected_good_total,
        bad_let_through_total=bad_let_through_total,
        dropped_review_total=dropped_review_total,
        bypassed_review_total=bypassed_review_total,
        extra_review_total=extra_review_total,
        total_mistake_cost=total_mistake_cost,
        all_handovers_review_cost=all_handovers_review_cost,
    )

    if adapter.supports_swap_test:
        result.swap_test = run_swap_test(loaded.labeled, adapter.score_fn, strip=True)
    else:
        result.swap_test = SwapTestResult(
            status="could_not_check",
            reason=adapter.swap_disabled_reason or "scorer does not support re-running with swapped names",
            total_leads=len(loaded.labeled),
        )

    return result
