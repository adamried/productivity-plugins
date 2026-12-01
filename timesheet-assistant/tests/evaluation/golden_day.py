#!/usr/bin/env python3
"""The `tests/golden-day.md` fixture, computed rather than read.

One Wednesday, three sources, one epic. The events are transcribed from the
fixture document; every *number* used to turn them into hours comes from
`methodology.load()`, which parses the reference docs. So this module is the
executable half of the fixture and `tests/golden-day.md` stays the human-readable
statement of intent.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import methodology
from methodology import Methodology, Rounding

WORK_KEY = "EX-100"
BILLING_PROJECT = "Example Co - EX-100 - Cap - Widget Revamp"


@dataclass(frozen=True)
class Session:
    source: str
    start_minutes: float  # minutes after midnight, fixture-local
    end_minutes: float
    billed_minutes: float
    confidence: float


@dataclass
class DayResult:
    sessions: list[Session] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    huddle_candidates: list[str] = field(default_factory=list)

    @property
    def source_minutes(self) -> dict[str, float]:
        totals: dict[str, float] = {}
        for session in self.sessions:
            totals[session.source] = totals.get(session.source, 0.0) + session.billed_minutes
        return totals

    @property
    def total_minutes(self) -> float:
        return sum(session.billed_minutes for session in self.sessions)

    @property
    def total_hours(self) -> float:
        return self.total_minutes / 60.0


def _hhmm(text: str) -> float:
    hours, minutes = text.split(":")
    return int(hours) * 60 + int(minutes)


# --- Fixture events (transcribed from tests/golden-day.md) -----------------

JIRA_EVENTS = [
    ("09:00", "status"),
    ("09:12", "comment"),
    ("09:20", "description"),
]

SLACK_MESSAGES = [
    # (time, kind, characters)
    ("10:05", "top_level", 40),
    ("10:07", "micro", 2),
    ("10:12", "reply", 200),
]

CALENDAR_MEETINGS = [
    # (start, end, response)
    ("13:00", "13:30", "accepted"),
]


def _jira_sessions(config: Methodology) -> list[Session]:
    baselines = {
        "status": config.jira_status_minutes,
        "comment": config.jira_comment_minutes,
        "description": config.jira_description_minutes,
    }
    times = [_hhmm(time) for time, _ in JIRA_EVENTS]
    sessions: list[Session] = []

    for indices in methodology.cluster(times, config.jira_cluster_gap_minutes):
        kinds = [JIRA_EVENTS[i][1] for i in indices]
        # Each fixture event is its own history entry, so the per-entry cap
        # applies to one item at a time and never binds here.
        raw_minutes = sum(
            min(baselines[kind], config.jira_history_entry_cap_minutes) for kind in kinds
        )

        multiplier = 1.0
        if kinds.count("comment") >= config.jira_comments_per_session_multiplier_threshold:
            multiplier *= 1.2
        multiplier = min(multiplier, config.multiplier_cap)
        final_minutes = raw_minutes * multiplier

        start = min(times[i] for i in indices)
        end = max(times[i] for i in indices) + config.jira_wrapup_minutes
        confidence = (
            config.jira_confidence_status_or_description
            if {"status", "description"} & set(kinds)
            else 0.7
        )
        sessions.append(
            Session(
                source="jira",
                start_minutes=start,
                end_minutes=end,
                billed_minutes=methodology.billed_minutes(end - start, final_minutes),
                confidence=confidence,
            )
        )
    return sessions


def _slack_message_baseline(config: Methodology, kind: str, characters: int) -> float:
    if kind == "micro":
        minutes = config.slack_micro_minutes
    elif kind == "top_level":
        minutes = config.slack_top_level_minutes
    elif kind == "reply":
        minutes = config.slack_reply_base_minutes + (
            characters // config.slack_reply_chars_per_minute
        )
    else:  # pragma: no cover - fixture only uses the three kinds above
        raise ValueError(f"unknown slack message kind: {kind!r}")
    return min(minutes, config.slack_message_cap_minutes)


def _slack_sessions(
    config: Methodology, messages: list[tuple[str, str, int]], result: DayResult
) -> list[Session]:
    """Chat-tier sessions use the adapter's own duration formula, not baselines."""
    billable: list[tuple[str, str, int]] = []
    for time, kind, characters in messages:
        if kind == "huddle_intent":
            # baselines.md: unmeasurable events never earn a baseline.
            result.huddle_candidates.append(time)
            result.flags.append(f"{time}: Possible huddle — confirm and add duration.")
            continue
        billable.append((time, kind, characters))

    if not billable:
        return []

    times = [_hhmm(time) for time, _, _ in billable]
    sessions: list[Session] = []
    for indices in methodology.cluster(times, config.slack_channel_gap_minutes):
        baselines = [
            _slack_message_baseline(config, billable[i][1], billable[i][2])
            for i in indices
        ]
        start = min(times[i] for i in indices)
        end = max(times[i] for i in indices)
        wall_clock = end - start
        duration = max(
            wall_clock + config.slack_session_buffer_minutes, max(baselines)
        )
        duration = min(duration, config.slack_session_cap_minutes)
        sessions.append(
            Session(
                source="slack",
                start_minutes=start,
                end_minutes=start + duration,
                billed_minutes=duration,
                confidence=config.slack_confidence_key_in_thread,
            )
        )
    return sessions


