"""Executable form of `tests/golden-day.md`.

The fixture document says a methodology change must be a deliberate, changelogged
act. This test is what makes that enforceable: the numbers below are computed
from constants parsed out of `skills/generate-timesheet/references/`, so editing
the methodology prose turns these assertions red. Re-baselining them is the
deliberate act.
"""

import sys
import unittest
from pathlib import Path

EVAL_DIR = Path(__file__).parent
sys.path.insert(0, str(EVAL_DIR))

import golden_day  # noqa: E402
import methodology  # noqa: E402
from methodology import Rounding  # noqa: E402

FIXTURE = EVAL_DIR.parents[0] / "golden-day.md"


class MethodologyConstantsTest(unittest.TestCase):
    """The constants `golden-day.md` narrates in prose must still be the real ones."""

    def setUp(self):
        self.config = methodology.load()

    def test_jira_baselines_match_the_fixture_narrative(self):
        # "09:00 status change (8 min) · 09:12 comment (6 min) · 09:20 description edit (6 min)"
        self.assertEqual(self.config.jira_status_minutes, 8)
        self.assertEqual(self.config.jira_comment_minutes, 6)
        self.assertEqual(self.config.jira_description_minutes, 6)

    def test_jira_clustering_matches_the_fixture_narrative(self):
        # "events 09:00-09:20 within 30-min gaps -> one session ... + 30 wrap-up"
        self.assertEqual(self.config.jira_cluster_gap_minutes, 30)
        self.assertEqual(self.config.jira_wrapup_minutes, 30)

    def test_slack_session_formula_matches_the_fixture_narrative(self):
        # "max(wallClock 7 + 5, longest baseline 4)"
        self.assertEqual(self.config.slack_session_buffer_minutes, 5)
        self.assertEqual(self.config.slack_micro_minutes, 0.5)
        self.assertEqual(self.config.slack_top_level_minutes, 2)
        self.assertEqual(self.config.slack_reply_base_minutes, 3)
        self.assertEqual(self.config.slack_reply_chars_per_minute, 150)
        self.assertEqual(self.config.slack_channel_gap_minutes, 10)

    def test_rounding_defaults_match_the_fixture_config(self):
        rounding = self.config.rounding_defaults
        self.assertEqual(rounding.increment_hours, 0.25)
        self.assertEqual(rounding.mode, "up")
        self.assertEqual(rounding.minimum_hours, 0.25)

    def test_confidence_thresholds_match_the_fixture_narrative(self):
        # "No 'Flagged for Review' entries (all confidence >= 0.8)"
        self.assertEqual(self.config.confidence_include_threshold, 0.8)


class GoldenDayTest(unittest.TestCase):
    def setUp(self):
        self.config = methodology.load()
        self.result = golden_day.compute(self.config)

    def test_source_breakdown_is_50_12_30_minutes(self):
        self.assertEqual(
            self.result.source_minutes,
            {"jira": 50.0, "slack": 12.0, "calendar": 30.0},
        )

    def test_session_confidences(self):
        by_source = {s.source: s.confidence for s in self.result.sessions}
        self.assertEqual(by_source["jira"], 0.9)
        self.assertEqual(by_source["slack"], 0.8)
        self.assertEqual(by_source["calendar"], 1.0)

    def test_daily_total_is_92_minutes(self):
        self.assertEqual(self.result.total_minutes, 92.0)
        self.assertAlmostEqual(self.result.total_hours, 1.533333, places=6)

    def test_rounding_up_yields_1_75(self):
        self.assertEqual(golden_day.rounded_hours("up", self.config), 1.75)

    def test_rounding_nearest_yields_1_50(self):
        self.assertEqual(golden_day.rounded_hours("nearest", self.config), 1.50)

    def test_rounding_modes_diverge(self):
        """The fixture's whole point: prove the rounding config is honored."""
        self.assertNotEqual(
            golden_day.rounded_hours("up", self.config),
            golden_day.rounded_hours("nearest", self.config),
        )

    def test_no_entries_are_flagged_for_review(self):
        self.assertEqual(self.result.flags, [])
        for session in self.result.sessions:
            self.assertGreaterEqual(
                session.confidence, self.config.confidence_include_threshold
            )

    def test_non_working_days_zero_fill(self):
        for mode in ("up", "nearest"):
            rounding = Rounding(
                increment_hours=self.config.rounding_defaults.increment_hours,
                mode=mode,
                minimum_hours=self.config.rounding_defaults.minimum_hours,
            )
            self.assertEqual(methodology.round_hours(0.0, rounding), 0.0)

    def test_minimum_floor_applies_to_trivial_activity(self):
        rounding = self.config.rounding_defaults
        nearest = Rounding(rounding.increment_hours, "nearest", rounding.minimum_hours)
        # methodology.md §5 table: 0.10 raw -> 0.25 in either mode.
        self.assertEqual(methodology.round_hours(0.10, rounding), 0.25)
        self.assertEqual(methodology.round_hours(0.10, nearest), 0.25)


