#!/usr/bin/env python3
"""Fingerprint the prose that determines generated minutes.

The timesheet is produced by a model reading `skills/generate-timesheet/`. That
prose *is* the implementation: clustering parameters, session-duration formulas,
caps, multipliers, merge rules and the rounding policy all live there as English.
Editing any of it can move every number on the sheet.

Scores are therefore only meaningful against a stated revision of that prose. This
module reduces the skill tree to one digest so a scored result can name the exact
text it graded, and so a rewrite that changes the text fails loudly instead of
silently invalidating a published number.

    python3 methodology_fingerprint.py              # print both digests
    python3 methodology_fingerprint.py --write      # re-baseline after a re-score

Re-baselining is not a routine cleanup step. It asserts "the numbers in
`last_scored` were produced by this text", so it belongs in the same commit as a
fresh scorecard. See METRICS.md.

Two digests, and only one of them is the gate
---------------------------------------------
`combined` hashes every byte of the tracked tree. It is the gate: if it moved, a
published score no longer names the text it graded, full stop.

`constants` hashes only the numeric methodology that `methodology.py` can parse
out of the reference docs — gaps, caps, per-event baselines, multiplier
thresholds, confidence scores, the rounding policy. It exists to triage, because
`combined` alone cannot tell a portability rewrite from a changed cap and so
makes every edit look equally dangerous:

- same `constants`, changed `combined` — the parsed numbers did not move, so the
  likely blast radius is prose. Review the diff and possibly rebaseline.
- changed `constants` — minutes can move. Re-score; do not rebaseline alone.

An unchanged `constants` digest is **not** evidence of semantic equivalence. The
implementation is English: wording, ordering, worked examples and emphasis steer
the model with every parsed number untouched, and plenty of methodology lives in
prose this parser never reads. Never use `constants` to skip the gate, and never
report it as proof that behaviour is unchanged.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import os
from pathlib import Path
from typing import Any, Sequence

import methodology

EVAL_DIR = Path(__file__).parent
PLUGIN_ROOT = EVAL_DIR.parent.parent
# Overridable so a test can point the tracked tree at a fixture without editing
# the real skill files. Not a user-facing knob.
SKILL_DIR = Path(
    os.environ.get("TIMESHEET_SKILL_DIR", PLUGIN_ROOT / "skills" / "generate-timesheet")
)
BASELINE_PATH = EVAL_DIR / "methodology-baseline.json"


class EmptyMethodologyTreeError(RuntimeError):
    """The tracked skill tree is missing or holds no files.

    Hashing nothing yields the SHA-256 of the empty string — a stable, valid
    looking digest that means nothing. Emitting or baselining it would turn the
    drift guard into a guard over zero files, so this is a hard failure.
    """


def _digest(text: str) -> str:
    # Hash decoded text, not raw bytes, so a line-ending change on a Windows
    # checkout is not reported as a methodology change.
    return hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def tracked_files() -> list[Path]:
    """Every file the generating model can read, in stable order.

    Raises rather than returning an empty list: a zero-file surface is never a
    legitimate methodology, only a broken checkout or a wrong path.
    """
    if not SKILL_DIR.is_dir():
        raise EmptyMethodologyTreeError(
            f"tracked skill tree not found: {SKILL_DIR}\n"
            "Refusing to fingerprint nothing. Check out the plugin's "
            "skills/generate-timesheet tree, or fix the path, then re-run. "
            "Do not --write from here: it would baseline zero files."
        )
    files = sorted(path for path in SKILL_DIR.rglob("*") if path.is_file())
    if not files:
        raise EmptyMethodologyTreeError(
            f"tracked skill tree holds no files: {SKILL_DIR}\n"
            "Refusing to fingerprint nothing. Do not --write from here: it "
            "would baseline zero files and the drift guard would stop guarding."
        )
    return files


def file_digests() -> dict[str, str]:
    return {
        str(path.relative_to(PLUGIN_ROOT)): _digest(path.read_text(encoding="utf-8"))
        for path in tracked_files()
    }


def combined_digest(digests: dict[str, str]) -> str:
    """One digest over the whole surface, sensitive to renames and deletions."""
    payload = "\n".join(f"{name}:{digest}" for name, digest in sorted(digests.items()))
    return _digest(payload)


def constants_payload() -> dict[str, str]:
    """The parsed methodology constants, normalised for hashing.

    Keyed by dataclass field name so the payload is stable under reordering, and
    derived from `dataclasses.fields` so a newly declared constant is covered
    automatically rather than silently omitted. Raises
    `methodology.MethodologyDriftError` when a required reference document is
    missing or a constant can no longer be parsed — never a default.
    """
    parsed = methodology.load()
    payload: dict[str, str] = {}
    for field in dataclasses.fields(parsed):
        value = getattr(parsed, field.name)
        if dataclasses.is_dataclass(value):
            value = dataclasses.asdict(value)
        payload[field.name] = json.dumps(value, sort_keys=True, default=str)
    return payload


def constants_digest() -> str:
    """Digest of the parsed constants only, ignoring the prose around them.

    NOT a semantic-equivalence proof. The generating "implementation" is English:
    wording, ordering and emphasis steer the model even when every parsed number
    is identical. Read an unchanged constants digest as "the numbers this parser
    can see did not move", nothing stronger. `combined` remains the gate.
    """
    payload = constants_payload()
    return _digest("\n".join(f"{k}={payload[k]}" for k in sorted(payload)))


def fingerprint() -> dict[str, Any]:
    digests = file_digests()
    return {
        "combined": combined_digest(digests),
        "constants": constants_digest(),
        "files": digests,
    }


def load_baseline() -> dict[str, Any]:
    if not BASELINE_PATH.exists():
        raise SystemExit(
            f"no baseline at {BASELINE_PATH}; run methodology_fingerprint.py --write"
        )
    return json.loads(BASELINE_PATH.read_text(encoding="utf-8"))


def drift(baseline: dict[str, Any], current: dict[str, Any]) -> dict[str, list[str]]:
    """Which files moved, split by kind of move."""
    old, new = baseline.get("files", {}), current["files"]
    return {
        "changed": sorted(k for k in old.keys() & new.keys() if old[k] != new[k]),
        "added": sorted(new.keys() - old.keys()),
        "removed": sorted(old.keys() - new.keys()),
    }


def describe_drift(moves: dict[str, list[str]]) -> str:
    lines = []
    for kind in ("changed", "added", "removed"):
        for name in moves[kind]:
            lines.append(f"  {kind:>7}: {name}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write",
        action="store_true",
        help="rewrite the baseline to the current prose (do this with a re-score)",
    )
    args = parser.parse_args(argv)

    current = fingerprint()
    if args.write:
        existing = json.loads(BASELINE_PATH.read_text(encoding="utf-8")) if BASELINE_PATH.exists() else {}
        existing.update(current)
        BASELINE_PATH.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")
        print(f"baseline written: files={current['combined']} constants={current['constants']}")
        return 0

    print(f"files      {current['combined']}")
    print(f"constants  {current['constants']}")
    for name, digest in current["files"].items():
        print(f"  {digest[:12]}  {name}")
    print()
    print(
        "files     = every byte a generating model reads. This is the gate: if it\n"
        "            moved, a published score no longer names the text it graded.\n"
        "constants = the parsed numeric methodology only. Same constants with\n"
        "            changed files narrows the likely blast radius to prose, so\n"
        "            review and possibly rebaseline may be enough. Changed\n"
        "            constants means minutes can move: re-score.\n"
        "            It is NOT proof of semantic equivalence — prose steers the\n"
        "            model with every parsed number untouched."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
