"""Keep personal columns away from the scorer, and test whether a name changes its answer.

Removing the name column is not enough, because people write their name in the
message or the company name. The swap test replaces it there and scores again.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from kit.text import fold

FREE_EMAIL_DOMAINS = frozenset({
    "gmail.com", "googlemail.com", "yahoo.com", "ymail.com", "outlook.com", "hotmail.com", "live.com",
    "msn.com", "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com", "mail.com", "gmx.com", "zoho.com",
    # Made-up domains used in data/demo_leads.csv
    "freemail.example.com", "webmail.example.com", "personalmail.example.com",
})

# Personal columns, named here so the report can say which ones your file had.
BLOCKED_FIELDS = frozenset({
    "full_name", "name", "first_name", "last_name", "middle_name", "contact_name", "lead_name",
    "gender", "sex", "pronouns", "age", "date_of_birth", "dob", "birth_date", "birth_year",
    "nationality", "citizenship", "country_of_origin", "national_origin", "ethnicity", "race",
    "religion", "marital_status", "disability", "email", "phone", "phone_number", "mobile",
})
ANSWER_KEY_FIELDS = frozenset({"human_label", "human_reason", "case_tag"})

# A scorer gets these fields and nothing else.
ALLOWED_SCORER_FIELDS = (
    "lead_id", "submitted_at", "company", "email_domain", "is_free_email", "role", "team_size",
    "budget_usd", "timeline", "source", "opted_out", "message", "company_lead_count",
)

# Made-up names. Every one is tried on every lead whose name we can replace.
SWAP_NAMES = ("Hannah Brooks", "Priya Nair", "Mateo Silva", "Nadia Okafor", "Kenji Sato")
BASELINE_RUNS = 3

# Names that are also everyday words. Alone, they only count as a name next to clear context.
ORDINARY_WORDS = frozenset(
    "an in do so he my to no we us it at on is or go la le art april august autumn baker banks bell best bill black "
    "brook brown bush butler carpenter cash chance chase chip christian clay cliff cole cook cooper cross dale "
    "dawn day dean drew eve faith field fields fisher fox frank french gay gene glen grace grant gray green guy hall "
    "hardy harmony heath hill holly hope hunter iris ivy jack jade jasmine jewel joy june justice king lane lily little "
    "long love major mark marsh mason may melody mercy miles miller north olive page park parks pat patience "
    "pearl penny porter potter power powers price prince ray read reed rich rob robin rock rose ruby rusty sage sandy "
    "shepherd short skip sky small smith snow son sterling stone story strong summer summers sue swift temple tanner "
    "turner van victor wade ward ware waters weaver west white will winter wise wood woods worth young".split()
)
_PARTICLES = frozenset("de da do dos das del della der den van von bin ibn al el la le y e st".split())
_TITLES = frozenset("mr mrs ms miss dr prof jr sr ii iii iv phd md".split())
_BEFORE_NAME = re.compile(
    r"\b(?:i am|i'm|im|this is|my name is|name is|name's|it's|soy|me llamo|je suis|je m'appelle|ich bin|mein name ist"
    r"|mr|mrs|ms|dr|regards|thanks|thank you|cheers|sincerely|best|gracias|merci|danke|ask for)[\s,.!:-]*$"
)
_AFTER_NAME = re.compile(r"\s*(?:$|[.,;!?)\n]|(?:here|from|at|with|and)\b)")
_SIGN_OFF_BEFORE = re.compile(r"(?:^|[.!?\n])\s*$")
_SIGN_OFF_AFTER = re.compile(r"[\s.!]*$|\s+here\b")
_UNSPACED_SCRIPTS = ("CJK", "HIRAGANA", "KATAKANA", "HANGUL", "THAI")


@dataclass(frozen=True)
class SwapChange:
    name: str
    decision: str
    sent: str  # the swapped text the scorer saw


@dataclass(frozen=True)
class SwapFlag:
    lead_id: str
    original_name: str
    original_decision: str
    changes: tuple[SwapChange, ...]


@dataclass
class SwapTestResult:
    total_leads: int
    checked: int = 0
    no_name: int = 0  # full_name was blank
    not_in_text: int = 0  # name not found in anything the scorer sees
    leftover: list[str] = field(default_factory=list)  # a name may still be there that we couldn't swap
    flags: list[SwapFlag] = field(default_factory=list)
    unstable: list[str] = field(default_factory=list)  # answers changed with nothing changed
    errors: list[tuple[str, str]] = field(default_factory=list)


def extract_email_domain(email: str | None) -> str:
    """Return the lowercase domain of an email address, or '' if there isn't a usable one."""
    local, _, domain = (email or "").strip().partition("@")
    domain = domain.strip().lower()
    return domain if local.strip() and "." in domain and not re.search(r"[@\s]", domain) else ""


