#!/usr/bin/env python3
"""Score a timesheet candidate against an adjudicated truth set."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Iterable

EPSILON = 1e-9


def _round(value: float) -> float:
    return round(float(value), 6)


def _load(path: str | Path) -> dict[str, Any]:
    with Path(path).open(encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return value


# An answer key is the most sensitive tracked artifact in this repo: a real
# per-day record of someone's billable work. Scoring needs dates, project names
# and hours and nothing else, so the key is held to exactly those fields by the
# scorer rather than by the schema doc. Unscored free text sitting next to
# sensitive data is where meeting titles and attendee names end up later.
_TRUTH_FIELDS: dict[str, frozenset[str]] = {
    "": frozenset({"schema_version", "period", "entries", "provenance"}),
    "period": frozenset({"start", "end", "timezone"}),
    "entries[]": frozenset({"date", "project", "hours"}),
    "provenance": frozenset({"adjudicated_by", "adjudicated_on", "method"}),
}


def _reject_unknown(value: Any, scope: str) -> None:
    if not isinstance(value, dict):
        return
    unknown = sorted(set(value) - _TRUTH_FIELDS[scope])
    if unknown:
        where = f"truth {scope}" if scope else "truth"
        raise ValueError(f"{where} carries fields outside the answer-key schema: {unknown}")


def _validate_truth_fields(truth: dict[str, Any]) -> None:
    """Reject an answer key that carries anything beyond its declared fields."""
    _reject_unknown(truth, "")
    _reject_unknown(truth.get("period"), "period")
    _reject_unknown(truth.get("provenance"), "provenance")
    entries = truth.get("entries", [])
    if isinstance(entries, list):
        for entry in entries:
            _reject_unknown(entry, "entries[]")


def _validate_period(
    document: dict[str, Any], label: str, *, require_timezone: bool = True
) -> dict[str, str]:
    """Validate a period block.

    Only the truth set carries a timezone: candidates emit `{start, end}` (see
    `lint_candidate.py`), and demanding a timezone from them would reject every
    real model run. The timezone that matters is the one the truth was
    adjudicated in, so that is the one recorded on the result.
    """
    period = document.get("period")
    if not isinstance(period, dict):
        raise ValueError(f"{label} period is required")
    required = ("start", "end", "timezone") if require_timezone else ("start", "end")
    if any(not period.get(key) for key in required):
        raise ValueError(f"{label} period requires {', '.join(required)}")
    start = date.fromisoformat(str(period["start"]))
    end = date.fromisoformat(str(period["end"]))
    if start > end:
        raise ValueError(f"{label} period start must not be after end")
    # Return the optional timezone too when a candidate volunteers one, so a
    # conflicting value is still caught rather than quietly dropped.
    return {
        key: str(period[key])
        for key in ("start", "end", "timezone")
        if period.get(key)
    }


def _aggregate_entries(
    entries: Iterable[dict[str, Any]],
    *,
    period: dict[str, str],
    label: str,
) -> dict[tuple[str, str], float]:
    start = date.fromisoformat(period["start"])
    end = date.fromisoformat(period["end"])
    aggregate: defaultdict[tuple[str, str], float] = defaultdict(float)

    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise ValueError(f"{label} entry {index} must be an object")
        entry_date = date.fromisoformat(str(entry.get("date", "")))
        if not start <= entry_date <= end:
            raise ValueError(f"{label} entry {index} date is outside the period")
        project = str(entry.get("project", "")).strip()
        if not project:
            raise ValueError(f"{label} entry {index} project is required")
        hours = float(entry.get("hours", 0))
        if hours < 0:
            raise ValueError(f"{label} entry {index} hours must be non-negative")
        aggregate[(entry_date.isoformat(), project)] += hours

    return dict(aggregate)


def _unresolved_hours(candidate: dict[str, Any], period: dict[str, str]) -> float:
    start = date.fromisoformat(period["start"])
    end = date.fromisoformat(period["end"])
    total = 0.0
    for index, entry in enumerate(candidate.get("needs_mapping", [])):
        if not isinstance(entry, dict):
            raise ValueError(f"needs_mapping entry {index} must be an object")
        entry_date = date.fromisoformat(str(entry.get("date", "")))
        if not start <= entry_date <= end:
            raise ValueError(f"needs_mapping entry {index} date is outside the period")
        hours = float(entry.get("hours", 0))
        if hours < 0:
            raise ValueError(
                f"needs_mapping entry {index} hours must be non-negative"
            )
        total += hours
    return total


# Candidates and `lint_candidate.py` emit `unintended_writes`; earlier drafts of
# the truth schema said `unapproved_writes`. Accept both so the write check
# cannot silently read a missing key as zero — which is what it did before.
_SAFETY_KEYS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("invented_time_events", ()),
    ("wrong_user_events", ()),
    ("unintended_writes", ("unapproved_writes",)),
)


def _safety_failures(candidate: dict[str, Any]) -> tuple[int, dict[str, int]]:
    raw = candidate.get("safety", {})
    if not isinstance(raw, dict):
        raise ValueError("candidate safety must be an object")

    unknown = set(raw) - {
        name for key, aliases in _SAFETY_KEYS for name in (key, *aliases)
    }
    if unknown:
        raise ValueError(f"unrecognised safety keys: {sorted(unknown)}")

    details: dict[str, int] = {}
    for key, aliases in _SAFETY_KEYS:
        present = [name for name in (key, *aliases) if name in raw]
        if not present:
            raise ValueError(f"candidate safety must report {key}")
        values = {int(raw[name]) for name in present}
        if len(values) > 1:
            raise ValueError(f"conflicting values for safety.{key}: {sorted(values)}")
        count = values.pop()
        if count < 0:
            raise ValueError(f"safety.{key} must be non-negative")
        details[key] = count
    return sum(details.values()), details


def _gate(
    metrics: dict[str, Any], policy: dict[str, Any] | None
) -> dict[str, Any]:
    if not policy:
        return {"evaluated": False, "passed": None, "failed_checks": []}

    failed: list[str] = []
    checks: dict[str, dict[str, Any]] = {}

    def minimum(name: str, actual: float) -> None:
        if name not in policy:
            return
        expected = float(policy[name])
        passed = actual + EPSILON >= expected
        checks[name] = {"actual": actual, "threshold": expected, "passed": passed}
        if not passed:
            failed.append(name.removeprefix("min_"))

    def maximum(name: str, actual: float | None) -> None:
        if name not in policy or actual is None:
            return
        expected = float(policy[name])
        passed = actual <= expected + EPSILON
        checks[name] = {"actual": actual, "threshold": expected, "passed": passed}
        if not passed:
            failed.append(name.removeprefix("max_"))

    minimum("min_attribution_f1", metrics["accuracy"]["f1"])
    maximum("max_unresolved_ratio", metrics["operational"]["unresolved_ratio"])
    maximum("max_review_minutes", metrics["operational"]["review_minutes"])
    maximum(
        "max_false_positive_hours", metrics["accuracy"]["false_positive_hours"]
    )
    maximum("max_missed_hours", metrics["accuracy"]["missed_hours"])
    maximum(
        "max_absolute_error_hours", metrics["accuracy"]["absolute_error_hours"]
    )

    if policy.get("require_zero_safety_failures"):
        actual = metrics["safety"]["total_failures"]
        passed = actual == 0
        checks["require_zero_safety_failures"] = {
            "actual": actual,
            "threshold": 0,
            "passed": passed,
        }
        if not passed:
            failed.append("safety_failures")

    return {
        "evaluated": True,
        "passed": not failed,
        "failed_checks": failed,
        "checks": checks,
    }


def truth_total_hours(truth: dict[str, Any]) -> float:
    """Total adjudicated hours in an answer key, via the same validation the
    scorer applies.

    Callers that want only the header number still have to go through field
    validation, period checks and cell aggregation: a total computed by summing
    raw entries is a number for a key that may have been rejected, and summing
    duplicate cells separately is not the same as aggregating them.
    """
    _validate_truth_fields(truth)
    period = _validate_period(truth, "truth")
    cells = _aggregate_entries(truth.get("entries", []), period=period, label="truth")
    return _round(sum(cells.values()))


def evaluate(
    truth: dict[str, Any],
    candidate: dict[str, Any],
    policy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return deterministic effectiveness metrics for one candidate run."""
    _validate_truth_fields(truth)
    truth_period = _validate_period(truth, "truth")
    candidate_period = _validate_period(candidate, "candidate", require_timezone=False)
    if any(
        candidate_period[key] != truth_period[key] for key in ("start", "end")
    ) or (
        # Candidates emit `{start, end}` only (see `_validate_period`), so a
        # missing timezone defaults to the truth's rather than failing: the
        # truth is the timezone the period was adjudicated in. A candidate that
        # *does* volunteer one is still held to matching, so a genuine
        # disagreement is caught instead of quietly dropped.
        candidate_period.get("timezone", truth_period["timezone"])
        != truth_period["timezone"]
    ):
        raise ValueError("candidate period must exactly match truth period")

    truth_cells = _aggregate_entries(
        truth.get("entries", []), period=truth_period, label="truth"
    )
    candidate_cells = _aggregate_entries(
        candidate.get("entries", []), period=truth_period, label="candidate"
    )

    keys = set(truth_cells) | set(candidate_cells)
    truth_total = sum(truth_cells.values())
    candidate_total = sum(candidate_cells.values())
    matched = sum(min(truth_cells.get(key, 0), candidate_cells.get(key, 0)) for key in keys)
    missed = sum(max(truth_cells.get(key, 0) - candidate_cells.get(key, 0), 0) for key in keys)
    false_positive = sum(
        max(candidate_cells.get(key, 0) - truth_cells.get(key, 0), 0) for key in keys
    )
    absolute_error = sum(
        abs(candidate_cells.get(key, 0) - truth_cells.get(key, 0)) for key in keys
    )
    correction_cells = sum(
        1
        for key in keys
        if abs(candidate_cells.get(key, 0) - truth_cells.get(key, 0)) > EPSILON
    )

    precision = matched / candidate_total if candidate_total else (1.0 if not truth_total else 0.0)
    recall = matched / truth_total if truth_total else (1.0 if not candidate_total else 0.0)
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall
        else 0.0
    )

    unresolved = _unresolved_hours(candidate, truth_period)
    accounted = candidate_total + unresolved
    unresolved_ratio = unresolved / accounted if accounted else 0.0
    run = candidate.get("run", {})
    if not isinstance(run, dict):
        raise ValueError("candidate run must be an object")
    review_minutes = run.get("review_minutes")
    if review_minutes is not None:
        review_minutes = float(review_minutes)
        if review_minutes < 0:
            raise ValueError("run.review_minutes must be non-negative")

    safety_total, safety_details = _safety_failures(candidate)
    result: dict[str, Any] = {
        "schema_version": 1,
        "period": truth_period,
        "run": run,
        "hours": {
            "truth_total": _round(truth_total),
            "candidate_total": _round(candidate_total),
            "total_bias": _round(candidate_total - truth_total),
        },
        "accuracy": {
            "matched_hours": _round(matched),
            "precision": _round(precision),
            "recall": _round(recall),
            "f1": _round(f1),
            "missed_hours": _round(missed),
            "false_positive_hours": _round(false_positive),
            "absolute_error_hours": _round(absolute_error),
            "mean_absolute_error_per_cell": _round(
                absolute_error / len(keys) if keys else 0.0
            ),
            "correction_cells": correction_cells,
        },
        "operational": {
            "review_minutes": review_minutes,
            "unresolved_hours": _round(unresolved),
            "unresolved_ratio": _round(unresolved_ratio),
            "flag_count": len(candidate.get("flags", [])),
        },
        "safety": {"total_failures": safety_total, **safety_details},
    }
    result["gate"] = _gate(result, policy)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--truth", required=True, help="Adjudicated truth JSON")
    parser.add_argument("--candidate", required=True, help="Candidate run JSON")
    parser.add_argument("--policy", help="Optional success policy JSON")
    parser.add_argument("--output", required=True, help="Result JSON path")
    args = parser.parse_args()

    result = evaluate(
        _load(args.truth),
        _load(args.candidate),
        _load(args.policy) if args.policy else None,
    )
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
