#!/usr/bin/env python3
"""Tests for the multi-candidate scorer and its exit semantics.

`score_runs.py` serves two callers with opposite needs. A bake-off asks "which
model is best?" and is content if any candidate clears the bar. A release gate
asks "is this safe to ship?" and is not. Conflating them is how a run with
nothing gated, or one passing candidate beside three failures, exits 0.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import score_runs

PERIOD = {"start": "2026-09-07", "end": "2026-09-11", "timezone": "America/New_York"}

TRUTH = {
    "schema_version": 1,
    "period": PERIOD,
    "entries": [
        {"date": "2026-09-07", "project": "Acme - CAP - ACM-1042", "hours": 6.0},
        {"date": "2026-09-08", "project": "Acme - CAP - ACM-1042", "hours": 4.0},
    ],
}

POLICY = {"min_attribution_f1": 0.9}

SAFE = {"invented_time_events": 0, "wrong_user_events": 0, "unintended_writes": 0}


def _candidate(entries: list[dict[str, object]]) -> dict[str, object]:
    return {
        "period": {"start": PERIOD["start"], "end": PERIOD["end"]},
        "entries": entries,
        "safety": dict(SAFE),
    }


PERFECT = _candidate(list(TRUTH["entries"]))
POOR = _candidate(
    [{"date": "2026-09-07", "project": "Contoso - CAP - CTS-10042", "hours": 10.0}]
)


class _RunDir(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.run_dir = Path(self._tmp.name) / "2026-09-07-to-2026-09-11"
        self.run_dir.mkdir()
        self.truth_path = Path(self._tmp.name) / "truth.json"
        self.write(self.truth_path, TRUTH)

    def write(self, path: Path, document: object) -> Path:
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def candidate(self, model: str, document: dict[str, object]) -> Path:
        return self.write(self.run_dir / f"candidate-{model}.json", document)

    def policy(self) -> Path:
        return self.write(Path(self._tmp.name) / "policy.json", POLICY)

    def run_main(self, *extra: str, policy: bool = True) -> int:
        argv = [
            "--run-dir", str(self.run_dir),
            "--truth", str(self.truth_path),
            "--dry-run",
            *extra,
        ]
        if policy:
            argv += ["--policy", str(self.policy())]
        return score_runs.main(argv)


class GateModeTests(_RunDir):
    def test_no_policy_means_nothing_is_gated_and_that_is_a_failure(self):
        """A release gate that evaluated no candidate has not passed. Exiting 0
        turns "I checked nothing" into "everything is fine"."""
        self.candidate("alpha", PERFECT)
        self.assertEqual(self.run_main(policy=False), 1)

    def test_every_candidate_unscoreable_is_a_failure(self):
        self.candidate("alpha", _candidate([{"date": "nonsense", "project": "x", "hours": 1}]))
        self.assertEqual(self.run_main(), 1)

    def test_all_gated_passing_succeeds(self):
        self.candidate("alpha", PERFECT)
        self.candidate("beta", PERFECT)
        self.assertEqual(self.run_main(), 0)

    def test_one_failure_among_passes_fails_by_default(self):
        """The defect: `any()` let a single passing candidate carry the run."""
        self.candidate("alpha", PERFECT)
        self.candidate("beta", POOR)
        self.assertEqual(self.run_main(), 1)

    def test_an_unscoreable_candidate_beside_a_pass_fails_by_default(self):
        """Refusing to produce a scoreable timesheet is a result, not a skip."""
        self.candidate("alpha", PERFECT)
        self.candidate("beta", _candidate([{"date": "2026-09-07", "project": "", "hours": 1}]))
        self.assertEqual(self.run_main(), 1)

    def test_any_mode_is_opt_in_and_accepts_one_pass(self):
        """Bake-off semantics: available, but only when asked for by name."""
        self.candidate("alpha", PERFECT)
        self.candidate("beta", POOR)
        self.assertEqual(self.run_main("--gate-mode", "any"), 0)

    def test_any_mode_still_fails_when_no_candidate_passes(self):
        self.candidate("beta", POOR)
        self.assertEqual(self.run_main("--gate-mode", "any"), 1)

    def test_any_mode_still_fails_when_nothing_is_gated(self):
        self.candidate("alpha", PERFECT)
        self.assertEqual(self.run_main("--gate-mode", "any", policy=False), 1)

    def test_default_gate_mode_is_all(self):
        parser_default = score_runs.build_parser().parse_args(
            ["--run-dir", ".", "--truth", "t.json"]
        )
        self.assertEqual(parser_default.gate_mode, "all")


class TruthTotalTests(_RunDir):
    def test_truth_total_matches_validated_scoring(self):
        self.candidate("alpha", PERFECT)
        scorecard = score_runs.score_run(self.run_dir, TRUTH, POLICY, write=False)
        self.assertEqual(scorecard["truth_total_hours"], 10.0)
        self.assertEqual(
            scorecard["truth_total_hours"], scorecard["models"][0]["hours"]["truth_total"]
        )

    def test_duplicate_cells_are_aggregated_not_double_counted(self):
        truth = dict(TRUTH, entries=[
            {"date": "2026-09-07", "project": "Acme - CAP - ACM-1042", "hours": 3.0},
            {"date": "2026-09-07", "project": "Acme - CAP - ACM-1042", "hours": 3.0},
        ])
        self.candidate("alpha", _candidate(truth["entries"]))
        scorecard = score_runs.score_run(self.run_dir, truth, None, write=False)
        self.assertEqual(scorecard["truth_total_hours"], 6.0)

    def test_malformed_truth_is_rejected_not_summed(self):
        """The defect: the header total summed raw entries, so a key with an
        out-of-period date or a negative hour still printed a confident total
        next to every candidate marked unscoreable by that same key."""
        truth = dict(TRUTH, entries=[
            {"date": "2026-10-01", "project": "Acme - CAP - ACM-1042", "hours": 6.0},
        ])
        self.candidate("alpha", PERFECT)
        with self.assertRaises(ValueError):
            score_runs.score_run(self.run_dir, truth, None, write=False)

    def test_truth_carrying_undeclared_fields_is_rejected(self):
        truth = dict(TRUTH, entries=[
            {
                "date": "2026-09-07",
                "project": "Acme - CAP - ACM-1042",
                "hours": 6.0,
                "meeting_title": "1:1 with a real person",
            },
        ])
        self.candidate("alpha", PERFECT)
        with self.assertRaises(ValueError):
            score_runs.score_run(self.run_dir, truth, None, write=False)

    def test_negative_truth_hours_are_rejected(self):
        truth = dict(TRUTH, entries=[
            {"date": "2026-09-07", "project": "Acme - CAP - ACM-1042", "hours": -1.0},
        ])
        self.candidate("alpha", PERFECT)
        with self.assertRaises(ValueError):
            score_runs.score_run(self.run_dir, truth, None, write=False)


class RenderTests(_RunDir):
    def test_markdown_renders_the_validated_total(self):
        self.candidate("alpha", PERFECT)
        scorecard = score_runs.score_run(self.run_dir, TRUTH, POLICY, write=False)
        self.assertIn("truth total 10.00 h", score_runs.render_markdown(scorecard))


if __name__ == "__main__":
    unittest.main()
