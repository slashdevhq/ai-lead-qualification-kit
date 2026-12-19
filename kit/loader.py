"""Load and validate a CSV of human-labeled leads without modifying any files."""
from __future__ import annotations

import csv
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from kit.fairness import LABEL_ALIASES, extract_email_domain, is_free_email_domain

VALID_LABELS = ("good_fit", "not_a_fit", "needs_person")
REQUIRED_COLUMNS = ("lead_id", "message", "human_label")
STANDARD_TEXT_COLUMNS = (
    "submitted_at",
    "full_name",
    "email",
    "phone",
    "company",
    "role",
    "timeline",
    "source",
    "human_reason",
    "case_tag",
)

_MISSING = object()
_COMPANY_SUFFIX_RE = re.compile(r"\b(?:inc|llc|ltd|corp|co|company|group)\b$", re.IGNORECASE)


class DataError(Exception):
    """A problem in an input CSV file that the user can fix."""


@dataclass
class LoadedLeads:
    path: Path
    labeled: list[dict] = field(default_factory=list)
    skipped: list[tuple[int, str, str]] = field(default_factory=list)  # (line_num, lead_id, reason)
    total_rows: int = 0


def normalize_label(raw: str) -> str:
    """Normalize a human or scorer label to good_fit, not_a_fit, or needs_person."""
    key = (raw or "").strip().lower()
    if key in LABEL_ALIASES:
        return LABEL_ALIASES[key]
    raise ValueError(f"invalid label {raw!r}; expected good_fit, not_a_fit, or needs_person")


def _parse_optional_int(raw: str, column: str, path: Path, line_num: int) -> int | None:
    text = (raw or "").strip()
    if not text:
        return None
    cleaned = text.replace(",", "").replace("$", "").strip()
    try:
        value = int(cleaned)
    except ValueError:
        raise DataError(
            f"{path.name} line {line_num}: {column} {raw!r} is not a whole number"
        ) from None
    if value < 0:
        raise DataError(
            f"{path.name} line {line_num}: {column} {raw!r} cannot be negative"
        )
    return value


def _parse_bool(raw: str, column: str, path: Path, line_num: int) -> bool:
    text = (raw or "").strip().lower()
    if text in ("", "no", "false", "0"):
        return False
    if text in ("yes", "true", "1"):
        return True
    raise DataError(
        f"{path.name} line {line_num}: {column} {raw!r} must be yes/no, true/false, or blank"
    )


def _company_key(company: str, email: str) -> str | None:
    """Return a normalized key for detecting multiple leads from one company."""
    domain = extract_email_domain(email)
    if domain and not is_free_email_domain(domain):
        return f"domain:{domain}"
    cleaned = re.sub(r"[^a-z0-9\s]+", " ", (company or "").lower())
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return None
    stripped = _COMPANY_SUFFIX_RE.sub("", cleaned).strip()
    return f"company:{stripped or cleaned}"


def load_leads_csv(path: str | Path) -> LoadedLeads:
    """Read a UTF-8 CSV of leads, validate rows, and compute company_lead_count.

    Rows with a blank human_label are returned in LoadedLeads.skipped so the
    report can state clearly that they were not checked.
    """
    csv_path = Path(path)
    if not csv_path.is_file():
        raise DataError(f"File not found: {csv_path}")

    try:
        raw_text = csv_path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise DataError(
            f"{csv_path.name} is not valid UTF-8. Save it again as 'CSV UTF-8'."
        ) from None
    except OSError as exc:
        raise DataError(f"Could not read {csv_path}: {exc.strerror or exc}") from None

    lines = raw_text.splitlines(keepends=True)
    if not lines:
        raise DataError(f"{csv_path.name} is empty.")

    try:
        reader = csv.DictReader(lines, restval=_MISSING)
        fieldnames = reader.fieldnames or []
        if not fieldnames:
            raise DataError(f"{csv_path.name} has no header row.")

        cleaned_headers = [h.strip() for h in fieldnames if h is not None]
        if len(cleaned_headers) != len(set(cleaned_headers)):
            raise DataError(f"{csv_path.name} has duplicate column names in the header.")

        missing = [col for col in REQUIRED_COLUMNS if col not in fieldnames]
        if missing:
            raise DataError(
                f"{csv_path.name} is missing required column(s): {', '.join(missing)}"
            )

        all_parsed: list[tuple[int, dict, bool]] = []  # (line_num, lead_dict, has_label)
        seen_ids: set[str] = set()

        for row in reader:
            line_num = reader.line_num
            if None in row:
                raise DataError(
                    f"{csv_path.name} line {line_num}: row has more columns than the header."
                )
            if any(v is _MISSING for v in row.values()):
                raise DataError(
                    f"{csv_path.name} line {line_num}: row has fewer columns than the header."
                )

            lead_id = (row.get("lead_id") or "").strip()
            if not lead_id:
                raise DataError(f"{csv_path.name} line {line_num}: lead_id is blank.")
            if lead_id in seen_ids:
                raise DataError(
                    f"{csv_path.name} line {line_num}: duplicate lead_id {lead_id!r}."
                )
            seen_ids.add(lead_id)

            lead: dict = {k: (v or "").strip() for k, v in row.items()}
            lead["lead_id"] = lead_id
            for col in STANDARD_TEXT_COLUMNS:
                lead.setdefault(col, "")
            lead["message"] = (row.get("message") or "").strip()
            lead["team_size"] = _parse_optional_int(row.get("team_size", ""), "team_size", csv_path, line_num)
            lead["budget_usd"] = _parse_optional_int(row.get("budget_usd", ""), "budget_usd", csv_path, line_num)
            lead["opted_out"] = _parse_bool(row.get("opted_out", ""), "opted_out", csv_path, line_num)

            raw_label = (row.get("human_label") or "").strip()
            if not raw_label:
                lead["human_label"] = ""
                all_parsed.append((line_num, lead, False))
            else:
                try:
                    lead["human_label"] = normalize_label(raw_label)
                except ValueError as exc:
                    raise DataError(f"{csv_path.name} line {line_num}: {exc}") from None
                all_parsed.append((line_num, lead, True))
    except csv.Error as exc:
        raise DataError(f"{csv_path.name}: could not parse CSV ({exc})") from None

    if not all_parsed:
        raise DataError(f"{csv_path.name} has no lead rows.")

    # Count leads per company across all rows in the file so duplicate-company leads are flagged.
    company_keys = [_company_key(item[1].get("company", ""), item[1].get("email", "")) for item in all_parsed]
    counts = Counter(k for k in company_keys if k is not None)

    loaded = LoadedLeads(path=csv_path, total_rows=len(all_parsed))
    for (line_num, lead, has_label), key in zip(all_parsed, company_keys):
        lead["company_lead_count"] = counts[key] if key is not None else 1
        if has_label:
            loaded.labeled.append(lead)
        else:
            loaded.skipped.append((line_num, lead["lead_id"], "blank human_label"))

    if not loaded.labeled:
        raise DataError(
            f"{csv_path.name} has {loaded.total_rows} row(s), but none have a human_label yet."
        )

    return loaded