def _calendar_sessions(config: Methodology) -> list[Session]:
    sessions: list[Session] = []
    for start_text, end_text, response in CALENDAR_MEETINGS:
        start, end = _hhmm(start_text), _hhmm(end_text)
        factor = config.calendar_tentative_factor if response == "tentative" else 1.0
        sessions.append(
            Session(
                source="calendar",
                start_minutes=start,
                end_minutes=end,
                billed_minutes=(end - start) * factor,
                confidence=config.calendar_confidence_with_tracked_activity,
            )
        )
    return sessions


def compute(
    config: Methodology | None = None,
    *,
    extra_slack_messages: list[tuple[str, str, int]] | None = None,
) -> DayResult:
    """Run the fixture day through the parsed methodology."""
    config = config or methodology.load()
    result = DayResult()

    messages = list(SLACK_MESSAGES) + list(extra_slack_messages or [])
    result.sessions.extend(_jira_sessions(config))
    result.sessions.extend(_slack_sessions(config, messages, result))
    result.sessions.extend(_calendar_sessions(config))

    # methodology.md §3 — merging only applies to overlapping windows. The
    # fixture is built so nothing overlaps; assert that rather than assume it.
    ordered = sorted(result.sessions, key=lambda s: s.start_minutes)
    for earlier, later in zip(ordered, ordered[1:]):
        if later.start_minutes < earlier.end_minutes:
            raise AssertionError(
                "fixture sessions overlap, so cross-source merging (methodology.md "
                f"§3) would apply: {earlier.source} ends at {earlier.end_minutes}, "
                f"{later.source} starts at {later.start_minutes}"
            )

    for session in result.sessions:
        if session.confidence < config.confidence_include_threshold:
            result.flags.append(
                f"{session.source}: confidence {session.confidence} below "
                f"{config.confidence_include_threshold}"
            )

    return result


# --- Mixed-key apportionment (SKILL.md Phase 2 step 5, methodology §1) ------
#
# The single-key day above cannot exercise the apportionment rule: every event
# in it shares one work key, so clustering per key and clustering per source
# produce the identical session. This second fixture is the smallest day that
# tells the two apart — one Jira session whose events straddle two work keys.

MIXED_KEY_EVENTS = [
    # (time, kind, workKey) — interleaved, all inside one cluster gap.
    ("09:00", "status", "EX-100"),
    ("09:08", "comment", "EX-200"),
    ("09:15", "comment", "EX-100"),
    ("09:22", "description", "EX-200"),
]


def _jira_billed_minutes(
    config: Methodology, events: list[tuple[str, str, str]]
) -> float:
    """Billed minutes for one Jira session, per methodology §1 and §2."""
    baselines = {
        "status": config.jira_status_minutes,
        "comment": config.jira_comment_minutes,
        "description": config.jira_description_minutes,
    }
    kinds = [kind for _, kind, _ in events]
    times = [_hhmm(time) for time, _, _ in events]

    raw_minutes = sum(
        min(baselines[kind], config.jira_history_entry_cap_minutes) for kind in kinds
    )
    multiplier = 1.0
    if kinds.count("comment") >= config.jira_comments_per_session_multiplier_threshold:
        multiplier *= 1.2
    final_minutes = raw_minutes * min(multiplier, config.multiplier_cap)

    duration = (max(times) + config.jira_wrapup_minutes) - min(times)
    return methodology.billed_minutes(duration, final_minutes)


def mixed_key_per_source(config: Methodology | None = None) -> dict[str, float]:
    """Current rule: one source session, prorated by event count (§1)."""
    config = config or methodology.load()
    session_minutes = _jira_billed_minutes(config, MIXED_KEY_EVENTS)
    total_events = len(MIXED_KEY_EVENTS)

    per_key: dict[str, float] = {}
    for _, _, key in MIXED_KEY_EVENTS:
        per_key[key] = per_key.get(key, 0.0) + 1.0
    return {
        key: session_minutes * (count / total_events)
        for key, count in per_key.items()
    }


def mixed_key_per_work_key(config: Methodology | None = None) -> dict[str, float]:
    """Superseded rule: cluster each work key separately, then bill each."""
    config = config or methodology.load()
    per_key: dict[str, list[tuple[str, str, str]]] = {}
    for event in MIXED_KEY_EVENTS:
        per_key.setdefault(event[2], []).append(event)
    return {
        key: _jira_billed_minutes(config, events) for key, events in per_key.items()
    }


def mixed_key_rounded_hours(
    apportioned: dict[str, float], config: Methodology | None = None
) -> float:
    """Sum of per-key hours, each rounded independently (§1, §5)."""
    config = config or methodology.load()
    return round(
        sum(
            methodology.round_hours(minutes / 60.0, config.rounding_defaults)
            for minutes in apportioned.values()
        ),
        10,
    )


def rounded_hours(mode: str, config: Methodology | None = None) -> float:
    """Daily total for EX-100, rounded under the given mode."""
    config = config or methodology.load()
    defaults = config.rounding_defaults
    rounding = Rounding(
        increment_hours=defaults.increment_hours,
        mode=mode,
        minimum_hours=defaults.minimum_hours,
    )
    return methodology.round_hours(compute(config).total_hours, rounding)
