"""Read CSV files without changing them, and stop on anything that would be silently misread."""
from __future__ import annotations

import csv
import difflib
import io
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from kit.fairness import BLOCKED_FIELDS, extract_email_domain, is_free_email_domain

VALID_LABELS = ("good_fit", "not_a_fit", "needs_person")
REQUIRED_COLUMNS = ("lead_id", "message", "human_label")
STANDARD_COLUMNS = REQUIRED_COLUMNS + (
    "submitted_at", "full_name", "email", "phone", "company", "role", "team_size",
    "budget_usd", "timeline", "source", "opted_out", "human_reason", "case_tag",
)
# Other spellings that mean exactly the same thing.
ALIASES = {
    "opt_out": "opted_out",
    "optout": "opted_out",
    "optedout": "opted_out",
    "unsubscribed": "opted_out",
    "do_not_contact": "opted_out",
    "dnc": "opted_out",
    "name": "full_name",
    "contact_name": "full_name",
    "lead_name": "full_name",
}
# Column names that probably mean a standard column. The user decides, so we stop and ask.
LOOKALIKES = {
    "budget": "budget_usd",
    "employees": "team_size",
    "headcount": "team_size",
    "company_size": "team_size",
    "company_name": "company",
    "organization": "company",
    "job_title": "role",
    "title": "role",
    "email_address": "email",
    "label": "human_label",
}
_OPT_OUT_HEADER = re.compile(
    r"opt(?:ed|s)?_?(?:out|in)(?:_|$)|unsub|subscrib|subscription_status|consent|do_?not_|(?:^|_)(?:dnc|dnd)(?:_|$)|suppress"
    r"|no_(?:contact|e?mail|call|text|sms)|block_?list|black_?list"
)
# Names that may or may not hold opt-outs. The report says they weren't checked.
MAYBE_OPT_OUT_HEADER = re.compile(r"status|preference|marketing|removed?(?:_|$)|newsletter|permission|communication")
_COMPANY_SUFFIX = re.compile(r"\b(?:inc|llc|ltd|corp|co|company|group)\b$", re.IGNORECASE)


class DataError(Exception):
    """A problem in an input file that the user can fix."""


@dataclass
class LoadedLeads:
    path: Path
    labeled: list[dict] = field(default_factory=list)
    skipped: list[tuple[int, str, str]] = field(default_factory=list)  # (line, lead_id, reason)
    total_rows: int = 0
    columns: list[str] = field(default_factory=list)  # normalized headers that were in the file


def normalize_header(raw: str) -> str:
    """'Opted Out', 'Opted_Out', ' opted-out' and 'optedOut' all become 'opted_out'."""
    text = unicodedata.normalize("NFKC", raw or "").strip()
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", "_", text)
    return re.sub(r"[\W_]+", "_", text).strip("_").lower()


def normalize_label(raw: str) -> str:
    """Turn 'Good fit', 'good-fit' or 'GOOD_FIT' into good_fit, and so on."""
    key = normalize_header((raw or "").lower())
    key = {"needs_a_person": "needs_person"}.get(key, key)
    if key in VALID_LABELS:
        return key
    raise ValueError(f"invalid label {raw!r}; expected good_fit, not_a_fit, or needs_person")


def read_rows(path: Path, required: tuple[str, ...], aliases: dict[str, str]) -> tuple[list[str], list[tuple[int, dict]]]:
    """Return (normalized headers, [(line number, row)]) from a UTF-8 CSV, or raise DataError."""
    if not path.is_file():
        raise DataError(f"File not found: {path}")
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise DataError(f"{path.name} is not valid UTF-8. Save it again as 'CSV UTF-8'.") from None
    except OSError as exc:
        raise DataError(f"Could not read {path}: {exc.strerror or exc}") from None

    # strict=True makes an unclosed quote an error. Without it, the quote swallows the leads below it.
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    rows: list[tuple[int, dict]] = []
    try:
        raw_headers = next(reader, None)
        if not raw_headers:
            raise DataError(f"{path.name} is empty or has no header row.")
        headers = [aliases.get(h, h) for h in map(normalize_header, raw_headers)]
        for name, count in Counter(headers).items():
            if count > 1:
                same = [raw for raw, header in zip(raw_headers, headers) if header == name]
                raise DataError(f"{path.name} has more than one column for {name or 'a blank header'}: {same}. Keep one.")
        missing = [name for name in required if name not in headers]
        if missing:
            raise DataError(f"{path.name} is missing required column(s): {', '.join(missing)}")

        seen: set[str] = set()
        for cells in reader:
            if not cells:
                continue
            where = f"{path.name} line {reader.line_num}"
            if len(cells) != len(headers):
                more = "more" if len(cells) > len(headers) else "fewer"
                raise DataError(f"{where}: row has {more} columns than the header.")
            row = dict(zip(headers, (cell.strip() for cell in cells)))
            if not row["lead_id"]:
                raise DataError(f"{where}: lead_id is blank.")
            if row["lead_id"] in seen:
                raise DataError(f"{where}: duplicate lead_id {row['lead_id']!r}.")
            seen.add(row["lead_id"])
            rows.append((reader.line_num, row))
    except csv.Error as exc:
        raise DataError(
            f"{path.name} line {reader.line_num}: could not read the CSV ({exc}). Look for a quote mark that is never closed."
        ) from None
    if not rows:
        raise DataError(f"{path.name} has no rows under the header.")
    return headers, rows


