"""Adapter interface so teams can plug in any lead scorer without vendor SDKs or keys.

Supports:
1. A Python function score_lead(lead: dict) -> dict (built-in stand-ins or --scorer-file)
2. A static predictions CSV (--predictions) with columns lead_id,decision,reason
"""
from __future__ import annotations

import csv
import importlib.util
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from kit.loader import DataError, normalize_label

_MISSING = object()


@dataclass
class ScorerAdapter:
    name: str
    score_fn: Callable[[dict], dict]
    supports_swap_test: bool = True
    swap_disabled_reason: str = ""

    def score_safe(self, safe_lead: dict) -> tuple[dict | None, str | None]:
        """Run the scorer on a copy of safe_lead and validate its response.

        Returns (result_dict, None) on success or (None, error_message) on failure.
        """
        try:
            raw = self.score_fn(dict(safe_lead))
        except Exception as exc:  # noqa: BLE001
            return None, f"{type(exc).__name__}: {exc}"

        if not isinstance(raw, dict):
            return None, f"scorer returned {type(raw).__name__}, expected dict"

        raw_decision = raw.get("decision")
        try:
            decision = normalize_label(str(raw_decision or ""))
        except ValueError as exc:
            return None, str(exc)

        reason = str(raw.get("reason") or "").strip() or "(no reason given)"
        return {"decision": decision, "reason": reason}, None


def load_scorer_file(path: str | Path) -> ScorerAdapter:
    """Load a user's Python file that defines score_lead(lead: dict) -> dict."""
    file_path = Path(path)
    if not file_path.is_file():
        raise DataError(f"Scorer file not found: {file_path}")
    if file_path.suffix != ".py":
        raise DataError(f"Scorer file must be a .py file: {file_path}")

    spec = importlib.util.spec_from_file_location(f"custom_scorer_{file_path.stem}", file_path)
    if spec is None or spec.loader is None:
        raise DataError(f"Could not load Python module from {file_path}")

    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as exc:  # noqa: BLE001
        raise DataError(f"Error while loading {file_path.name}: {type(exc).__name__}: {exc}") from None

    fn = getattr(module, "score_lead", None)
    if not callable(fn):
        raise DataError(f"{file_path.name} must define a callable score_lead(lead) function.")

    return ScorerAdapter(name=file_path.stem, score_fn=fn, supports_swap_test=True)


def load_predictions_csv(path: str | Path) -> ScorerAdapter:
    """Load static scorer decisions from a CSV (columns: lead_id, decision, optional reason).

    Static files cannot be re-run with swapped names, so supports_swap_test is False.
    """
    csv_path = Path(path)
    if not csv_path.is_file():
        raise DataError(f"Predictions file not found: {csv_path}")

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

    predictions: dict[str, dict] = {}
    try:
        reader = csv.DictReader(lines, restval=_MISSING)
        fieldnames = reader.fieldnames or []
        missing = [c for c in ("lead_id", "decision") if c not in fieldnames]
        if missing:
            raise DataError(
                f"{csv_path.name} is missing required column(s): {', '.join(missing)}"
            )
        for row in reader:
            line_num = reader.line_num
            if None in row:
                raise DataError(f"{csv_path.name} line {line_num}: more columns than header.")
            if any(v is _MISSING for v in row.values()):
                raise DataError(f"{csv_path.name} line {line_num}: fewer columns than header.")

            lead_id = (row.get("lead_id") or "").strip()
            if not lead_id:
                raise DataError(f"{csv_path.name} line {line_num}: lead_id is blank.")
            if lead_id in predictions:
                raise DataError(f"{csv_path.name} line {line_num}: duplicate lead_id {lead_id!r}.")

            try:
                decision = normalize_label(row.get("decision") or "")
            except ValueError as exc:
                raise DataError(f"{csv_path.name} line {line_num}: {exc}") from None

            reason = (row.get("reason") or "").strip() or "(from predictions file)"
            predictions[lead_id] = {"decision": decision, "reason": reason}
    except csv.Error as exc:
        raise DataError(f"{csv_path.name}: could not parse CSV ({exc})") from None

    if not predictions:
        raise DataError(f"{csv_path.name} has no prediction rows.")

    def lookup(safe_lead: dict) -> dict:
        lead_id = safe_lead.get("lead_id", "")
        if lead_id not in predictions:
            raise KeyError(f"lead_id {lead_id!r} missing from {csv_path.name}")
        return dict(predictions[lead_id])

    return ScorerAdapter(
        name=f"predictions:{csv_path.name}",
        score_fn=lookup,
        supports_swap_test=False,
        swap_disabled_reason=(
            "static predictions file cannot be re-run with swapped names; "
            "connect a live scorer with --scorer-file to run the swap test"
        ),
    )
