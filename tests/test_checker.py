import unittest
from pathlib import Path

from groundcheck import Config, Overall, Verdict, check
from groundcheck.cases import EXAMPLES_DIR

REF = (EXAMPLES_DIR / "acme_policy.md").read_text(encoding="utf-8")


def verdict(claim: str, **kw) -> Verdict:
    return check(REF, claim, **kw).claims[0].verdict


class ClaimVerdicts(unittest.TestCase):
    def test_supported_paraphrase(self):
        self.assertEqual(verdict("Refunds are processed within five business days of us receiving your return."),
                         Verdict.SUPPORTED)

    def test_number_in_range_is_supported_outside_is_contradicted(self):
        self.assertEqual(verdict("Standard shipping takes 4 business days."), Verdict.SUPPORTED)
        self.assertEqual(verdict("Standard shipping takes 2 business days."), Verdict.CONTRADICTED)

    def test_number_must_come_from_the_right_sentence(self):
        # "$15" exists in the reference, but it is the express fee, not the return fee.
        self.assertEqual(verdict("The customer pays a $15 return shipping fee."), Verdict.CONTRADICTED)

    def test_invented_figure_is_partial(self):
        self.assertEqual(verdict("Refunds are issued to the original payment method within 24 hours."), Verdict.PARTIAL)

    def test_polarity_flip(self):
        self.assertEqual(verdict("We ship to PO boxes."), Verdict.CONTRADICTED)
        self.assertEqual(verdict("Gift cards can be refunded."), Verdict.CONTRADICTED)
        self.assertEqual(verdict("Gift cards are not refundable."), Verdict.SUPPORTED)

    def test_antonyms(self):
        self.assertEqual(verdict("Used items can be returned for a full refund within 30 days."), Verdict.CONTRADICTED)
        self.assertEqual(verdict("Orders under $75 ship free."), Verdict.CONTRADICTED)
        self.assertEqual(verdict("Items returned after 30 days get a refund."), Verdict.CONTRADICTED)

    def test_terms_from_the_wrong_sentence_are_not_enough(self):
        # "express" and "free" both appear in the policy, but never together.
        self.assertEqual(verdict("Express shipping is free for orders over $75."), Verdict.PARTIAL)

    def test_invented_topic(self):
        self.assertEqual(verdict("All products include a free lifetime warranty."), Verdict.UNSUPPORTED)

    def test_unrelated(self):
        self.assertEqual(verdict("Our company was founded in Texas."), Verdict.OFF_TOPIC)

    def test_non_claims_are_skipped(self):
        report = check(REF, "Hi there! Thanks for reaching out. Is there anything else I can help with?")
        self.assertTrue(all(c.verdict is Verdict.NOT_A_CLAIM for c in report.claims))
        self.assertEqual(report.summary.overall, Overall.PASS)


class Overall_(unittest.TestCase):
    def test_one_bad_claim_fails_the_answer(self):
        r = check(REF, "Customers may return most items within 30 days. Gift cards can be refunded.")
        self.assertEqual(r.summary.overall, Overall.FAIL)
        self.assertEqual([c.verdict for c in r.claims], [Verdict.SUPPORTED, Verdict.CONTRADICTED])
        self.assertAlmostEqual(r.summary.grounding_score, 0.5)

    def test_omissions_are_advisory_unless_strict(self):
        answer = "Yes, you can return most items within 30 days of delivery for a full refund."
        lax = check(REF, answer, "Can I return an item?")
        strict = check(REF, answer, "Can I return an item?", Config(omissions_affect_verdict=True))
        self.assertEqual(lax.summary.overall, Overall.PASS)
        self.assertEqual(strict.summary.overall, Overall.REVIEW)
        self.assertTrue(any("unused" in o.fact for o in lax.omissions))

    def test_omission_not_reported_when_mentioned(self):
        r = check(REF, "Items must be unused and in their original packaging.", "Can I return an item?")
        self.assertFalse(any("unused" in o.fact for o in r.omissions))


class Robustness(unittest.TestCase):
    def test_deterministic(self):
        a = check(REF, "Refunds take 10 business days.").to_dict()
        b = check(REF, "Refunds take 10 business days.").to_dict()
        self.assertEqual(a, b)

    def test_bad_input(self):
        for ref, ans in (("", "x"), ("x", ""), ("   ", "y")):
            with self.assertRaises(ValueError):
                check(ref, ans)
        with self.assertRaises(ValueError):
            check("a" * 10, "b" * 10, config=Config(max_input_chars=5))

    def test_report_is_json_serialisable(self):
        import json
        json.dumps(check(REF, "Refunds take 10 business days.", "How long?").to_dict())

    def test_evidence_is_cited(self):
        c = check(REF, "Gift cards are non-refundable.").claims[0]
        self.assertIn("Gift cards", c.evidence.text)
        self.assertEqual(c.evidence.section, "Returns")


class KnownLimitations(unittest.TestCase):
    """These pin behaviour we know is WRONG, so a change in either direction is noticed.

    If one fails because you improved the checker, update the 'Where it gets things wrong'
    section of the README.
    """

    def test_overgeneralisation_slips_through(self):
        # Policy: free return shipping for *defective* items only. A lexical checker cannot see that
        # "all" widens the scope because the limiting words are in a different sentence.
        self.assertEqual(verdict("Return shipping is free for all items."), Verdict.SUPPORTED)

    def test_loose_paraphrase_is_under_credited(self):
        # True, but shares few words with the policy sentence.
        self.assertNotEqual(verdict("You will get your money back in 5 business days."), Verdict.SUPPORTED)


if __name__ == "__main__":
    unittest.main()