def _check_headers(headers: list[str], path: Path) -> None:
    """Stop on a column that looks important but would otherwise be ignored."""
    for header in headers:
        if header in STANDARD_COLUMNS:
            continue
        if _OPT_OUT_HEADER.search(header):
            raise DataError(
                f"{path.name}: column {header!r} looks like an opt-out or consent column, but the kit can't tell what "
                "yes means in it. In a copy of the file, rename it to opted_out (yes = do not contact) or remove it."
            )
        if header in BLOCKED_FIELDS:
            continue
        close = difflib.get_close_matches(header, STANDARD_COLUMNS, n=1, cutoff=0.8)
        guess = LOOKALIKES.get(header) or (close[0] if close else None)
        if guess and guess not in headers:
            raise DataError(
                f"{path.name}: column {header!r} looks like {guess!r} but isn't recognized, so it would be ignored. "
                "In a copy of the file, rename it or remove it."
            )


def _whole_number(raw: str, column: str, where: str) -> int | None:
    if not raw:
        return None
    try:
        value = int(raw.replace(",", "").replace("$", "").strip())
    except ValueError:
        raise DataError(f"{where}: {column} {raw!r} is not a whole number") from None
    if value < 0:
        raise DataError(f"{where}: {column} {raw!r} cannot be negative")
    return value


def _yes_no(raw: str, column: str, where: str) -> bool:
    text = raw.lower()
    if text in ("", "no", "n", "false", "0"):
        return False
    if text in ("yes", "y", "true", "1"):
        return True
    raise DataError(f"{where}: {column} {raw!r} must be yes/no, true/false, or blank")


def _company_key(lead: dict) -> str | None:
    """A key shared by leads from one company, or None when we can't tell."""
    domain = extract_email_domain(lead["email"])
    if domain and not is_free_email_domain(domain):
        return f"domain:{domain}"
    name = " ".join(re.sub(r"[\W_]+", " ", lead["company"].lower()).split())
    return f"company:{_COMPANY_SUFFIX.sub('', name).strip() or name}" if name else None


def load_leads_csv(path: str | Path) -> LoadedLeads:
    """Read and check a CSV of leads. Rows without a human_label are returned as skipped."""
    csv_path = Path(path)
    headers, rows = read_rows(csv_path, REQUIRED_COLUMNS, ALIASES)
    _check_headers(headers, csv_path)

    loaded = LoadedLeads(path=csv_path, total_rows=len(rows), columns=headers)
    leads = []
    for line, row in rows:
        where = f"{csv_path.name} line {line}"
        lead: dict = {column: "" for column in STANDARD_COLUMNS} | row
        if not lead["full_name"]:
            lead["full_name"] = " ".join(filter(None, (row.get("first_name"), row.get("last_name"))))
        lead["team_size"] = _whole_number(lead["team_size"], "team_size", where)
        lead["budget_usd"] = _whole_number(lead["budget_usd"], "budget_usd", where)
        lead["opted_out"] = _yes_no(lead["opted_out"], "opted_out", where)
        if lead["human_label"]:
            try:
                lead["human_label"] = normalize_label(lead["human_label"])
            except ValueError as exc:
                raise DataError(f"{where}: {exc}") from None
            loaded.labeled.append(lead)
        else:
            loaded.skipped.append((line, lead["lead_id"], "blank human_label"))
        leads.append(lead)

    # Count across every row, labeled or not, so a second lead from one company is noticed.
    keys = [_company_key(lead) for lead in leads]
    counts = Counter(key for key in keys if key)
    for lead, key in zip(leads, keys):
        lead["company_lead_count"] = counts[key] if key else 1

    if not loaded.labeled:
        raise DataError(f"{csv_path.name} has {loaded.total_rows} row(s), but none have a human_label yet.")
    return loaded
