"""Example custom scorer adapter.

Copy this file, fill in your own rules or model call, and run:

    python3 evaluate.py --scorer-file path/to/my_scorer.py

What `lead` contains (name, email, phone and other personal columns are removed):
    lead_id, submitted_at, company, email_domain, is_free_email, role,
    team_size, budget_usd, timeline, source, opted_out, message,
    company_lead_count

`message` and `company` arrive as written, so they can still hold a name, phone
number or email address. Think about that before sending them to an outside model.

What `score_lead` must return:
    {
        "decision": "good_fit" | "not_a_fit" | "needs_person",
        "reason": "Short plain-English explanation"
    }

Do not put API keys in this file or commit them to git.
"""
from __future__ import annotations

from kit.guardrails import check_opt_out, detect_prompt_injection


def score_lead(lead: dict) -> dict:
    """Example starter scorer you can replace with your own rules or model call."""
    # Check for opt-outs before calling any model.
    # This misses many requests; don't rely on it to block contact.
    opt_out, why = check_opt_out(lead)
    if opt_out == "opt_out":
        return {"decision": "not_a_fit", "reason": f"Opt-out ({why})."}
    if opt_out == "possible":
        return {"decision": "needs_person", "reason": "Possible opt-out: a person should check."}

    message = str(lead.get("message") or "").strip()

    # Don't obey hidden instructions inside a lead's message.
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
