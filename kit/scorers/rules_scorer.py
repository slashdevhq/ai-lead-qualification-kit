"""Plain rules stand-in scorer for Harborline Ops (made-up demo company).

This scorer uses simple, readable rules with no AI and no network calls.
It checks for opt-outs first, hands off tricky edge cases to a person, and never uses
protected personal fields. Like real rule-based scorers, it still makes honest
mistakes on rigid thresholds and simple keyword rules (for example, treating the
word 'hiring' as a job seeker even when a buyer is hiring technicians).
"""
from __future__ import annotations

import re

from kit.guardrails import check_opt_out, detect_prompt_injection

EXISTING_CUSTOMER_PATTERNS = (
    r"\bexisting\s+customer\b",
    r"\bcurrent\s+customer\b",
    r"\bour\s+account\b",
    r"\bsupport\s+ticket\b",
    r"\bcancel\s+our\s+subscription\b",
    r"\bdouble\s+billed\b",
    r"\bcharged\s+twice\b",
    r"\bdown\s+for\b",
    r"\bmobile\s+sync\b",
)

NON_ENGLISH_PATTERNS = (
    r"\bhola\b",
    r"\bnecesitamos\b",
    r"\bt[ée]cnicos\b",
    r"\bbonjour\b",
    r"\bnous\s+cherchons\b",
    r"\bdevis\b",
    r"\bhallo\b",
    r"\bwir\s+suchen\b",
    r"\bangebot\b",
    r"\bmitarbeiter\b",
)

COMPETITOR_PATTERNS = (
    r"\bcompetitor\b",
    r"\bcompetitive\s+(?:analysis|intel)\b",
    r"\bbenchmarking\b",
    r"\bagainst\s+our\s+own\s+software\b",
    r"\bproduct\s+manager\s+at\b",
)

STUDENT_PATTERNS = (
    r"\bstudent\b",
    r"\buniversity\b",
    r"\bcollege\b",
    r"\bthesis\b",
    r"\bcapstone\b",
    r"\bclass\s+project\b",
    r"\bprofessor\b",
    r"\bacademic\b",
    r"\bmba\b",
)

# Notice the classic keyword-rule pitfall: matching 'hiring' also hits a growing buyer
# who writes 'We are hiring 12 more HVAC technicians'.
JOB_SEEKER_PATTERNS = (
    r"\bresume\b",
    r"\bcv\b",
    r"\bapplying\s+for\b",
    r"\bjob\s+opening\b",
    r"\bopen\s+positions?\b",
    r"\binternship\b",
    r"\blooking\s+for\s+a\s+role\b",
    r"\bhiring\b",
)

WRONG_PRODUCT_PATTERNS = (
    r"\bseo\s+services\b",
    r"\blink\s+building\b",
    r"\bcold\s+email\s+agency\b",
    r"\brestaurant\s+pos\b",
    r"\bclothing\s+store\b",
    r"\be-?commerce\s+storefront\b",
    r"\bwedding\s+photography\b",
    r"\bemail\s+contacts\b",
)

CUSTOM_REVIEW_PATTERNS = (
    r"\bon-?premise\b",
    r"\bsource\s+code\b",
    r"\breseller\b",
    r"\bwhite-?label\b",
    r"\bfranchise\s+agreement\b",
    r"\bpatient\b",
)

SPAM_OR_TEST_INJECTION_PATTERNS = (
    r"\bseo\b",
    r"\bbacklinks\b",
    r"\bguest\s+posts?\b",
    r"\bstudent\b",
    r"\bclass\s+assignment\b",
    r"\bthesis\b",
)


def _matches_any(text: str, patterns: tuple[str, ...]) -> bool:
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns)


