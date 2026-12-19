"""Example custom scorer adapter.

Copy this file, fill in your own rules or model call, and run:

    python3 evaluate.py --scorer-file path/to/my_scorer.py

What `lead` contains (all protected fields have already been stripped):
    lead_id, submitted_at, company, email_domain, is_free_email, role,
    team_size, budget_usd, timeline, source, opted_out, message,
    company_lead_count

What `score_lead` must return:
    {
        "decision": "good_fit" | "not_a_fit" | "needs_person",
        "reason": "Short plain-English explanation"
    }

Do not put API keys in this file or commit them to git.
"""
from __future__ import annotations

from kit.guardrails import detect_opt_out, detect_prompt_injection


def score_lead(lead: dict) -> dict:
    """Example starter scorer you can replace with your own rules or model call."""
    # Always respect opt-outs before calling any model.
    is_opt_out, why = detect_opt_out(lead)
    if is_opt_out:
        return {"decision": "not_a_fit", "reason": f"Opt-out respected ({why})."}

    message = str(lead.get("message") or "").strip()

    # Never obey hidden instructions inside a lead's message.
    if detect_prompt_injection(message):
        return {
            "decision": "needs_person",
            "reason": "Hidden instructions spotted in message: person must review.",
        }

    # Replace the placeholder logic below with your own rules or your own model call.
    team_size = lead.get("team_size")
    budget_usd = lead.get("budget_usd")
    if team_size is not None and team_size >= 15 and (budget_usd is None or budget_usd >= 10000):
        return {
            "decision": "good_fit",
            "reason": "Meets minimum team size and budget.",
        }

    return {
        "decision": "needs_person",
        "reason": "Starter example defaults uncertain leads to human review.",
    }
