#!/usr/bin/env python3
"""Read the methodology constants out of the reference docs and apply them.

The skill has no runtime: the "implementation" is prose that a model follows.
That makes the reference documents the thing a regression test has to pin. This
module parses the specific constants `tests/golden-day.md` depends on straight
out of `skills/generate-timesheet/references/`, then implements the shared math
on top of whatever it parsed.

Because the constants are read rather than hard-coded, editing the methodology
prose moves the numbers this module produces, and `test_golden_day.py` goes red.
A constant that can no longer be found raises `MethodologyDriftError` rather
than falling back to a default — a silent default would be exactly the drift the
fixture exists to catch.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

REFERENCES = (
    Path(__file__).resolve().parents[2] / "skills" / "generate-timesheet" / "references"
)


class MethodologyDriftError(AssertionError):
    """A constant the golden fixture depends on is missing or unparseable."""


def _read(relative: str) -> str:
    path = REFERENCES / relative
    if not path.is_file():
        raise MethodologyDriftError(f"reference document is missing: {path}")
    return path.read_text(encoding="utf-8")


def _search(document: str, pattern: str, *, source: str, what: str) -> re.Match[str]:
    match = re.search(pattern, document)
    if match is None:
        raise MethodologyDriftError(
            f"could not read {what} from {source}; the methodology prose changed "
            f"shape. Update the fixture deliberately, or restore the wording. "
            f"Pattern: {pattern!r}"
        )
    return match


def _table_minutes(document: str, label: str, *, source: str) -> float:
    """Pull `| <label> | <minutes> |` out of a markdown baseline table."""
    pattern = rf"(?m)^\|\s*{label}\s*\|\s*([\d.]+)\s*\|"
    match = _search(
        document, pattern, source=source, what=f"the baseline for {label!r}"
    )
    return float(match.group(1))


@dataclass(frozen=True)
class Rounding:
    increment_hours: float
    mode: str
    minimum_hours: float


@dataclass(frozen=True)
class Methodology:
    """Every constant the golden-day fixture exercises."""

    # methodology.md
    default_cluster_gap_minutes: float
    default_wrapup_minutes: float
    multiplier_cap: float
    rounding_defaults: Rounding
    confidence_include_threshold: float
    confidence_flag_threshold: float

    # adapters/jira.md
    jira_cluster_gap_minutes: float
    jira_wrapup_minutes: float
    jira_status_minutes: float
    jira_description_minutes: float
    jira_comment_minutes: float
    jira_history_entry_cap_minutes: float
    jira_fields_per_entry_multiplier_threshold: int
    jira_comments_per_session_multiplier_threshold: int
    jira_confidence_status_or_description: float

    # adapters/slack.md
    slack_micro_minutes: float
    slack_top_level_minutes: float
    slack_reply_base_minutes: float
    slack_reply_chars_per_minute: int
    slack_message_cap_minutes: float
    slack_channel_gap_minutes: float
    slack_session_buffer_minutes: float
    slack_session_cap_minutes: float
    slack_confidence_key_in_thread: float
    slack_huddle_intent_phrases: tuple[str, ...]

    # adapters/m365.md
    calendar_tentative_factor: float
    calendar_confidence_with_tracked_activity: float


@lru_cache(maxsize=1)
def load() -> Methodology:
    """Parse the reference docs. Cached — the docs do not change mid-run."""
    core = _read("methodology.md")
    jira = _read("adapters/jira.md")
    slack = _read("adapters/slack.md")
    m365 = _read("adapters/m365.md")

    # --- methodology.md -------------------------------------------------
    default_gap = float(
        _search(
            core,
            r"default \((\d+) minutes each\)",
            source="methodology.md",
            what="the default cluster gap / wrap-up buffer",
        ).group(1)
    )

    # The billed-minutes rule is the spine of the fixture: Jira bills its
    # wall-clock span because the span exceeds its multiplied raw minutes.
    _search(
        core,
        r"max\(duration, finalMinutes\)",
        source="methodology.md",
        what="the billed-minutes formula",
    )

    multiplier_cap = float(
        _search(
            core,
            r"must not exceed \*\*×([\d.]+)\*\*",
            source="methodology.md",
            what="the combined multiplier cap",
        ).group(1)
    )

    rounding_block = _search(
        core,
        r"(?s)increment_hours:\s*([\d.]+).*?mode:\s*(\w+).*?minimum_hours:\s*([\d.]+)",
        source="methodology.md",
        what="the default rounding policy",
    )
    rounding = Rounding(
        increment_hours=float(rounding_block.group(1)),
        mode=rounding_block.group(2),
        minimum_hours=float(rounding_block.group(3)),
    )

    confidence_include = float(
        _search(
            core,
            r"≥ ([\d.]+) → include normally",
            source="methodology.md",
            what="the include-normally confidence threshold",
        ).group(1)
    )
    confidence_flag = float(
        _search(
            core,
            r"([\d.]+)–[\d.]+ → include, add to \"Flagged for Review\"",
            source="methodology.md",
            what="the flag-for-review confidence threshold",
        ).group(1)
    )

    # --- adapters/jira.md -----------------------------------------------
    jira_clustering = _search(
        jira,
        r"cluster gap (\d+) min, wrap-up buffer (\d+) min",
        source="adapters/jira.md",
        what="the Jira clustering parameters",
    )
    jira_cap = float(
        _search(
            jira,
            r"cap (\d+) min per history entry",
            source="adapters/jira.md",
            what="the Jira per-history-entry cap",
        ).group(1)
    )
    jira_fields_threshold = int(
        _search(
            jira,
            r"\|\s*>\s*(\d+) field changes in one history entry\s*\|",
            source="adapters/jira.md",
            what="the Jira multi-field multiplier threshold",
        ).group(1)
    )
    jira_comments_threshold = int(
        _search(
            jira,
            r"\|\s*≥\s*(\d+) comments in one session\s*\|",
            source="adapters/jira.md",
            what="the Jira comment-burst multiplier threshold",
        ).group(1)
    )
    jira_confidence = float(
        _search(
            jira,
            r"\|\s*Session includes status change or description edit\s*\|\s*([\d.]+)\s*\|",
            source="adapters/jira.md",
            what="the Jira high-confidence score",
        ).group(1)
    )

    # --- adapters/slack.md ----------------------------------------------
    slack_reply = _search(
        slack,
        r"\|\s*Threaded reply\s*\|\s*(\d+) \+ 1 per (\d+) chars\s*\|",
        source="adapters/slack.md",
        what="the Slack threaded-reply baseline",
    )
    slack_message_cap = float(
        _search(
            slack,
            r"Cap (\d+) min per message",
            source="adapters/slack.md",
            what="the Slack per-message cap",
        ).group(1)
    )
    slack_channel_gap = float(
        _search(
            slack,
            r"Channel sessions: consecutive messages < (\d+) min apart",
            source="adapters/slack.md",
            what="the Slack channel clustering gap",
        ).group(1)
    )
    slack_buffer = float(
        _search(
            slack,
            r"max\(wallClockSpan \+ (\d+) min, longestSingleMessageBaseline\)",
            source="adapters/slack.md",
            what="the Slack session-duration formula",
        ).group(1)
    )
    slack_session_cap = float(
        _search(
            slack,
            r"Cap (\d+) min per session",
            source="adapters/slack.md",
            what="the Slack per-session cap",
        ).group(1)
    )
    slack_confidence = float(
        _search(
            slack,
            r"\|\s*Session with work-item key in-thread\s*\|\s*([\d.]+)\s*\|",
            source="adapters/slack.md",
            what="the Slack in-thread-key confidence score",
        ).group(1)
    )

    huddle_phrases = tuple(
        phrase.strip(" `")
        for phrase in _search(
            slack,
            r"Signals: intent phrases \(([^)]*)\)",
            source="adapters/slack.md",
            what="the Slack huddle intent phrases",
        )
        .group(1)
        .split(",")
    )

    # --- adapters/m365.md -----------------------------------------------
    tentative_factor = float(
        _search(
            m365,
            r"tentative → `settings\.tentative_factor` × duration \(default ([\d.]+)\)",
            source="adapters/m365.md",
            what="the calendar tentative factor",
        ).group(1)
    )
    calendar_confidence = float(
        _search(
            m365,
            r"\|\s*Meeting with related tracked activity\s*\|\s*([\d.]+)\s*\|",
            source="adapters/m365.md",
            what="the calendar corroborated-meeting confidence score",
        ).group(1)
    )

    return Methodology(
        default_cluster_gap_minutes=default_gap,
        default_wrapup_minutes=default_gap,
        multiplier_cap=multiplier_cap,
        rounding_defaults=rounding,
        confidence_include_threshold=confidence_include,
        confidence_flag_threshold=confidence_flag,
        jira_cluster_gap_minutes=float(jira_clustering.group(1)),
        jira_wrapup_minutes=float(jira_clustering.group(2)),
        jira_status_minutes=_table_minutes(jira, r"`status`", source="adapters/jira.md"),
        jira_description_minutes=_table_minutes(
            jira, r"`description`", source="adapters/jira.md"
        ),
        jira_comment_minutes=_table_minutes(
            jira, r"`comment`", source="adapters/jira.md"
        ),
        jira_history_entry_cap_minutes=jira_cap,
        jira_fields_per_entry_multiplier_threshold=jira_fields_threshold,
        jira_comments_per_session_multiplier_threshold=jira_comments_threshold,
        jira_confidence_status_or_description=jira_confidence,
        slack_micro_minutes=_table_minutes(
            slack, r"Micro-message \(≤ 10 chars[^|]*\)", source="adapters/slack.md"
        ),
        slack_top_level_minutes=_table_minutes(
            slack, r"Top-level post", source="adapters/slack.md"
        ),
        slack_reply_base_minutes=float(slack_reply.group(1)),
        slack_reply_chars_per_minute=int(slack_reply.group(2)),
        slack_message_cap_minutes=slack_message_cap,
        slack_channel_gap_minutes=slack_channel_gap,
        slack_session_buffer_minutes=slack_buffer,
        slack_session_cap_minutes=slack_session_cap,
        slack_confidence_key_in_thread=slack_confidence,
        slack_huddle_intent_phrases=huddle_phrases,
        calendar_tentative_factor=tentative_factor,
        calendar_confidence_with_tracked_activity=calendar_confidence,
    )


# ---------------------------------------------------------------------------
# Shared math (methodology.md §1, §2, §5), driven by the parsed constants.
# ---------------------------------------------------------------------------


def cluster(timestamps: list[float], gap_minutes: float) -> list[list[int]]:
    """Group event indices into sessions separated by more than `gap_minutes`."""
    if not timestamps:
        return []
    order = sorted(range(len(timestamps)), key=lambda i: timestamps[i])
    sessions = [[order[0]]]
    for index in order[1:]:
        if timestamps[index] - timestamps[sessions[-1][-1]] <= gap_minutes:
            sessions[-1].append(index)
        else:
            sessions.append([index])
    return sessions


def billed_minutes(duration: float, final_minutes: float) -> float:
    """methodology.md §1 — wall-clock span is the floor, content can exceed it."""
    return max(duration, final_minutes)


def round_hours(raw_hours: float, rounding: Rounding) -> float:
    """methodology.md §5 — applied per day+project at final aggregation only."""
    increment = rounding.increment_hours
    if raw_hours <= 0:
        return 0.0
    if rounding.mode == "up":
        rounded = math.ceil(raw_hours / increment - 1e-9) * increment
    elif rounding.mode == "nearest":
        # Ties round up, so floor(x + 0.5) rather than banker's rounding.
        rounded = math.floor(raw_hours / increment + 0.5) * increment
    else:
        raise MethodologyDriftError(f"unknown rounding mode: {rounding.mode!r}")
    return round(max(rounded, rounding.minimum_hours), 10)
