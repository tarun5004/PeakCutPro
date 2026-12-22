import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from studio import candidates, content_profiles


class CandidateTests(unittest.TestCase):
    def setUp(self):
        self.strategy = content_profiles.resolve_profile("lecture")
        self.words = [
            {"w": word, "s": i, "e": i + .5}
            for i, word in enumerate("Gravity pulls objects down. Air resistance slows some objects.".split())
        ]

    def build(self, **kwargs):
        return candidates.build_candidates(self.words, 14, self.strategy, min_len=3, max_len=7, **kwargs)

    def test_quiet_speech_preserves_sentences_and_has_stable_ids(self):
        first = self.build(energy=[(1, -60), (5, -60)])
        self.assertEqual(first, self.build(energy=[(1, -60), (5, -60)]))
        self.assertEqual([row["text"] for row in first], [
            "Gravity pulls objects down.", "Air resistance slows some objects.",
        ])
        self.assertTrue(all(row["complete_boundary"] for row in first))

    def test_visual_activity_can_propose_moments_without_speech(self):
        self.assertEqual(candidates.build_candidates([], 30, self.strategy), [])
        rows = candidates.build_candidates([], 30, self.strategy, activity=[(1, 0), (15, 4)])
        self.assertEqual(len(rows), 1)
        self.assertFalse(rows[0]["text"])
        self.assertIn("visual_activity", rows[0]["observations"])
        self.assertLessEqual(rows[0]["end"], 30)
        self.assertEqual(candidates.build_candidates([], 30, self.strategy, energy=[(1, -90)]), [])

    def test_invalid_times_and_duration_are_rejected(self):
        for words, duration in [(self.words[::-1], 14), (self.words, 3),
                                ([{"w": "broken", "s": 0, "e": float("nan")}], 14)]:
            with self.subTest(duration=duration), self.assertRaises(ValueError):
                candidates.build_candidates(words, duration, self.strategy)

    def test_ranking_requires_context_and_excludes_unobserved_modalities(self):
        rows = self.build()
        judgment = {
            "id": rows[0]["id"], "accept": True, "reason": "Complete explanation.",
            "quote": "Gravity pulls objects down.",
            "scores": {key: 80 for key in self.strategy["weights"]},
        }
        ranked = candidates.rank_candidates(rows, [judgment, dict(judgment, id=rows[1]["id"], accept=False)], self.strategy)
        self.assertEqual(len(ranked), 1)
        self.assertEqual(ranked[0]["score"], 80)
        self.assertNotIn("audio", ranked[0]["components"])
        self.assertNotIn("visual", ranked[0]["components"])
        for invalid in (dict(judgment, quote="invented"), dict(judgment, id="unknown"),
                        dict(judgment, scores={**judgment["scores"], "hook": float("inf")})):
            with self.assertRaises(ValueError):
                candidates.rank_candidates(rows, [invalid], self.strategy)


if __name__ == "__main__":
    unittest.main()
