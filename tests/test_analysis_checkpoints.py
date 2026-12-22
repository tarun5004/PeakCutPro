import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio import analysis_checkpoints


class AnalysisCheckpoints(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="pc-cp-")
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def run_stage(self, block, identity, action, limit=2):
        return analysis_checkpoints.run(self.folder, block, identity, action, request_limit=limit)

    def test_success_is_reused_and_changed_inputs_cannot_reuse_it(self):
        calls = []

        def run(reserve):
            reserve()
            calls.append("paid")
            return [{"start": 1, "end": 8}], {"tokens": 20, "requests": 1}

        result = self.run_stage(0, ["prompt", 1], run)
        self.assertEqual(self.run_stage(0, ["prompt", 1], run), result)
        self.assertEqual(calls, ["paid"])
        with self.assertRaisesRegex(ValueError, "changed"):
            self.run_stage(0, ["prompt", 2], run)
        self.assertEqual(calls, ["paid"])

    def test_unknown_outcome_cannot_retry_automatically_and_reserves_budget(self):
        def interrupted(reserve):
            reserve()
            raise RuntimeError("connection interrupted")

        with self.assertRaisesRegex(RuntimeError, "connection interrupted"):
            self.run_stage(0, [], interrupted, limit=1)
        with self.assertRaisesRegex(RuntimeError, "unknown"):
            self.run_stage(0, [], interrupted, limit=1)
        with self.assertRaisesRegex(RuntimeError, "budget"):
            self.run_stage(1, [], interrupted, limit=1)

    def test_no_provider_work_does_not_reserve_budget(self):
        self.run_stage(0, [], lambda reserve: ([], {"requests": 0}), limit=1)
        self.assertEqual(self.run_stage(1, [], lambda reserve: (reserve() or [], {"requests": 1}), limit=1),
                         ([], {"requests": 1}))


if __name__ == "__main__":
    unittest.main()