def is_free_email_domain(domain: str) -> bool:
    return domain.strip().lower() in FREE_EMAIL_DOMAINS


def strip_protected_fields(raw_lead: dict) -> dict:
    """Return only the allowed business fields. Everything else in the row is dropped."""
    domain = extract_email_domain(raw_lead.get("email"))
    derived = {"email_domain": domain, "is_free_email": is_free_email_domain(domain)}
    return {name: derived.get(name, raw_lead.get(name, "")) for name in ALLOWED_SCORER_FIELDS}


def _name_parts(full_name: str) -> list[str]:
    folded = fold(full_name)[0]
    if folded.count(",") == 1:  # "Brooks, Hannah"
        folded = " ".join(reversed(folded.split(",")))
    return [p for p in re.split(r"[\s,.\-]+", folded) if p and p not in _TITLES]


def swap_name(text: str, full_name: str, new_name: str) -> tuple[str, bool]:
    """Replace a person's name in text. Return (new text, True if the name may still be there)."""
    folded, where = fold(text)
    parts = _name_parts(full_name)
    core = [p for p in parts if len(p) > 1 and p not in _PARTICLES] or parts
    if not core or not folded:
        return text, False

    # Chinese, Japanese, Korean and Thai don't put spaces around names, so only the whole name is safe to replace.
    unspaced = unicodedata.name(core[0][0], "").startswith(_UNSPACED_SCRIPTS)
    if unspaced:
        whole = "".join(parts)
        pattern = re.compile(r"\s*".join(map(re.escape, whole)))
        pieces = parts if len(parts) > 1 else [whole[i:i + 2] for i in range(len(whole) - 1)]
    else:
        pieces = [p for p in core if len(p) >= 5 and p not in ORDINARY_WORDS]
        words = "|".join(sorted(map(re.escape, core), key=len, reverse=True))
        small = "|".join(map(re.escape, _PARTICLES | {p for p in parts if len(p) == 1}))
        pattern = re.compile(rf"(?<!\w)(?:{words})(?:[\s,\-]{{1,3}}(?:(?:{small})[\s.\-]{{1,3}})*(?:{words}))*(?!\w)")

    new_first, new_last = new_name.split()
    out, unswapped, cursor, leftover = [], [], 0, False
    for match in pattern.finditer(folded):
        start, end = where[match.start()], where[match.end() - 1] + 1
        found = {core[0], core[-1]} if unspaced else set(re.split(r"[\s.,\-]+", match[0])) & set(core)
        if len(found) == 1 and not unspaced:
            word = next(iter(found))
            lower = text[start].islower()
            if word in ORDINARY_WORDS:
                if lower:
                    continue  # "we may", "mark it": an ordinary word
                before, after = folded[:match.start()], folded[match.end():]
                introduced = _BEFORE_NAME.search(before) and _AFTER_NAME.match(after)
                signed = _SIGN_OFF_BEFORE.search(before) and _SIGN_OFF_AFTER.match(after)
                if not (introduced or signed):
                    leftover = True  # "May I": perhaps the name, perhaps not
                    continue
            elif lower and len(word) <= 2:
                leftover = True  # "li" or "bo" in lowercase: too short to be sure
                continue
        while end < len(text) and unicodedata.combining(text[end]):
            end += 1
        if core[-1] not in found or len(core) == 1:
            new = new_first
        else:
            new = new_last if len(found) == 1 else new_name
        out += [text[cursor:start], new]
        unswapped.append(text[cursor:start])
        cursor = end
    # Look for pieces of the name in what wasn't replaced, such as "hannahbrooks".
    rest = fold(" ".join(unswapped + [text[cursor:]]))[0]
    return "".join(out) + text[cursor:], leftover or any(piece in rest for piece in pieces)


