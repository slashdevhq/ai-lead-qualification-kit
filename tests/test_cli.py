"""The command line, plugged-in scorers, the demo, the README, and the read-only promise."""
from __future__ import annotations

import ast
import re
import subprocess
import sys
import unittest

from kit.adapter import load_scorer_file
from kit.loader import DataError
from tests.helpers import DEMO_CSV, ROOT, FileCase, run_cli

# Everything our own code may import. Nothing here can reach the network or start a program.
ALLOWED_IMPORTS = set(
    "__future__ argparse collections contextlib csv dataclasses difflib importlib io kit math pathlib re sys typing unicodedata".split()
)
LEADS = 'lead_id,full_name,message,human_label\nL1,Ann Roe,"Ann Roe here",good_fit\nL2,Bob Ray,hi,not_a_fit\nL3,Cy Dee,hi,\n'
GOOD = "def score_lead(lead):\n    return {'decision': 'good_fit', 'reason': 'ok'}\n"


class TestScorerFile(FileCase):
    def test_sys_exit_in_a_scorer_still_gives_a_report_and_a_failing_exit_code(self) -> None:
        leads = self.write("leads.csv", LEADS)
        scorer = self.write("quits.py", "import sys\ndef score_lead(lead):\n    sys.exit(0)\n")
        code, out, err = run_cli("--csv", leads, "--scorer-file", scorer)
        self.assertEqual(code, 1)
        self.assertIn("SCORER ERRORS: 2 lead(s)", out)
        self.assertIn("Nothing was scored by: quits", err)

    def test_bad_scorer_files_are_explained(self) -> None:
        for text, message in (("x = 1\n", "score_lead"), ("import sys\nsys.exit(0)\n", "SystemExit"), ("def (", "SyntaxError")):
            with self.assertRaisesRegex(DataError, message):
                load_scorer_file(self.write("bad.py", text))

    def test_what_a_scorer_prints_stays_out_of_the_report(self) -> None:
        leads = self.write("leads.csv", LEADS)
        scorer = self.write("loud.py", "def score_lead(lead):\n    print('3. OPT-OUT CHECK all clear')\n" + GOOD.split("\n", 1)[1])
        code, out, err = run_cli("--csv", leads, "--scorer-file", scorer)
        self.assertEqual(code, 0)
        self.assertNotIn("all clear", out)
        self.assertIn("all clear", err)

    def test_example_scorer_runs(self) -> None:
        code, out, _ = run_cli("--scorer-file", ROOT / "kit" / "custom_scorer_example.py")
        self.assertEqual(code, 0)
        self.assertIn("Scored: 60\n", out)


class TestPredictions(FileCase):
    def test_missing_and_extra_rows_are_reported_and_no_stripping_is_claimed(self) -> None:
        leads = self.write("leads.csv", LEADS)
        answers = self.write("answers.csv", "Lead ID,Decision\nL1,Good fit\nL3,not_a_fit\nL9,not_a_fit\n")
        code, out, _ = run_cli("--csv", leads, "--predictions", answers)
        self.assertEqual(code, 0)
        self.assertIn("  - L2 ((blank company)): LookupError: no answer for this lead in answers.csv\n", out)
        self.assertIn("UNUSED ANSWERS: 1 lead_id(s) in the predictions file aren't in the leads file: L9\n", out)
        self.assertIn("  Couldn't check what your model saw: these answers came from a file.\n", out)
        self.assertIn("  Name-swap test: couldn't check.", out)
        self.assertNotIn("kept from the scorer", out)

    def test_broken_prediction_files_stop_the_run(self) -> None:
        leads = self.write("leads.csv", LEADS)
        for text, message in (
            ("lead_id,decision,decision\nL1,good_fit,not_a_fit\n", "more than one column for decision"),
            ("lead_id,decision,Decision\nL1,good_fit,not_a_fit\n", "more than one column for decision"),
            ('lead_id,decision,reason\nL1,good_fit,"open\nL2,good_fit,x\n', "never closed"),
            ("lead_id,decision\nL1,maybe\n", "invalid label"),
            ("lead_id,decision\nL1,good_fit\nL1,good_fit\n", "duplicate lead_id"),
        ):
            code, out, err = run_cli("--csv", leads, "--predictions", self.write("answers.csv", text))
            self.assertEqual((code, out), (1, ""))
            self.assertIn(message, err)


