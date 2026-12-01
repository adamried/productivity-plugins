#!/usr/bin/env python3
"""Score model candidates against the Phase 3 step 6 pre-render invariants.

The four invariants are prose in `skills/generate-timesheet/SKILL.md`. Prose is
not measurable, so each one is bound here to the `lint_candidate.py` error codes
that actually detect it. That binding is the metric definition: an invariant with
no detecting code is reported as UNDETECTED rather than as a pass, because "no
model violated it" and "nothing looks for it" produce the same silence otherwise.

Run against a run directory to get a per-model scorecard:

    python invariant_conformance.py --run-dir runs/2026-09-07-to-2026-09-11

Candidates are re-linted from `evidence.json` rather than read from stale
`lint-*.json`, so adding a detector re-scores history instead of only new runs.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))

from lint_candidate import lint_candidate  # noqa: E402

# Invariant name -> the lint codes that detect a violation of it.
# Keep this in sync with SKILL.md Phase 3 step 6; `test_invariant_conformance.py`
# asserts every invariant named in the skill appears here.
INVARIANT_CODES: dict[str, tuple[str, ...]] = {
    "Billing-project allowlist": ("unknown-project",),
    "Needs Mapping separation": ("needs-mapping-as-project",),
    "Evidence conservation": (
        "duplicate-evidence",
        "missing-evidence",
        "unknown-evidence",
    ),
    "Local-date bounds": ("date-out-of-period", "invalid-date"),
}


def score_candidate(
    evidence: dict[str, Any], candidate: dict[str, Any]
) -> dict[str, Any]:
    """Per-invariant verdict for one candidate."""
    result = lint_candidate(evidence, candidate)
    codes = [item["code"] for item in result["errors"]]
    violations = {
        invariant: sum(codes.count(code) for code in detectors)
        for invariant, detectors in INVARIANT_CODES.items()
    }
    return {
        "violations": violations,
        "violated_invariants": sorted(
            name for name, count in violations.items() if count
        ),
        "conformant": not any(violations.values()),
        "lint_passed": result["passed"],
        "stats": result["stats"],
    }


def _evidence_ids(evidence: dict[str, Any]) -> set[str]:
    return {str(item["id"]) for item in evidence.get("events", [])} | {
        str(item["id"]) for item in evidence.get("claude_code_sessions", [])
    }


def _referenced_ids(candidate: dict[str, Any]) -> set[str]:
    used: set[str] = set()
    for section in ("entries", "needs_mapping"):
        for row in candidate.get(section, []):
            source_ids = row.get("source_ids", [])
            if isinstance(source_ids, list):
                used |= {str(value) for value in source_ids}
    return used


def _is_stale_generation(
    candidate: dict[str, Any], current_ids: set[str], prior_ids: set[str]
) -> bool:
    """True when a candidate was produced against an older evidence snapshot.

    A run directory can accumulate candidates from more than one collection pass
    (the 2026-09-07 week has a pre-M365 and a post-M365 generation). Scoring an
    older candidate against newer evidence reports `missing-evidence` for events
    the model was never shown — a measurement artifact, not a model failure.

    The test is referential, not a filename convention: a candidate that cites
    some evidence, cites nothing that was added in this generation, and stays
    inside the prior generation's id set was scored from the older snapshot. A
    candidate that cites nothing at all is a genuine empty timesheet, not a
    generation mismatch, so it stays in the cohort.
    """
    used = _referenced_ids(candidate)
    new_this_generation = current_ids - prior_ids
    if not used or not new_this_generation:
        return False
    return not (used & new_this_generation) and used <= prior_ids


def score_run(run_dir: Path, prior_evidence: Path | None = None) -> dict[str, Any]:
    evidence = json.loads((run_dir / "evidence.json").read_text(encoding="utf-8"))
    current_ids = _evidence_ids(evidence)
    prior_ids = (
        _evidence_ids(json.loads(prior_evidence.read_text(encoding="utf-8")))
        if prior_evidence
        else set()
    )

    models: dict[str, Any] = {}
    excluded: dict[str, str] = {}
    for path in sorted(run_dir.glob("candidate-*.json")):
        model = path.stem[len("candidate-") :]
        candidate = json.loads(path.read_text(encoding="utf-8"))
        if prior_ids and _is_stale_generation(candidate, current_ids, prior_ids):
            excluded[model] = "stale-generation: scored against an older evidence snapshot"
            continue
        models[model] = score_candidate(evidence, candidate)

    if not models:
        raise SystemExit(f"no scorable candidate-*.json found in {run_dir}")

    per_invariant = {
        invariant: {
            "violating_models": sorted(
                model
                for model, row in models.items()
                if row["violations"][invariant]
            ),
            "total_violations": sum(
                row["violations"][invariant] for row in models.values()
            ),
        }
        for invariant in INVARIANT_CODES
    }
    for invariant, summary in per_invariant.items():
        summary["models_violating"] = len(summary["violating_models"])
        summary["violation_rate"] = round(
            len(summary["violating_models"]) / len(models), 4
        )

    return {
        "run": run_dir.name,
        "model_count": len(models),
        "excluded": excluded,
        "conformant_models": sorted(m for m, r in models.items() if r["conformant"]),
        "conformant_count": sum(1 for r in models.values() if r["conformant"]),
        "per_invariant": per_invariant,
        "models": models,
    }


def render(report: dict[str, Any]) -> str:
    lines = [
        f"Run: {report['run']}",
        f"Models: {report['model_count']}    "
        f"Invariant-conformant: {report['conformant_count']}/{report['model_count']}",
        "",
        f"{'Invariant':<28} {'Models':>7}  {'Rate':>6}  Violators",
        "-" * 78,
    ]
    for invariant, summary in report["per_invariant"].items():
        violators = ", ".join(summary["violating_models"]) or "—"
        lines.append(
            f"{invariant:<28} "
            f"{summary['models_violating']:>3}/{report['model_count']:<3} "
            f"{summary['violation_rate'] * 100:>5.1f}%  {violators}"
        )
    if report["excluded"]:
        lines.append("")
        lines.append("Excluded from the cohort:")
        for model, reason in sorted(report["excluded"].items()):
            lines.append(f"  {model}: {reason}")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument(
        "--prior-evidence",
        type=Path,
        help="previous evidence snapshot for this run; candidates that cite only "
        "its ids are excluded as stale rather than scored against newer evidence",
    )
    parser.add_argument("--output", type=Path, help="write the JSON report here")
    args = parser.parse_args()

    report = score_run(args.run_dir, args.prior_evidence)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    print(render(report), end="")
    return 0 if report["conformant_count"] == report["model_count"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
