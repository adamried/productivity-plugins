"""Tests for the pre-render invariant scorer.

The scorer's job is to turn four prose invariants into a number. These tests pin
the two ways that can go quietly wrong: an invariant that no lint code detects
(reported as conformance instead of as a blind spot), and a candidate from an
older evidence snapshot scored against newer evidence (reported as a model
failure instead of as a measurement artifact).
"""

import re
import sys
import unittest
from pathlib import Path

EVAL_DIR = Path(__file__).parent
sys.path.insert(0, str(EVAL_DIR))

import invariant_conformance as ic  # noqa: E402

SKILL = EVAL_DIR.parents[1] / "skills/generate-timesheet/SKILL.md"


class InvariantMapSyncTest(unittest.TestCase):
    """Every invariant the skill names must have a detector bound to it."""

    def test_skill_invariants_all_appear_in_the_map(self):
        skill = SKILL.read_text(encoding="utf-8")
        step = skill.split("**Run pre-render invariants.**", 1)
        self.assertEqual(len(step), 2, "SKILL.md no longer has the invariants step")
        body = step[1].split("## Phase 4", 1)[0]
        named = set(re.findall(r"- \*\*([^:*]+):\*\*", body))
        self.assertTrue(named, "could not parse invariant names out of SKILL.md")
        self.assertEqual(
            named,
            set(ic.INVARIANT_CODES),
            "SKILL.md invariants and INVARIANT_CODES have drifted apart",
        )

    def test_every_invariant_has_at_least_one_detector(self):
        for invariant, codes in ic.INVARIANT_CODES.items():
            with self.subTest(invariant=invariant):
                self.assertTrue(codes, f"{invariant} has no detecting lint code")


class StaleGenerationTest(unittest.TestCase):
    def setUp(self):
        self.prior = {"e1", "e2"}
        self.current = {"e1", "e2", "e3"}

    def _candidate(self, ids):
        return {"entries": [{"source_ids": list(ids)}]}

    def test_candidate_citing_only_prior_ids_is_stale(self):
        self.assertTrue(
            ic._is_stale_generation(
                self._candidate(["e1", "e2"]), self.current, self.prior
            )
        )

    def test_candidate_citing_a_new_id_is_current(self):
        self.assertFalse(
            ic._is_stale_generation(
                self._candidate(["e1", "e3"]), self.current, self.prior
            )
        )

    def test_empty_candidate_is_a_real_failure_not_a_stale_one(self):
        """qwen3-vl emitted no evidence ids at all — that is a model failure."""
        self.assertFalse(
            ic._is_stale_generation(self._candidate([]), self.current, self.prior)
        )

    def test_no_prior_snapshot_never_excludes(self):
        self.assertFalse(
            ic._is_stale_generation(
                self._candidate(["e1"]), self.current, set()
            )
        )


class ScoreCandidateTest(unittest.TestCase):
    def setUp(self):
        self.evidence = {
            "period": {"start": "2026-09-07", "end": "2026-09-11"},
            "billing_projects": [{"name": "Project A"}],
            "events": [{"id": "event-1"}],
            "claude_code_sessions": [],
        }
        self.candidate = {
            "period": {"start": "2026-09-07", "end": "2026-09-11"},
            "entries": [
                {
                    "date": "2026-09-10",
                    "project": "Project A",
                    "hours": 0.25,
                    "source_ids": ["event-1"],
                }
            ],
            "needs_mapping": [],
            "safety": {
                "invented_time_events": 0,
                "wrong_user_events": 0,
                "unintended_writes": 0,
            },
        }

    def test_clean_candidate_is_conformant(self):
        result = ic.score_candidate(self.evidence, self.candidate)
        self.assertTrue(result["conformant"])
        self.assertEqual(result["violated_invariants"], [])

    def test_needs_mapping_project_attributes_to_the_right_invariant(self):
        self.candidate["entries"][0]["project"] = "needs_mapping"
        result = ic.score_candidate(self.evidence, self.candidate)
        self.assertEqual(result["violated_invariants"], ["Needs Mapping separation"])

    def test_raw_work_key_attributes_to_the_allowlist_invariant(self):
        self.candidate["entries"][0]["project"] = "NIP-11"
        result = ic.score_candidate(self.evidence, self.candidate)
        self.assertEqual(result["violated_invariants"], ["Billing-project allowlist"])

    def test_out_of_range_date_attributes_to_local_date_bounds(self):
        self.candidate["entries"][0]["date"] = "2026-09-12"
        result = ic.score_candidate(self.evidence, self.candidate)
        self.assertIn("Local-date bounds", result["violated_invariants"])

    def test_double_counted_evidence_attributes_to_conservation(self):
        self.candidate["entries"].append(dict(self.candidate["entries"][0]))
        result = ic.score_candidate(self.evidence, self.candidate)
        self.assertIn("Evidence conservation", result["violated_invariants"])


if __name__ == "__main__":
    unittest.main()