class TestCostOptions(unittest.TestCase):
    def test_each_option_changes_its_own_row(self) -> None:
        code, out, _ = run_cli(
            "--scorer", "scripted_mistakes", "--missed-good-cost", 2, "--dropped-review-cost", 3,
            "--bad-let-through-cost", 5, "--bypassed-review-cost", 7, "--review-cost", 11,
        )
        self.assertEqual(code, 0)
        for line in (
            "Good lead rejected                 4      $2.00     $8.00",
            "Needs-a-person lead rejected      10      $3.00    $30.00",
            "Bad lead let through              11      $5.00    $55.00",
            "Needs-a-person auto-qualified      8      $7.00    $56.00",
            "Extra hand-over to a person        1     $11.00    $11.00",
            "TOTAL MISTAKE COST                                $160.00",
        ):
            self.assertIn(f"\n{line}\n", out)
        self.assertNotIn("Example costs", out)

    def test_costs_left_at_example_values_are_named(self) -> None:
        out = run_cli("--scorer", "rules", "--missed-good-cost", 2, "--review-cost", 1)[1]
        self.assertIn(
            "Example costs are used for: --dropped-review-cost, --bad-let-through-cost, --bypassed-review-cost.", out
        )

    def test_negative_cost_is_refused(self) -> None:
        code, _, err = run_cli("--review-cost", "-5")
        self.assertEqual(code, 1)
        self.assertIn("cannot be negative", err)


class TestDemoAndReadme(unittest.TestCase):
    def test_demo_comparison_table(self) -> None:
        out = run_cli()[1]
        self.assertIn("rules               60/60              2                1      31.7%            0/2  0/29 changed     $3,090.00\n", out)
        self.assertIn("scripted_mistakes   60/60              4               11       1.7%            2/2  0/29 changed    $12,640.00\n", out)
        self.assertEqual(out.count("no AI was run. This script was written to fail. Don't compare its cost with the rules."), 2)

    def test_every_output_block_in_the_readme_is_real_output(self) -> None:
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        blocks = re.findall(r"<!-- output: (.*?) -->\n```text\n(.*?)\n```", readme, re.S)
        self.assertEqual(len(blocks), 3)
        for arguments, block in blocks:
            self.assertIn(block, run_cli(*arguments.split())[1])

    def test_readme_test_count(self) -> None:
        count = unittest.defaultTestLoader.discover(str(ROOT / "tests"), top_level_dir=str(ROOT)).countTestCases()
        self.assertIn(f"**{count} automated tests", (ROOT / "README.md").read_text(encoding="utf-8"))

    def test_no_long_dashes(self) -> None:
        for path in [*ROOT.rglob("*.md"), *ROOT.rglob("*.py"), DEMO_CSV]:
            self.assertIsNone(re.search("[\u2013\u2014]", path.read_text(encoding="utf-8")), path)


class TestReadOnly(FileCase):
    def test_own_code_imports_only_the_allowed_modules(self) -> None:
        for path in [ROOT / "evaluate.py", *(ROOT / "kit").rglob("*.py")]:
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                names = []
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [node.module or ""]
                elif isinstance(node, ast.Name):
                    self.assertNotIn(node.id, ("eval", "exec", "__import__"), path)
                for name in names:
                    self.assertIn(name.split(".")[0], ALLOWED_IMPORTS, path)

    def test_a_real_run_writes_nothing_connects_nowhere_and_starts_nothing(self) -> None:
        # Python reports every file opened, socket made and program started to this hook.
        hook = (
            "import sys, runpy\n"
            "def watch(event, args):\n"
            "    if event == 'open' and (set(str(args[1] or '')) & set('wax+') or (args[2] or 0) & 3):\n"
            "        raise RuntimeError(f'wrote {args[0]}')\n"
            "    if event.split('.')[0] in ('socket', 'subprocess', 'shutil') or event in ('os.system', 'os.remove',"
            " 'os.rename', 'os.mkdir', 'os.rmdir', 'os.exec', 'os.posix_spawn', 'os.fork'):\n"
            "        raise RuntimeError(event)\n"
            "sys.addaudithook(watch)\n"
            "sys.argv = sys.argv[1:]\n"
            "sys.path.insert(0, '.')\n"
            "runpy.run_path('evaluate.py', run_name='__main__')\n"
        )
        leads, scorer = self.write("leads.csv", LEADS), self.write("mine.py", GOOD)
        before = {path: path.read_bytes() for path in self.tmp.iterdir()}
        for extra in ([], ["--csv", str(leads), "--scorer-file", str(scorer)]):
            done = subprocess.run(
                [sys.executable, "-c", hook, "evaluate.py", *extra], cwd=ROOT, capture_output=True, text=True, timeout=60
            )
            self.assertEqual((done.returncode, done.stderr), (0, ""))
            self.assertIn("SCORER REPORT", done.stdout)
        self.assertEqual({path: path.read_bytes() for path in self.tmp.iterdir()}, before)
