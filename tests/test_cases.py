"""Golden tests: every bundled example case must produce its documented verdicts."""

import unittest

from groundcheck.cases import evaluate_case, load_cases


class BundledCases(unittest.TestCase):
    def test_there_are_at_least_three_cases(self):
        ids = {c.id for c in load_cases()}
        self.assertTrue({"supported", "unsupported", "in_between"} <= ids)

    def test_each_case_matches_expectations(self):
        for case in load_cases():
            with self.subTest(case=case.id):
                _, failures = evaluate_case(case)
                self.assertEqual(failures, [])


if __name__ == "__main__":
    unittest.main()
