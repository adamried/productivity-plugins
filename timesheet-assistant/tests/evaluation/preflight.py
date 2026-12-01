#!/usr/bin/env python3
"""Pre-flight check: will every candidate in a run directory survive score.py?

Scoring the matrix is expensive to babysit and fails one file at a time. This
walks every candidate-*.json in a run directory and exercises score.evaluate()
against a synthetic truth set (same period, no entries), so schema breakage
surfaces in one pass before the real answer key exists.

A synthetic truth deliberately tells you nothing about accuracy. It only
answers: does the scorer accept this candidate at all?

    python3 preflight.py --run runs/2026-09-07-to-2026-09-11
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from score import evaluate

CANDIDATE_GLOB = "candidate-*.json"


def _model_name(path: Path) -> str:
    return path.name[len("candidate-") : -len(".json")]


def check_candidate(path: Path) -> dict[str, Any]:
    """Return one pre-flight row for a single candidate file."""
    candidate = json.loads(path.read_text(encoding="utf-8"))
    period = candidate.get("period") or {}
    row: dict[str, Any] = {
        "model": _model_name(path),
        "period": period,
        "entry_count": len(candidate.get("entries", []) or []),
        "scorable": False,
        "error": None,
    }
    try:
        result = evaluate({"period": period, "entries": []}, candidate)
    except Exception as exc:  # noqa: BLE001 - the failure mode is the payload
        row["error"] = f"{type(exc).__name__}: {exc}"
        return row

    row["scorable"] = True
    row["candidate_hours"] = result["hours"]["candidate_total"]
    row["unresolved_hours"] = result["operational"]["unresolved_hours"]
    row["flag_count"] = result["operational"]["flag_count"]
    row["safety_failures"] = result["safety"]["total_failures"]
    return row


def preflight(run_dir: Path) -> dict[str, Any]:
    rows = [check_candidate(path) for path in sorted(run_dir.glob(CANDIDATE_GLOB))]
    return {
        "run": run_dir.name,
        "candidate_count": len(rows),
        "scorable_count": sum(1 for row in rows if row["scorable"]),
        "all_scorable": bool(rows) and all(row["scorable"] for row in rows),
        "candidates": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, type=Path, help="Run directory")
    parser.add_argument("--output", type=Path, help="Optional report JSON path")
    args = parser.parse_args()

    report = preflight(args.run)
    for row in report["candidates"]:
        status = "ok" if row["scorable"] else row["error"]
        print(f"{row['model']:<26} entries={row['entry_count']:<3} {status}")
    print(
        f"\n{report['scorable_count']}/{report['candidate_count']} candidates "
        f"are scorable in {report['run']}"
    )

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )

    return 0 if report["all_scorable"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