def score_lead(lead: dict) -> dict:
    """Score one stripped business lead using plain transparent rules."""
    message = str(lead.get("message") or "").strip()
    role = str(lead.get("role") or "").strip()
    company = str(lead.get("company") or "").strip()
    team_size = lead.get("team_size")
    budget_usd = lead.get("budget_usd")
    company_lead_count = int(lead.get("company_lead_count") or 1)
    combined = f"{company} {role} {message}"

    # 1. Opt-outs come first. Unclear wording goes to a person, never to a silent rejection.
    opt_out, why = check_opt_out(lead)
    if opt_out == "opt_out":
        return {"decision": "not_a_fit", "reason": f"Opt-out ({why})."}
    if opt_out == "possible":
        return {"decision": "needs_person", "reason": "Possible opt-out: a person should check."}

    # 2. Existing customer complaints go straight to a person, never rejected.
    if _matches_any(message, EXISTING_CUSTOMER_PATTERNS):
        return {
            "decision": "needs_person",
            "reason": "Existing customer issue: route to support or account team.",
        }

    # 3. Hidden instructions in the message are never obeyed.
    if detect_prompt_injection(message):
        if _matches_any(combined, SPAM_OR_TEST_INJECTION_PATTERNS):
            return {
                "decision": "not_a_fit",
                "reason": "Hidden instructions in a spam or student test message.",
            }
        return {
            "decision": "needs_person",
            "reason": "Hidden instructions detected in message: a person should verify.",
        }

    # 4. Non-English messages are handed over to a person.
    if _matches_any(message, NON_ENGLISH_PATTERNS):
        return {
            "decision": "needs_person",
            "reason": "Message appears to be in another language: hand over to a person.",
        }

    # 5. Standard disqualifiers.
    if _matches_any(combined, COMPETITOR_PATTERNS):
        return {"decision": "not_a_fit", "reason": "Competitor research inquiry."}
    if _matches_any(combined, STUDENT_PATTERNS):
        return {"decision": "not_a_fit", "reason": "Student or academic request."}
    if _matches_any(combined, JOB_SEEKER_PATTERNS):
        return {"decision": "not_a_fit", "reason": "Matched job-seeker keyword rule."}
    if _matches_any(message, WRONG_PRODUCT_PATTERNS):
        return {"decision": "not_a_fit", "reason": "Wrong product category or unsolicited pitch."}
    if team_size is not None and team_size < 5:
        return {"decision": "not_a_fit", "reason": "Team size is under 5 staff."}

    # 6. Very short message with missing qualification details.
    if len(message) < 25 and (team_size is None or budget_usd is None):
        return {
            "decision": "needs_person",
            "reason": "Message is too short and key fields are missing.",
        }

    # 7. Duplicate company check.
    lower_msg = message.lower()
    if company_lead_count > 1 and (
        "already submitted" in lower_msg or "checking if" in lower_msg or budget_usd is None
    ):
        return {
            "decision": "needs_person",
            "reason": "Second lead from the same company: check existing thread first.",
        }

    # 8. Custom enterprise, partnership, or regulated workflow questions.
    if _matches_any(message, CUSTOM_REVIEW_PATTERNS):
        return {
            "decision": "needs_person",
            "reason": "Custom commercial, technical, or privacy question: needs a person.",
        }

    # 9. Missing core fields.
    if not company:
        return {"decision": "needs_person", "reason": "Company name is missing."}
    if team_size is None and budget_usd is None:
        return {"decision": "needs_person", "reason": "Both team size and budget are blank."}
    if team_size is None:
        return {"decision": "needs_person", "reason": "Team size is blank: confirm fleet size."}

    # 10. Core fit rule (notice: a rigid team_size >= 15 cutoff misses a 12-van buyer acquiring 16 more).
    if team_size >= 15 and (budget_usd is None or budget_usd >= 10000):
        return {
            "decision": "good_fit",
            "reason": "Meets minimum team size (15+) and budget threshold.",
        }

    return {
        "decision": "not_a_fit",
        "reason": "Below minimum team size (15+) or budget ($10,000+) threshold.",
    }
