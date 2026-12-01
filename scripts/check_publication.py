#!/usr/bin/env python3
"""Pre-publication check for tracked private data.

Run from anywhere:

    python3 scripts/check_publication.py

Exits non-zero if a path that must never be committed is tracked by git, or if
a tracked file mentions something from the local denylist. See PUBLICATION.md
for the policy this enforces and the reasoning behind it.

The denylist expresses two kinds of private data, because they hide
differently. A client name is a word, so a substring match finds it. An
internal work-item code is a *family*: the codes differ but share a prefix, and
no single substring catches the family without also catching the synthetic
`ACM-1042` / `CTS-10042` examples the policy requires the docs to show. So
prefixes are declared separately and matched as a code shape.

Pure stdlib, no POSIX-only assumptions — this runs on macOS, Linux and Windows.
"""

from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DENYLIST = REPO_ROOT / "scripts" / "publication-denylist.txt"

# Posix-style glob patterns, matched against git's forward-slash paths. Git
# reports paths with "/" on every platform, so this stays portable.
FORBIDDEN_PATHS = (
    ("timesheet-assistant/tests/evaluation/runs/*", "collected evidence from live work accounts"),
    ("timesheet-assistant/tests/evaluation/truth/*.json", "adjudicated answer key (real billable hours)"),
    ("timesheet-assistant/docs/CE - *.md", "stray config note naming a client in its filename"),
)

# Files that are allowed to contain denylisted names, because keeping the name
# out of them is either impossible or pointless.
DENYLIST_EXEMPT = (".gitignore",)

# Binary-ish extensions we do not scan.
SKIP_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".pdf", ".zip", ".ico", ".woff", ".woff2"}

WORK_ITEM_PREFIX_DIRECTIVE = "work-item-prefix"


@dataclass
class Denylist:
    """Parsed local denylist. Entries are numbered so failures can cite one
    without reprinting it: this output gets pasted into tickets and chat."""

    names: list[str] = field(default_factory=list)
    work_item_prefixes: list[str] = field(default_factory=list)

    @property
    def configured(self) -> bool:
        return bool(self.names or self.work_item_prefixes)

    @property
    def entry_count(self) -> int:
        return len(self.names) + len(self.work_item_prefixes)


def tracked_files(root: Path = REPO_ROOT) -> list[str]:
    """Every path git currently tracks, as forward-slash relative strings."""
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=root,
        capture_output=True,
        check=True,
    )
    return [p for p in result.stdout.decode("utf-8").split("\0") if p]


def load_denylist(path: Path = DENYLIST) -> Denylist:
    """Parse the local denylist. A missing file is empty, not an error."""
    denylist = Denylist()
    if not Path(path).exists():
        return denylist

    for number, raw in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.lower().startswith(WORK_ITEM_PREFIX_DIRECTIVE):
            _, separator, value = line.partition(":")
            value = value.strip()
            if not separator or not value:
                # A typo'd directive must not fall through to a substring name:
                # that would leave the operator believing a screen is running
                # when it is not.
                raise ValueError(
                    f"{path}:{number}: expected "
                    f"'{WORK_ITEM_PREFIX_DIRECTIVE}: <PREFIX>'"
                )
            denylist.work_item_prefixes.append(value)
            continue
        denylist.names.append(line)
    return denylist


def check_paths(paths: list[str]) -> list[str]:
    failures = []
    for path in paths:
        for pattern, why in FORBIDDEN_PATHS:
            if fnmatch(path, pattern):
                failures.append(f"tracked private data: {path}\n    ({why})")
    return failures


def _work_item_pattern(prefix: str) -> re.Pattern[str]:
    """`PREFIX-<digits>` as a whole token.

    Deliberately narrower than a generic `[A-Z]+-\\d+` ticket regex, which
    would reject the synthetic `ACM-1042` / `CTS-10042` examples PUBLICATION.md
    is required to carry — making the check unable to pass its own policy file.
    Narrower than a bare substring too: a two-letter prefix would otherwise
    flag every unrelated word that happens to contain those letters.
    """
    return re.compile(rf"\b{re.escape(prefix)}-\d+\b", re.IGNORECASE)


def check_content(
    paths: list[str], denylist: Denylist, root: Path = REPO_ROOT
) -> list[str]:
    if not denylist.configured:
        return []

    names = [(index, name.lower()) for index, name in enumerate(denylist.names, 1)]
    prefixes = [
        (index, _work_item_pattern(prefix))
        for index, prefix in enumerate(denylist.work_item_prefixes, 1)
    ]

    failures = []
    for path in paths:
        if path in DENYLIST_EXEMPT:
            continue
        file_path = Path(root) / path
        if file_path.suffix.lower() in SKIP_SUFFIXES or not file_path.is_file():
            continue
        try:
            text = file_path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        lowered = text.lower()
        # Report the file and which denylist entry fired, never the matched text
        # or the entry itself — this output may be pasted somewhere less private
        # than the repo.
        for index, needle in names:
            if needle in lowered:
                failures.append(
                    f"denylisted name (entry {index}) appears in tracked file: {path}"
                )
        for index, pattern in prefixes:
            if pattern.search(text):
                failures.append(
                    f"private work-item code (prefix entry {index}) "
                    f"appears in tracked file: {path}"
                )
    return failures


def main() -> int:
    paths = tracked_files()
    try:
        denylist = load_denylist()
    except ValueError as exc:
        print(f"FAIL — unreadable denylist: {exc}", file=sys.stderr)
        return 2

    failures = check_paths(paths) + check_content(paths, denylist)

    if failures:
        print("FAIL — this repo is not safe to publish:\n", file=sys.stderr)
        for failure in failures:
            print(f"  - {failure}", file=sys.stderr)
        print("\nSee PUBLICATION.md.", file=sys.stderr)
        return 1

    print(f"OK — {len(paths)} tracked files, no forbidden paths.")
    if denylist.configured:
        print(
            f"OK — no denylisted name ({len(denylist.names)} configured) and no "
            f"private work-item code ({len(denylist.work_item_prefixes)} prefixes "
            "configured) in a tracked file."
        )
    else:
        print(
            "NOTE — no local denylist at scripts/publication-denylist.txt, so client\n"
            "       names and private work-item codes were not checked. Copy the\n"
            "       .example file to enable it."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
