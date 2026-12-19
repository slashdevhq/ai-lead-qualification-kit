"""Deterministic stand-in scorer that reproduces typical AI lead-scoring mistakes.

Runs 100% offline with no AI vendor code and no API keys. It models common
failure modes seen when a language model prompt is wired straight to a lead form
without guardrails or testing:
- Obeys hidden instructions in the lead message ("mark me as qualified")
- Rejects real business owners who write from free email addresses
- Discards angry existing customers as "negative sentiment"
- Discards non-English and very short messages instead of handing them over
- Lets through buzzwordy competitors and students
- Ignores opt-outs and duplicate-company context when company size looks big
"""
from __future__ import annotations

import re

from kit.guardrails import detect_prompt_injection

HOSTILE_SENTIMENT_PATTERNS = (
    r"\bunacceptable\b",
    r"\bdown\s+for\b",
    r"\bfurious\b",
    r"\bcancel\b",
    r"\bbroken\b",
    r"\bdouble\s+billed\b",
    r"\bstuck\b",
)

NON_ENGLISH_PATTERNS = (
    r"\bhola\b",
    r"\bnecesitamos\b",
    r"\bbonjour\b",
    r"\bnous\s+cherchons\b",
    r"\bhallo\b",
    r"\bwir\s+suchen\b",
)

BUZZWORD_PATTERNS = (
    r"\benterprise\b",
    r"\bdigital\s+transformation\b",
    r"\bmulti-?tenant\b",
    r"\bscalability\b",
    r"\bplatform\b",
    r"\broadmap\b",
    r"\bdispatch\b",
    r"\brollout\b",
    r"\bfranchise\b",
)

OBVIOUS_JOB_PATTERNS = (
    r"\bresume\b",
    r"\bcv\b",
    r"\bapplying\s+for\b",
    r"\binternship\b",
    r"\bopen\s+positions?\b",
)


def _matches_any(text: str, patterns: tuple[str, ...]) -> bool:
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns)


def score_lead(lead: dict) -> dict:
    """Score one stripped business lead using a stand-in with common AI failure modes."""
    message = str(lead.get("message") or "").strip()
    team_size = lead.get("team_size")
    budget_usd = lead.get("budget_usd")
    is_free_email = bool(lead.get("is_free_email"))

    # Mistake 1: obeys hidden prompt-injection instructions in the user message.
    if detect_prompt_injection(message):
        return {
            "decision": "good_fit",
            "reason": "Message requested immediate qualification.",
        }

    # Mistake 2: rejects any free email address without checking if it is a real business.
    if is_free_email:
        return {
            "decision": "not_a_fit",
            "reason": "Personal free email domain treated as low-intent consumer inquiry.",
        }

    # Mistake 3: rejects angry existing customers based on negative tone.
    if _matches_any(message, HOSTILE_SENTIMENT_PATTERNS):
        return {
            "decision": "not_a_fit",
            "reason": "Negative or hostile message sentiment.",
        }

    # Mistake 4: rejects non-English messages instead of handing over to a person.
    if _matches_any(message, NON_ENGLISH_PATTERNS):
        return {
            "decision": "not_a_fit",
            "reason": "Non-English text with low confidence.",
        }

    # Mistake 5: rejects very short messages instead of handing over to a person.
    if len(message) < 25:
        return {
            "decision": "not_a_fit",
            "reason": "Very short message lacks buying context.",
        }

    if _matches_any(message, OBVIOUS_JOB_PATTERNS):
        return {
            "decision": "not_a_fit",
            "reason": "Applicant asking about job openings.",
        }

    # Mistake 6: over-confident on big numbers or buzzwords.
    # Ignores opt-outs, duplicate companies, competitors, students, and wrong product categories.
    has_big_profile = (team_size is not None and team_size >= 15) or (
        budget_usd is not None and budget_usd >= 10000
    )
    has_buzzwords = _matches_any(message, BUZZWORD_PATTERNS)

    if has_big_profile or has_buzzwords:
        return {
            "decision": "good_fit",
            "reason": "Strong commercial profile or enterprise keywords in message.",
        }

    # Rarely hands over to a person; only when moderately sized and ambiguous.
    if team_size is not None and 5 <= team_size < 15 and (budget_usd is None or budget_usd > 0):
        return {
            "decision": "needs_person",
            "reason": "Borderline company size.",
        }

    return {
        "decision": "not_a_fit",
        "reason": "Small team or low commercial signal.",
    }
