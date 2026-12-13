from __future__ import annotations

import unittest

from resolve_phase_one_artifact import select_artifact


class SelectPhaseOneArtifactTests(unittest.TestCase):
    def artifact(self, artifact_id: int, repo: str, run: str, attempt: int, expired: bool = False):
        return {
            "id": artifact_id,
            "name": f"regression-segment-1-{repo}-{run}-{attempt}",
            "expired": expired,
        }

    def test_uses_attempt_one_when_phase_one_was_not_rerun(self):
        expected = self.artifact(11, "AspenOps-Agent", "123", 1)
        self.assertEqual(select_artifact([expected], "AspenOps-Agent", "123"), expected)

    def test_uses_latest_existing_phase_one_attempt_not_global_run_attempt(self):
        old = self.artifact(11, "AspenOps-Agent", "123", 1)
        retried = self.artifact(12, "TsaoSciComputation", "123", 2)
        self.assertEqual(select_artifact([old, retried], "AspenOps-Agent", "123"), old)
        self.assertEqual(select_artifact([old, retried], "TsaoSciComputation", "123"), retried)

    def test_ignores_expired_and_other_run_or_repository(self):
        expired = self.artifact(10, "AspenOps-Agent", "123", 2, expired=True)
        wrong_run = self.artifact(11, "AspenOps-Agent", "124", 1)
        wrong_repo = self.artifact(12, "OpenDeepMind_skill", "123", 1)
        good = self.artifact(13, "AspenOps-Agent", "123", 1)
        self.assertEqual(
            select_artifact([expired, wrong_run, wrong_repo, good], "AspenOps-Agent", "123"),
            good,
        )

    def test_fails_closed_when_missing_or_ambiguous(self):
        with self.assertRaises(ValueError):
            select_artifact([], "AspenOps-Agent", "123")
        duplicates = [
            self.artifact(11, "AspenOps-Agent", "123", 1),
            self.artifact(12, "AspenOps-Agent", "123", 1),
        ]
        with self.assertRaises(ValueError):
            select_artifact(duplicates, "AspenOps-Agent", "123")


if __name__ == "__main__":
    unittest.main()
