"""Plug in any lead scorer: a Python function, or a CSV of answers you already have."""
from __future__ import annotations

import contextlib
import importlib.util
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from kit.loader import DataError, normalize_label, read_rows


@dataclass
class ScorerAdapter:
    name: str
    score_fn: Callable[[dict], dict]
    live: bool = True  # False: answers from a file, so nothing can be re-run or stripped
    note: str = ""
    prediction_ids: set[str] = field(default_factory=set)

    def score_safe(self, safe_lead: dict) -> tuple[dict | None, str | None]:
        """Run the scorer on a copy of the lead. Return (answer, None) or (None, error message)."""
        try:
            # Anything the scorer prints goes to stderr, so it can't be mistaken for the report.
            with contextlib.redirect_stdout(sys.stderr):
                raw = self.score_fn(dict(safe_lead))
            if not isinstance(raw, dict):
                return None, f"scorer returned {type(raw).__name__}, expected dict"
            decision = normalize_label(str(raw.get("decision") or ""))
            return {"decision": decision, "reason": str(raw.get("reason") or "").strip() or "(no reason given)"}, None
        except (Exception, SystemExit) as exc:  # sys.exit() in a scorer must not end the run
            return None, f"{type(exc).__name__}: {exc}"


def load_scorer_file(path: str | Path) -> ScorerAdapter:
    """Load a Python file that defines score_lead(lead) -> {"decision": ..., "reason": ...}."""
    file_path = Path(path)
    if not file_path.is_file():
        raise DataError(f"Scorer file not found: {file_path}")
    if file_path.suffix != ".py":
        raise DataError(f"Scorer file must be a .py file: {file_path}")

    name = f"custom_scorer_{file_path.stem}"
    spec = importlib.util.spec_from_file_location(name, file_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses in the user's file need this
    try:
        with contextlib.redirect_stdout(sys.stderr):
            spec.loader.exec_module(module)
    except (Exception, SystemExit) as exc:
        raise DataError(f"Error while loading {file_path.name}: {type(exc).__name__}: {exc}") from None

    score_fn = getattr(module, "score_lead", None)
    if not callable(score_fn):
        raise DataError(f"{file_path.name} must define a function called score_lead(lead).")
    return ScorerAdapter(name=file_path.stem, score_fn=score_fn)


def load_predictions_csv(path: str | Path) -> ScorerAdapter:
    """Load answers from a CSV with the columns lead_id, decision and (optional) reason."""
    csv_path = Path(path)
    _headers, rows = read_rows(csv_path, ("lead_id", "decision"), {})
    predictions: dict[str, dict] = {}
    for line, row in rows:
        try:
            decision = normalize_label(row["decision"])
        except ValueError as exc:
            raise DataError(f"{csv_path.name} line {line}: {exc}") from None
        predictions[row["lead_id"]] = {"decision": decision, "reason": row.get("reason") or "(no reason in the file)"}

    def lookup(lead: dict) -> dict:
        if lead["lead_id"] not in predictions:
            raise LookupError(f"no answer for this lead in {csv_path.name}")
        return predictions[lead["lead_id"]]

    return ScorerAdapter(
        name=f"predictions:{csv_path.name}", score_fn=lookup, live=False, prediction_ids=set(predictions)
    )
