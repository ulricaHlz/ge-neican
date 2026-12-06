import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

from editorial_scoring import classify_scores, score_event


class EditorialScoringTests(unittest.TestCase):
    def test_scores_both_axes_with_declared_components(self):
        result = score_event(
            immediate={
                "material_change": 5,
                "strategic_relevance": 4,
                "affected_scope": 3,
                "urgency": 2,
                "information_gain": 1,
            },
            longitudinal={
                "topic_continuity": 5,
                "trend_signal": 4,
                "baseline_value": 3,
                "revisitability": 2,
                "counterfactual_value": 1,
            },
        )
        self.assertEqual(result["immediate_score"], 66)
        self.assertEqual(result["longitudinal_score"], 70)
        self.assertEqual(result["display_level"], "B")
        self.assertNotIn("verification", result)

    def test_classification_boundaries_are_deterministic(self):
        cases = [
            ((80, 20), "A"),
            ((70, 75), "A"),
            ((60, 20), "B"),
            ((50, 65), "B"),
            ((40, 10), "C"),
            ((10, 50), "C"),
            ((39, 49), "exclude"),
        ]
        for scores, expected in cases:
            with self.subTest(scores=scores):
                self.assertEqual(classify_scores(*scores), expected)

    def test_rejects_missing_or_out_of_range_components(self):
        valid = {
            "material_change": 1,
            "strategic_relevance": 1,
            "affected_scope": 1,
            "urgency": 1,
            "information_gain": 1,
        }
        longitudinal = {
            "topic_continuity": 1,
            "trend_signal": 1,
            "baseline_value": 1,
            "revisitability": 1,
            "counterfactual_value": 1,
        }
        with self.assertRaisesRegex(ValueError, "missing components"):
            score_event({k: v for k, v in valid.items() if k != "urgency"}, longitudinal)
        with self.assertRaisesRegex(ValueError, "0 through 5"):
            score_event(dict(valid, urgency=6), longitudinal)
        with self.assertRaisesRegex(ValueError, "0 through 100"):
            classify_scores(101, 50)


if __name__ == "__main__":
    unittest.main()
