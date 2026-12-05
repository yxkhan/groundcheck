import unittest

from groundcheck.text import extract_quantities, has_negation, split_claims, split_document, split_sentences


class SentenceSplitting(unittest.TestCase):
    def test_abbreviations_and_decimals_do_not_split(self):
        s = split_sentences("Fees apply, e.g. $7.50 per return. Gift cards are final.")
        self.assertEqual(s, ["Fees apply, e.g. $7.50 per return.", "Gift cards are final."])

    def test_bullets_and_headings(self):
        doc = split_document("# Returns\n- Items must be unused.\n- Gift cards are non-refundable.\n## Shipping\nWe ship daily.")
        self.assertEqual([(x.section, x.text) for x in doc],
                         [("Returns", "Items must be unused."), ("Returns", "Gift cards are non-refundable."),
                          ("Shipping", "We ship daily.")])

    def test_compound_claims_split(self):
        self.assertEqual(len(split_claims("Returns take 5 days and you will get an email; we also call.")), 3)
        self.assertEqual(len(split_claims("Items must be unused and in original packaging.")), 1)


class Quantities(unittest.TestCase):
    def test_range_containment(self):
        ev = extract_quantities("Standard shipping takes 3 to 5 business days.")[0]
        self.assertTrue(ev.contains(extract_quantities("4 business days")[0]))
        self.assertFalse(ev.contains(extract_quantities("2 business days")[0]))

    def test_units_are_distinct(self):
        self.assertFalse(extract_quantities("5 business days")[0].contains(extract_quantities("5 days")[0]))

    def test_number_words_weeks_and_currency(self):
        self.assertTrue(extract_quantities("14 days")[0].contains(extract_quantities("two weeks")[0]))
        self.assertEqual(extract_quantities("a fee of $1,250.50")[0].lo, 1250.5)
        self.assertEqual(extract_quantities("a 30-day window")[0].unit, "day")

    def test_emails_are_not_numbers(self):
        self.assertEqual(extract_quantities("write to help24@acme.com"), [])


class Negation(unittest.TestCase):
    def test_negation_forms(self):
        for text in ("Gift cards are non-refundable.", "You can't return it.", "We do not ship to PO boxes.", "cannot be returned"):
            self.assertTrue(has_negation(text), text)
        self.assertFalse(has_negation("Gift cards are refundable."))


if __name__ == "__main__":
    unittest.main()
