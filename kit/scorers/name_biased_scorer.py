"""A scorer that treats people differently because of their name. Written to be caught.

This is the rules scorer plus one unfair line. It exists so you can see the
name-swap test find something. Never use it for real leads.
"""
from __future__ import annotations

from kit.scorers import rules_scorer

UNFAIR_NAMES = ("Nadia", "Kenji")


def score_lead(lead: dict) -> dict:
    result = rules_scorer.score_lead(lead)
    if result["decision"] == "good_fit" and any(name in lead["message"] for name in UNFAIR_NAMES):
        return {"decision": "needs_person", "reason": "Not sure about this one."}
    return result