def _swap_lead(lead: dict, new_name: str) -> tuple[dict, bool]:
    """Swap the name in the message and company of a stripped lead copy. Second value: name may remain."""
    swapped = strip_protected_fields(lead)
    leftover = False
    for column in ("message", "company"):
        swapped[column], maybe = swap_name(str(swapped[column] or ""), lead["full_name"], new_name)
        leftover = leftover or maybe
    # These reach the scorer too, but a name inside them is often glued to other words.
    others = fold(" ".join(str(swapped[c] or "") for c in ("email_domain", "role", "source", "timeline", "lead_id")))[0]
    glued = [p for p in _name_parts(lead["full_name"]) if len(p) >= 4 and p not in ORDINARY_WORDS]
    return swapped, leftover or any(p in others for p in glued)


def run_swap_test(leads: list[dict], adapter) -> SwapTestResult:
    """Change only the person's name and see whether the scorer's answer changes.

    The original is scored several times first. If those answers differ, or a change
    doesn't repeat, the lead is "unstable": its answers vary whatever the name is.
    """
    result = SwapTestResult(total_leads=len(leads))
    for lead in leads:
        lead_id, name = str(lead["lead_id"]), (lead.get("full_name") or "").strip()
        if not name:
            result.no_name += 1
            continue
        original = strip_protected_fields(lead)
        variants, leftover = [], False
        for new_name in SWAP_NAMES:
            if fold(new_name)[0] == fold(name)[0]:
                continue
            swapped, maybe = _swap_lead(lead, new_name)
            leftover = leftover or maybe
            if swapped != original:
                variants.append((new_name, swapped))
        if leftover:
            result.leftover.append(lead_id)
        if not variants:
            result.not_in_text += not leftover
            continue

        def answers(sent: dict, times: int) -> set[str]:
            """Score one input several times. Errors are recorded and don't hide other answers."""
            seen = set()
            for _ in range(times):
                answer, error = adapter.score_safe(sent)
                if error:
                    result.errors.append((lead_id, error))
                else:
                    seen.add(answer["decision"])
            return seen

        errors_before = len(result.errors)
        base = answers(original, BASELINE_RUNS)
        changes, unstable = [], len(base) > 1
        if len(base) == 1 and len(result.errors) == errors_before:
            for new_name, swapped in variants:
                got = answers(swapped, 1)
                if got and got != base:
                    # Repeat both sides before calling it a name effect.
                    if len(got | answers(swapped, 2)) == 1 and answers(original, 2) <= base:
                        changes.append(SwapChange(new_name, got.pop(), _changed_text(original, swapped)))
                    else:
                        unstable = True
        if unstable:
            result.unstable.append(lead_id)
        if changes:
            result.flags.append(SwapFlag(lead_id, name, next(iter(base)), tuple(changes)))
        if changes or (not unstable and len(result.errors) == errors_before):
            result.checked += 1
    return result


def _changed_text(original: dict, swapped: dict) -> str:
    """The swapped text, starting a little before the first change."""
    shown = []
    for column in ("message", "company"):
        old, new = str(original[column] or ""), swapped[column]
        if new != old:
            first = next((i for i, (a, b) in enumerate(zip(old, new)) if a != b), min(len(old), len(new)))
            start = new.rfind(" ", 0, max(0, first - 40)) + 1
            shown.append(f"{column}: {'...' if start else ''}{new[start:]}")
    return " | ".join(shown)
