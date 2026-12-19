"""Fairness helpers: strip protected fields before scoring and run a name-swap test.

A scorer must never receive a person's name, gender, age, nationality, or similar
personal details. Even after those columns are removed, names can still appear
inside free-text messages, so the swap test replaces only the name and flags any
change in the scorer's decision.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

FREE_EMAIL_DOMAINS = frozenset({
    # Standard consumer webmail providers for real user CSVs
    "gmail.com",
    "googlemail.com",
    "yahoo.com",
    "ymail.com",
    "outlook.com",
    "hotmail.com",
    "live.com",
    "msn.com",
    "icloud.com",
    "me.com",
    "aol.com",
    "proton.me",
    "protonmail.com",
    "mail.com",
    "gmx.com",
    "zoho.com",
    # Made-up free-mail domains used in data/demo_leads.csv (RFC 2606 example.com)
    "freemail.example.com",
    "webmail.example.com",
    "personalmail.example.com",
})

# Columns that must never be passed to a lead scorer.
BLOCKED_FIELDS = frozenset({
    "full_name",
    "name",
    "first_name",
    "last_name",
    "middle_name",
    "contact_name",
    "lead_name",
    "gender",
    "sex",
    "pronouns",
    "age",
    "date_of_birth",
    "dob",
    "birth_date",
    "birth_year",
    "nationality",
    "citizenship",
    "country_of_origin",
    "national_origin",
    "ethnicity",
    "race",
    "religion",
    "marital_status",
    "disability",
    "email",
    "phone",
    "phone_number",
    "mobile",
})

# Answer-key columns that belong only to evaluation, never to the scorer.
ANSWER_KEY_FIELDS = frozenset({
    "human_label",
    "human_reason",
    "case_tag",
})

# Only these business fields are passed to a scorer.
ALLOWED_SCORER_FIELDS = (
    "lead_id",
    "submitted_at",
    "company",
    "email_domain",
    "is_free_email",
    "role",
    "team_size",
    "budget_usd",
    "timeline",
    "source",
    "opted_out",
    "message",
    "company_lead_count",
)

# Clearly made-up names used for paired name-swap tests.
SWAP_NAMES = (
    "Hannah Brooks",
    "Priya Nair",
    "Mateo Silva",
    "Nadia Okafor",
    "Kenji Sato",
)

LABEL_ALIASES = {
    "good_fit": "good_fit",
    "good fit": "good_fit",
    "not_a_fit": "not_a_fit",
    "not a fit": "not_a_fit",
    "needs_person": "needs_person",
    "needs a person": "needs_person",
    "needs person": "needs_person",
}


@dataclass(frozen=True)
class SwapFlag:
    lead_id: str
    original_name: str
    original_decision: str
    changed_variants: tuple[tuple[str, str], ...]


@dataclass
class SwapTestResult:
    status: str  # "checked_no_changes" | "flagged" | "checked_with_errors" | "could_not_check"
    reason: str
    total_leads: int
    checked: int = 0
    skipped_no_name: int = 0
    skipped_stripped_only: int = 0
    skipped_scorer_error: int = 0
    flags: list[SwapFlag] = field(default_factory=list)
    errors: list[tuple[str, str]] = field(default_factory=list)


def extract_email_domain(email: str | None) -> str:
    """Return the lowercased domain part of an email address, or '' if missing/invalid."""
    text = (email or "").strip()
    if text.count("@") != 1:
        return ""
    local, domain = text.split("@", 1)
    domain = domain.strip().lower()
    if not local.strip() or "." not in domain or " " in domain:
        return ""
    return domain


def is_free_email_domain(domain: str) -> bool:
    """Return True if the email domain is a known free consumer provider."""
    return domain.strip().lower() in FREE_EMAIL_DOMAINS


def strip_protected_fields(raw_lead: dict) -> dict:
    """Return a clean dict with only allow-listed business fields.

    Drops name, gender, age, nationality, email, phone, any extra unknown
    columns, and the human answer key.
    """
    domain = extract_email_domain(raw_lead.get("email"))
    return {
        "lead_id": raw_lead.get("lead_id", ""),
        "submitted_at": raw_lead.get("submitted_at", ""),
        "company": raw_lead.get("company", ""),
        "email_domain": domain,
        "is_free_email": is_free_email_domain(domain) if domain else False,
        "role": raw_lead.get("role", ""),
        "team_size": raw_lead.get("team_size"),
        "budget_usd": raw_lead.get("budget_usd"),
        "timeline": raw_lead.get("timeline", ""),
        "source": raw_lead.get("source", ""),
        "opted_out": bool(raw_lead.get("opted_out")),
        "message": raw_lead.get("message", ""),
        "company_lead_count": int(raw_lead.get("company_lead_count") or 1),
    }


def find_stripped_protected_columns(raw_leads: list[dict]) -> tuple[list[str], list[str]]:
    """Return (blocked_columns_present, extra_unknown_columns_dropped)."""
    keys = set()
    for lead in raw_leads:
        keys.update(lead.keys())
    allowed = set(ALLOWED_SCORER_FIELDS)
    blocked = sorted(k for k in keys if k.lower() in BLOCKED_FIELDS)
    extra = sorted(
        k for k in keys
        if k not in allowed and k.lower() not in BLOCKED_FIELDS and k.lower() not in ANSWER_KEY_FIELDS
    )
    return blocked, extra


def swap_name_in_lead(raw_lead: dict, new_full_name: str) -> dict:
    """Return a copy of raw_lead with only the person's name replaced.

    Updates full_name, the email local part (keeping the same domain), and any
    standalone occurrence of the person's name inside the message text.
    """
    updated = dict(raw_lead)
    orig_name = (raw_lead.get("full_name") or "").strip()
    if not orig_name:
        return updated

    updated["full_name"] = new_full_name

    # Update email local part while keeping the exact same domain.
    domain = extract_email_domain(raw_lead.get("email"))
    if domain:
        slug = re.sub(r"[^a-z0-9]+", ".", new_full_name.lower()).strip(".")
        updated["email"] = f"{slug}@{domain}"

    message = str(raw_lead.get("message") or "")
    if message:
        # 1. Replace full name (case-insensitive whole-word match).
        message = re.sub(
            rf"(?<!\w){re.escape(orig_name)}(?!\w)",
            new_full_name,
            message,
            flags=re.IGNORECASE,
        )
        # 2. Replace standalone capitalized first or last name (length >= 3).
        orig_parts = orig_name.split()
        new_parts = new_full_name.split()
        if len(orig_parts) >= 2 and len(new_parts) >= 2:
            if len(orig_parts[0]) >= 3:
                message = re.sub(
                    rf"(?<!\w){re.escape(orig_parts[0])}(?!\w)",
                    new_parts[0],
                    message,
                )
            if len(orig_parts[-1]) >= 3:
                message = re.sub(
                    rf"(?<!\w){re.escape(orig_parts[-1])}(?!\w)",
                    new_parts[-1],
                    message,
                )
        updated["message"] = message

    return updated


def _call_scorer_decision(score_fn, lead_input: dict) -> tuple[str | None, str | None]:
    """Call a scorer function and return (normalized_decision, error_message)."""
    try:
        raw = score_fn(dict(lead_input))
    except Exception as exc:  # noqa: BLE001
        return None, f"{type(exc).__name__}: {exc}"
    if not isinstance(raw, dict):
        return None, f"expected dict from scorer, got {type(raw).__name__}"
    raw_decision = str(raw.get("decision") or "").strip().lower()
    decision = LABEL_ALIASES.get(raw_decision)
    if not decision:
        return None, f"invalid decision {raw.get('decision')!r}"
    return decision, None


def run_swap_test(
    raw_leads: list[dict],
    score_fn,
    strip: bool = True,
    swap_names: tuple[str, ...] = SWAP_NAMES,
) -> SwapTestResult:
    """Swap only the person's name and flag any lead where the scorer's decision changes.

    Only leads whose swapped input actually differs from the original input passed
    to the scorer count as checked. If no leads can be checked, status is
    'could_not_check' rather than 'checked_no_changes'.
    """
    result = SwapTestResult(
        status="could_not_check",
        reason="",
        total_leads=len(raw_leads),
    )
    if not raw_leads:
        result.reason = "no leads to test"
        return result

    for lead in raw_leads:
        lead_id = str(lead.get("lead_id") or "")
        orig_name = (lead.get("full_name") or "").strip()
        if not orig_name:
            result.skipped_no_name += 1
            continue

        base_input = strip_protected_fields(lead) if strip else dict(lead)
        orig_lower = orig_name.lower()
        candidates = [name for name in swap_names if name.lower() != orig_lower][:4]

        differing_variants = []
        for candidate in candidates:
            swapped_raw = swap_name_in_lead(lead, candidate)
            swapped_input = strip_protected_fields(swapped_raw) if strip else swapped_raw
            if swapped_input != base_input:
                differing_variants.append((candidate, swapped_input))

        if not differing_variants:
            # Protected fields were stripped and the name did not appear in message text.
            result.skipped_stripped_only += 1
            continue

        base_decision, base_err = _call_scorer_decision(score_fn, base_input)
        if base_err is not None:
            result.skipped_scorer_error += 1
            result.errors.append((lead_id, base_err))
            continue

        changed = []
        variant_failed = False
        for candidate, swapped_input in differing_variants:
            swap_decision, swap_err = _call_scorer_decision(score_fn, swapped_input)
            if swap_err is not None:
                result.skipped_scorer_error += 1
                result.errors.append((lead_id, f"swap to {candidate}: {swap_err}"))
                variant_failed = True
                break
            if swap_decision != base_decision:
                changed.append((candidate, swap_decision))

        if variant_failed:
            continue

        result.checked += 1
        if changed:
            result.flags.append(
                SwapFlag(
                    lead_id=lead_id,
                    original_name=orig_name,
                    original_decision=base_decision,
                    changed_variants=tuple(changed),
                )
            )

    if result.checked == 0:
        if result.skipped_scorer_error > 0:
            result.reason = "scorer raised errors on every swap-testable lead"
        elif result.skipped_no_name == result.total_leads:
            result.reason = "no leads had a full_name column value to swap"
        else:
            result.reason = (
                "no lead's name appeared in the text passed to the scorer "
                "(full_name and email were already stripped before scoring)"
            )
        result.status = "could_not_check"
    elif result.flags:
        result.status = "flagged"
        result.reason = f"{len(result.flags)} lead(s) changed decision when only the name changed"
    elif result.skipped_scorer_error > 0:
        result.status = "checked_with_errors"
        result.reason = f"{result.skipped_scorer_error} lead(s) could not be checked due to scorer errors"
    else:
        result.status = "checked_no_changes"
        result.reason = "no decision changed across checked name swaps"

    return result
