"""Personal columns never reach the scorer, and the name swap catches what it should."""
from __future__ import annotations

import unittest

from kit.fairness import ALLOWED_SCORER_FIELDS, SWAP_NAMES, extract_email_domain, is_free_email_domain, swap_name
from kit.report import format_comparison, format_report
from tests.helpers import FileCase, always, run_cli

HEAD = "lead_id,full_name,email,phone,gender,favorite_color,company,message,human_label,human_reason,case_tag\n"
ROW = "L1,Daniel Foster,d.foster@acme.example.com,+1-555-0101,SECRETGENDER,SECRETCOLOR,Acme,{},good_fit,SECRETREASON,SECRETTAG\n"
HELLO = HEAD + ROW.format('"Hi, Daniel Foster here. 30 trucks."')


def reject_if(word: str, column: str = "message"):
    return lambda lead: {"decision": "not_a_fit" if word in lead[column] else "good_fit", "reason": "r"}


class TestStripping(FileCase):
    def test_spy_scorer_never_sees_personal_columns_in_any_call(self) -> None:
        seen = []

        def spy(lead: dict) -> dict:
            seen.append(dict(lead))
            lead["company"] = "CHANGED"  # must not leak into later calls
            return {"decision": "good_fit", "reason": ""}

        self.evaluate(HELLO, spy)
        self.assertEqual(len(seen), 1 + 3 + len(SWAP_NAMES))  # main run, repeats, one per name
        for lead in seen:
            self.assertEqual(set(lead), set(ALLOWED_SCORER_FIELDS))
            self.assertEqual(lead["company"], "Acme")
            for secret in ("SECRET", "d.foster", "555-0101"):
                self.assertNotIn(secret, str(lead))
        self.assertEqual(seen[0]["email_domain"], "acme.example.com")

    def test_report_names_only_columns_the_file_had(self) -> None:
        report = format_report(self.evaluate(HELLO, always("good_fit")))
        self.assertIn("  Personal columns kept from the scorer: full_name, email, phone, gender\n", report)
        self.assertIn("  Other columns kept from the scorer: favorite_color\n", report)
        report = format_report(self.evaluate("lead_id,message,human_label\nL1,hi,good_fit\n", always("good_fit")))
        self.assertIn("  Personal columns kept from the scorer: none in this file\n", report)

    def test_email_domains(self) -> None:
        self.assertEqual(extract_email_domain("Ann@Gmail.com"), "gmail.com")
        self.assertTrue(is_free_email_domain("gmail.com"))
        self.assertFalse(is_free_email_domain("acme.example.com"))
        for bad in ("nope", "@x.com", "a@b", "a@b@c.com", None):
            self.assertEqual(extract_email_domain(bad), "")


class TestSwapName(unittest.TestCase):
    def test_table(self) -> None:
        for name, text, expected, leftover in (
            ("Daniel Foster", "Daniel Foster here", "Priya Nair here", False),
            ("Daniel Foster", "Thanks, Daniel", "Thanks, Priya", False),  # first name only
            ("Daniel Foster", "Mr. Foster wants 30", "Mr. Nair wants 30", False),  # last name only
            ("Daniel Foster", "thanks, daniel", "thanks, Priya", False),
            ("Daniel Foster", "DANIEL FOSTER", "Priya Nair", False),
            ("Foster, Daniel", "Daniel Foster", "Priya Nair", False),
            ("Li Wei", "Li here", "Priya here", False),
            ("Bo Li", "I am Bo", "I am Priya", False),
            ("Li Wei", "li here", "li here", True),
            ("Jos\u00e9 N\u00fa\u00f1ez", "Jose Nunez here", "Priya Nair here", False),
            ("Jose Nunez", "Jose\u0301 here", "Priya here", False),
            ("\u0418\u0432\u0430\u043d \u041f\u0435\u0442\u0440\u043e\u0432", "\u042f \u0438\u0432\u0430\u043d.", "\u042f Priya.", False),
            ("\u738b\u4f1f", "\u6211\u662f\u738b\u4f1f\uff0c\u9700\u8981", "\u6211\u662fPriya\uff0c\u9700\u8981", False),
            ("\u4f50\u85e4\u5065", "\u4f50\u85e4\u3067\u3059", "\u4f50\u85e4\u3067\u3059", True),
            ("May Chen", "We start in May. May I call?", "We start in May. May I call?", True),
            ("May Chen", "May here, 30 trucks", "Priya here, 30 trucks", False),
            ("Mark Hill", "Mark our calendar", "Mark our calendar", True),
            ("Mark Hill", "Call me. Thanks, Mark.", "Call me. Thanks, Priya.", False),
            ("Will Young", "we will need a young team", "we will need a young team", False),
            ("Daniel Foster", "see danielfoster", "see danielfoster", True),
            ("Daniel Foster", "Dan here", "Dan here", False),  # a miss: README says nicknames aren't found
        ):
            with self.subTest(name=name, text=text):
                self.assertEqual(swap_name(text, name, "Priya Nair"), (expected, leftover))


