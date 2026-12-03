"""Unit test asserting zero regressions on the offline place-matching golden eval."""

import sys
import unittest
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from eval_matching import evaluate  # noqa: E402


class MatchingEvalTest(unittest.TestCase):
    def test_golden_matching_eval_has_zero_false_accepts_and_full_accuracy(self):
        summary = evaluate()
        self.assertGreaterEqual(summary["total"], 10)
        self.assertEqual(summary["falseAccepts"], 0, summary["failures"])
        self.assertEqual(summary["failures"], [])
        self.assertEqual(summary["acceptPrecision"], 1.0)
        self.assertEqual(summary["acceptRecall"], 1.0)


if __name__ == "__main__":
    unittest.main()
