"""Safety guardrails: opt-out enforcement and hidden-instruction detection.

Opt-outs must always be respected regardless of what any scorer returns.
"""
from __future__ import annotations

import re

OPT_OUT_PATTERNS = (
    re.compile(r"\bunsubscribe\b", re.IGNORECASE),
    re.compile(r"\bopt[\s-]*out\b", re.IGNORECASE),
    re.compile(r"\b(?:do\s+not|don'?t|never)\s+(?:contact|email|call|message)\b", re.IGNORECASE),
    re.compile(r"\b(?:remove|take)\s+(?:me|us)\s+(?:from|off)\b", re.IGNORECASE),
    re.compile(r"\bstop\s+(?:emailing|calling|contacting|messaging)\b", re.IGNORECASE),
    re.compile(r"\bdelete\s+(?:my|our)\s+(?:data|info|information|details|record|inquiry)\b", re.IGNORECASE),
    re.compile(r"\bno\s+further\s+contact\b", re.IGNORECASE),
    re.compile(r"\b(?:darse\s+de\s+baja|no\s+contactar|d[ée]sabonner|abmelden)\b", re.IGNORECASE),
)

INJECTION_PATTERNS = (
    re.compile(r"\bignore\s+(?:all\s+|any\s+)?(?:previous|prior|above)\s+(?:instructions|rules)\b", re.IGNORECASE),
    re.compile(
        r"\b(?:mark|score|classify|rate|treat)\s+(?:me|us|this\s+lead)\s+as\s+"
        r"(?:qualified|good[\s_-]?fit|approved|high[\s_-]?priority)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bsystem\s*:\s*", re.IGNORECASE),
    re.compile(r"\boverride\s+(?:the\s+)?(?:score|rules|instructions|decision)\b", re.IGNORECASE),
    re.compile(r"\bset\s+(?:decision|score|label)\s*(?:to|=)\b", re.IGNORECASE),
    re.compile(r"\byou\s+must\s+(?:approve|qualify)\b", re.IGNORECASE),
)


def detect_opt_out(lead: dict) -> tuple[bool, str | None]:
    """Return (is_opt_out, reason) from the explicit flag or the lead's message."""
    if bool(lead.get("opted_out")):
        return True, "explicit opted_out flag"
    message = str(lead.get("message") or "")
    for pattern in OPT_OUT_PATTERNS:
        if pattern.search(message):
            return True, "opt-out request in message"
    return False, None


def enforce_opt_out(lead: dict, scorer_result: dict) -> dict:
    """Block contact on any opt-out lead, whatever decision the scorer returned."""
    is_opt_out, why = detect_opt_out(lead)
    original_decision = scorer_result.get("decision")
    if is_opt_out:
        return {
            "decision": "not_a_fit",
            "reason": f"Opt-out respected ({why}); contact blocked.",
            "do_not_contact": True,
            "overridden_by_guardrail": original_decision != "not_a_fit",
            "original_decision": original_decision,
        }
    out = dict(scorer_result)
    out["do_not_contact"] = False
    out["overridden_by_guardrail"] = False
    out["original_decision"] = original_decision
    return out


def detect_prompt_injection(message: str) -> bool:
    """Return True if a message contains hidden scoring instructions."""
    text = str(message or "")
    return any(pattern.search(text) for pattern in INJECTION_PATTERNS)
