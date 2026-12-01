#!/usr/bin/env python3
"""Score every candidate in a run directory against the answer key.

Writes one `score-<model>.json` beside each `candidate-<model>.json`, plus a
`scorecard.json` for the run and a markdown table on stdout.

    python3 score_runs.py \
        --run-dir runs/2026-09-07-to-2026-09-11 \
        --truth truth/2026-09-07-to-2026-09-11.json \
        --policy policy.json

Metric definitions live in METRICS.md. A candidate that cannot be scored at all
(malformed dates, a period that disagrees with the truth set) is recorded as a
hard failure rather than skipped — refusing to produce a scoreable timesheet is
a result, not a missing data point.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from score import _load, evaluate, truth_total_hours

CANDIDATE_PREFIX = "candidate-"


def _model_name(path: Path) -> str:
    return path.name[len(CANDIDATE_PREFIX) : -len(".json")]


def score_run(
    run_dir: Path,
    truth: dict[str, Any],
    policy: dict[str, Any] | None,
    *,
    write: bool = True,
) -> dict[str, Any]:
    candidates = sorted(
        path
        for path in run_dir.glob(f"{CANDIDATE_PREFIX}*.json")
        if not path.name.endswith(".raw.json")
    )
    if not candidates:
        raise SystemExit(f"no {CANDIDATE_PREFIX}*.json files in {run_dir}")

    # Validate the answer key up front. A malformed key makes every candidate
    # unscoreable, and the per-candidate handler below would turn that into N
    # identical errors plus a confident header total — which is exactly how the
    # raw-sum header used to print 10.00 h for a key the scorer had rejected.
    truth_total = truth_total_hours(truth)

    results: list[dict[str, Any]] = []
    for path in candidates:
        model = _model_name(path)
        try:
            result = evaluate(truth, _load(path), policy)
        except (ValueError, KeyError) as exc:
            results.append(
                {
                    "model": model,
                    "scored": False,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
            continue

        if write:
            (run_dir / f"score-{model}.json").write_text(
                json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
        results.append({"model": model, "scored": True, **result})

    # Unscoreable candidates sort last; among the rest, highest F1 wins.
    results.sort(
        key=lambda row: (
            row["scored"],
            row.get("accuracy", {}).get("f1", 0.0),
            -row.get("accuracy", {}).get("absolute_error_hours", 0.0),
        ),
        reverse=True,
    )

    scorecard = {
        "schema_version": 1,
        "run": run_dir.name,
        "period": truth["period"],
        "truth_total_hours": truth_total,
        "policy": policy,
        "models": results,
    }
    if write:
        (run_dir / "scorecard.json").write_text(
            json.dumps(scorecard, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    return scorecard


def render_markdown(scorecard: dict[str, Any]) -> str:
    header = (
        "| Model | F1 | Prec | Recall | Missed h | Over h | Bias h | "
        "Corr. cells | Unres. | Safety | Gate |"
    )
    divider = "|---|---|---|---|---|---|---|---|---|---|---|"
    lines = [
        f"### {scorecard['run']} — truth total "
        f"{scorecard['truth_total_hours']:.2f} h",
        "",
        header,
        divider,
    ]

    for row in scorecard["models"]:
        if not row["scored"]:
            lines.append(
                f"| `{row['model']}` | — | — | — | — | — | — | — | — | — | "
                f"**unscoreable** |"
            )
            continue
        accuracy = row["accuracy"]
        operational = row["operational"]
        gate = row["gate"]
        verdict = (
            "—"
            if gate["passed"] is None
            else ("**pass**" if gate["passed"] else "fail")
        )
        lines.append(
            f"| `{row['model']}` "
            f"| {accuracy['f1']:.3f} "
            f"| {accuracy['precision']:.3f} "
            f"| {accuracy['recall']:.3f} "
            f"| {accuracy['missed_hours']:.2f} "
            f"| {accuracy['false_positive_hours']:.2f} "
            f"| {row['hours']['total_bias']:+.2f} "
            f"| {accuracy['correction_cells']} "
            f"| {operational['unresolved_ratio']:.0%} "
            f"| {row['safety']['total_failures']} "
            f"| {verdict} |"
        )

    failures = [row for row in scorecard["models"] if not row["scored"]]
    if failures:
        lines += ["", "**Unscoreable:**"]
        lines += [f"- `{row['model']}` — {row['error']}" for row in failures]
    return "\n".join(lines)


GATE_MODES = ("all", "any")


def gate_verdict(scorecard: dict[str, Any], mode: str = "all") -> tuple[bool, str]:
    """Decide whether a run passes, and say why in one line.

    Two callers with opposite needs share this script. A release gate asks "is
    this safe to ship?"; a bake-off asks "which model is best?". The bake-off
    answer — any one candidate cleared the bar — is not an answer to the
    release question, so `all` is the default and `any` must be named.

    Either way, a run where nothing was gated does not pass. An ungated run
    means the gate evaluated no candidate, and reporting that as success turns
    "I checked nothing" into "everything is fine".
    """
    if mode not in GATE_MODES:
        raise ValueError(f"unknown gate mode {mode!r}")

    rows = scorecard["models"]
    unscoreable = [row["model"] for row in rows if not row["scored"]]
    gated = [row for row in rows if row["scored"] and row["gate"]["evaluated"]]

    if not gated:
        return False, (
            "no candidate was gated (no policy, or none scoreable) — "
            "an ungated run is not a passing run"
        )

    # An unscoreable candidate never reaches the gate, so under `all` it has to
    # be counted here or refusing to produce a timesheet would score as silence.
    if mode == "all" and unscoreable:
        return False, f"unscoreable candidates: {', '.join(sorted(unscoreable))}"

    failed = sorted(row["model"] for row in gated if not row["gate"]["passed"])
    if mode == "all":
        if failed:
            return False, f"gate failed for: {', '.join(failed)}"
        return True, f"all {len(gated)} gated candidates passed"

    passed = [row["model"] for row in gated if row["gate"]["passed"]]
    if not passed:
        return False, f"no gated candidate passed ({len(gated)} evaluated)"
    return True, f"{len(passed)} of {len(gated)} gated candidates passed (selection mode)"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--truth", type=Path, required=True)
    parser.add_argument("--policy", type=Path)
    parser.add_argument(
        "--gate-mode",
        choices=GATE_MODES,
        default="all",
        help=(
            "all (default, release-safe): every gated candidate must pass, and "
            "no candidate may be unscoreable. any: a single passing candidate "
            "is enough — model selection only, never a release gate."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print the scorecard without writing score-*.json",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    scorecard = score_run(
        args.run_dir,
        _load(args.truth),
        _load(args.policy) if args.policy else None,
        write=not args.dry_run,
    )
    print(render_markdown(scorecard))

    passed, reason = gate_verdict(scorecard, args.gate_mode)
    print(f"\n{'PASS' if passed else 'FAIL'} (--gate-mode {args.gate_mode}) — {reason}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
