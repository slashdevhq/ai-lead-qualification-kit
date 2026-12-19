"""Shared helpers: small CSV files in a temp folder, and the command line run in-process."""
from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

import evaluate
from kit.adapter import ScorerAdapter
from kit.loader import load_leads_csv
from kit.metrics import evaluate_scorer

ROOT = Path(__file__).resolve().parent.parent
DEMO_CSV = ROOT / "data" / "demo_leads.csv"


def always(decision: str, reason: str = "test"):
    return lambda lead: {"decision": decision, "reason": reason}


def run_cli(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = evaluate.main([str(a) for a in argv])
    return code, out.getvalue(), err.getvalue()


class FileCase(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)

    def write(self, name: str, text: str) -> Path:
        path = self.tmp / name
        path.write_text(text, encoding="utf-8")
        return path

    def evaluate(self, csv_text: str, score_fn, costs=None):
        loaded = load_leads_csv(self.write("leads.csv", csv_text))
        return evaluate_scorer(loaded, ScorerAdapter("test", score_fn), costs)
