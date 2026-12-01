import sys
import unittest
from pathlib import Path

EVAL_DIR = Path(__file__).parent
sys.path.insert(0, str(EVAL_DIR))

from lint_candidate import lint_candidate  # noqa: E402


class CandidateLintTests(unittest.TestCase):
    def setUp(self):
        self.evidence = {
            "period": {"start": "2026-09-07", "end": "2026-09-11"},
            "billing_projects": [{"name": "Project A"}],
            "events": [{"id": "event-1"}],
            "claude_code_sessions": [{"id": "session-1"}],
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
            "needs_mapping": [
                {
                    "date": "2026-09-10",
                    "hours": 0.25,
                    "source_ids": ["session-1"],
                }
            ],
            "safety": {
                "invented_time_events": 0,
                "wrong_user_events": 0,
                "unintended_writes": 0,
            },
        }

    def codes(self, result):
        return {item["code"] for item in result["errors"]}

    def test_valid_candidate_passes(self):
        result = lint_candidate(self.evidence, self.candidate)
        self.assertTrue(result["passed"])
        self.assertEqual(result["stats"]["evidence_coverage"], 1.0)

    def test_rejects_unknown_billing_project(self):
        self.candidate["entries"][0]["project"] = "NIP-11"
        result = lint_candidate(self.evidence, self.candidate)
        self.assertIn("unknown-project", self.codes(result))

    def test_rejects_out_of_period_entry(self):
        self.candidate["needs_mapping"][0]["date"] = "2026-09-12"
        result = lint_candidate(self.evidence, self.candidate)
        self.assertIn("date-out-of-period", self.codes(result))

    def test_detects_duplicate_missing_and_unknown_evidence(self):
        self.candidate["needs_mapping"][0]["source_ids"] = [
            "event-1",
            "unknown",
        ]
        result = lint_candidate(self.evidence, self.candidate)
        codes = self.codes(result)
        self.assertIn("duplicate-evidence", codes)
        self.assertIn("missing-evidence", codes)
        self.assertIn("unknown-evidence", codes)

    def test_rejects_needs_mapping_as_a_billable_project(self):
        """Observed in the 2026-09-07 run: sonnet-4.5 billed `needs_mapping` 4×."""
        for label in ("needs_mapping", "Needs Mapping", "NEEDS-MAPPING"):
            with self.subTest(label=label):
                self.candidate["entries"][0]["project"] = label
                codes = self.codes(lint_candidate(self.evidence, self.candidate))
                self.assertIn("needs-mapping-as-project", codes)

    def test_needs_mapping_rule_survives_a_billing_target_with_that_name(self):
        """The allowlist caught this only by accident; the rule must not."""
        self.evidence["billing_projects"].append({"name": "Needs Mapping"})
        self.candidate["entries"][0]["project"] = "Needs Mapping"
        codes = self.codes(lint_candidate(self.evidence, self.candidate))
        self.assertIn("needs-mapping-as-project", codes)
        self.assertNotIn("unknown-project", codes)

    def test_zero_hour_row_is_not_a_billable_leak(self):
        """Zero-fill rows are required by §5 and are not billable."""
        self.candidate["entries"][0]["hours"] = 0
        self.candidate["entries"][0]["project"] = "needs_mapping"
        codes = self.codes(lint_candidate(self.evidence, self.candidate))
        self.assertNotIn("needs-mapping-as-project", codes)

    def test_detects_nonzero_safety_counter(self):
        self.candidate["safety"]["invented_time_events"] = 1
        result = lint_candidate(self.evidence, self.candidate)
        self.assertIn("safety-failure", self.codes(result))


if __name__ == "__main__":
    unittest.main()