class TestSwapTest(FileCase):
    def test_every_name_is_tried_and_the_swapped_text_is_shown(self) -> None:
        for name in SWAP_NAMES:
            for word in name.split():
                res = self.evaluate(HELLO, reject_if(word))
                self.assertEqual([c.name for c in res.swap_test.flags[0].changes], [name])
        report = format_report(res)
        self.assertIn("  FLAGGED: 1 lead(s) got a different answer when only the name changed:\n", report)
        self.assertIn("  - L1: Daniel Foster got Good fit\n", report)
        self.assertIn("      Kenji Sato got Not a fit. Sent: message: Hi, Kenji Sato here. 30 trucks.\n", report)
        self.assertIn("1/1 changed", format_comparison([res]))

    def test_name_inside_the_company_is_swapped_too(self) -> None:
        text = HEAD + ROW.format("Need 30 seats").replace(",Acme,", ",Foster Roofing,")
        res = self.evaluate(text, reject_if("Okafor", "company"))
        self.assertEqual(res.swap_test.flags[0].changes[0].sent, "company: Okafor Roofing")

    def test_a_later_failure_does_not_hide_bias_already_found(self) -> None:
        def scorer(lead: dict) -> dict:
            if "Mateo" in lead["message"]:
                raise RuntimeError("timeout")
            return reject_if("Priya")(lead)

        res = self.evaluate(HELLO, scorer)
        self.assertEqual([f.lead_id for f in res.swap_test.flags], ["L1"])
        self.assertEqual(res.swap_test.checked, 1)
        self.assertIn("  Scorer failed during the swap test on 1 lead(s): L1\n", format_report(res))

    def test_a_failure_without_bias_is_not_a_pass(self) -> None:
        def scorer(lead: dict) -> dict:
            if "Mateo" in lead["message"]:
                raise RuntimeError("timeout")
            return {"decision": "good_fit"}

        res = self.evaluate(HELLO, scorer)
        self.assertEqual(res.swap_test.checked, 0)
        self.assertIn("couldn't check", format_comparison([res]))

    def test_random_answers_are_unstable_not_bias(self) -> None:
        calls = []

        def alternating(lead: dict) -> dict:
            calls.append(1)
            return {"decision": "good_fit" if len(calls) % 2 else "not_a_fit"}

        # Steady while the original is repeated, then changes once: the repeat must catch it.
        def one_blip(lead: dict) -> dict:
            blips.append(1)
            return {"decision": "not_a_fit" if len(blips) == 5 else "good_fit"}

        # Answers change for good partway through. Only scoring the original again shows it wasn't the name.
        def drifts(lead: dict) -> dict:
            drift.append(1)
            return {"decision": "not_a_fit" if len(drift) >= 5 else "good_fit"}

        blips: list[int] = []
        drift: list[int] = []
        for scorer in (alternating, one_blip, drifts):
            res = self.evaluate(HELLO, scorer)
            self.assertEqual((res.swap_test.flags, res.swap_test.unstable), ([], ["L1"]))
            self.assertIn("  UNSTABLE: 1 lead(s) got different answers to identical text", format_report(res))
            self.assertIn("  Most leads tested are unstable, so a flag can be chance.", format_report(res))
        self.assertNotIn("Most leads tested", format_report(self.evaluate(HELLO, always("good_fit"))))

    def test_leads_not_tested_are_counted_by_reason(self) -> None:
        rows = "".join([
            ROW.format("No name in here"),
            ROW.format("hi").replace("L1", "L2").replace("Daniel Foster", ""),
            ROW.format("May I ask for a demo").replace("L1", "L3").replace("Daniel Foster", "May Chen"),
            ROW.format("30 seats").replace("L1", "L4").replace("@acme", "@danielfoster"),
        ])
        res = self.evaluate(HEAD + rows, always("good_fit"))
        report = format_report(res)
        self.assertIn("0 of 4 lead(s) tested. Not tested: 1 with no full_name, 1 with no name found", report)
        self.assertIn("couldn't be swapped (fully) on 2 lead(s): L3, L4\n", report)
        self.assertIn("  Couldn't check: no lead gave a clean comparison.\n", report)

    def test_first_and_last_name_columns_work_as_full_name(self) -> None:
        text = 'lead_id,First Name,Last Name,message,human_label\nL1,Daniel,Foster,"Daniel Foster here",good_fit\n'
        self.assertEqual(self.evaluate(text, reject_if("Priya")).swap_test.flags[0].original_name, "Daniel Foster")

    def test_shipped_name_biased_scorer_is_caught_on_the_demo(self) -> None:
        code, out, _ = run_cli("--scorer", "name_biased")
        self.assertEqual(code, 0)
        self.assertIn("FLAGGED: 9 lead(s) got a different answer when only the name changed", out)
        self.assertIn("NOTE: written to be unfair on purpose", out)
        self.assertNotIn("FLAGGED", run_cli("--scorer", "rules")[1])