class HuddleCandidateTest(unittest.TestCase):
    """A huddle-intent message must produce a flagged candidate, never minutes."""

    def setUp(self):
        self.config = methodology.load()
        self.baseline = golden_day.compute(self.config)
        self.with_huddle = golden_day.compute(
            self.config,
            extra_slack_messages=[("10:14", "huddle_intent", len("can we huddle?"))],
        )

    def test_huddle_intent_is_recognized(self):
        self.assertIn("can we huddle", self.config.slack_huddle_intent_phrases)

    def test_huddle_adds_zero_billed_minutes(self):
        self.assertEqual(
            self.with_huddle.total_minutes, self.baseline.total_minutes
        )
        self.assertEqual(self.with_huddle.source_minutes["slack"], 12.0)

    def test_huddle_is_recorded_as_a_flagged_candidate(self):
        self.assertEqual(self.with_huddle.huddle_candidates, ["10:14"])
        self.assertTrue(
            any("huddle" in flag.lower() for flag in self.with_huddle.flags)
        )


class MixedKeyApportionmentTest(unittest.TestCase):
    """SKILL.md Phase 2 step 5 — the change is not presentation-only.

    Clustering per work key gave every key its own wrap-up buffer and its own
    `max(duration, finalMinutes)` floor, so one stretch of desk time was billed
    once per key. Apportioning a single source session (§1) counts the span once
    and splits it. These numbers are the measured size of that correction.
    """

    def setUp(self):
        self.config = methodology.load()
        self.new = golden_day.mixed_key_per_source(self.config)
        self.old = golden_day.mixed_key_per_work_key(self.config)

    def test_both_rules_see_the_same_two_work_keys(self):
        self.assertEqual(set(self.new), {"EX-100", "EX-200"})
        self.assertEqual(set(self.old), set(self.new))

    def test_apportionment_prorates_by_event_count(self):
        # Two events per key out of four, so each key takes half the session.
        self.assertEqual(self.new["EX-100"], self.new["EX-200"])
        self.assertAlmostEqual(sum(self.new.values()), 52.0, places=6)

    def test_per_work_key_clustering_double_counts_the_wrapup_buffer(self):
        self.assertAlmostEqual(sum(self.old.values()), 89.0, places=6)
        self.assertGreater(sum(self.old.values()), sum(self.new.values()))

    def test_the_change_moves_billed_totals_not_just_presentation(self):
        before, after = sum(self.old.values()), sum(self.new.values())
        self.assertAlmostEqual((after - before) / before, -0.41573, places=4)

    def test_rounded_daily_hours_drop_by_half_an_hour(self):
        self.assertEqual(golden_day.mixed_key_rounded_hours(self.new, self.config), 1.0)
        self.assertEqual(golden_day.mixed_key_rounded_hours(self.old, self.config), 1.5)

    def test_apportionment_conserves_the_session(self):
        """§1 splits a session; it must not create or destroy minutes."""
        session = golden_day._jira_billed_minutes(
            self.config, golden_day.MIXED_KEY_EVENTS
        )
        self.assertAlmostEqual(sum(self.new.values()), session, places=6)


class FixtureDocumentTest(unittest.TestCase):
    """Keep the prose fixture and the executable fixture from drifting apart."""

    def setUp(self):
        self.text = FIXTURE.read_text(encoding="utf-8")

    def test_fixture_document_exists(self):
        self.assertTrue(FIXTURE.is_file(), f"missing fixture document: {FIXTURE}")

    def test_expected_outputs_are_stated_in_the_document(self):
        for expected in ("1.75", "1.50", "1.5333"):
            self.assertIn(
                expected,
                self.text,
                f"{FIXTURE.name} no longer states the expected value {expected}",
            )

    def test_source_breakdown_is_stated_in_the_document(self):
        self.assertIn("Jira 50 / Slack 12 / Calendar 30", self.text)


if __name__ == "__main__":
    unittest.main()
