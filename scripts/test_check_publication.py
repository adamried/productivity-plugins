#!/usr/bin/env python3
"""Tests for the pre-publication check.

Hermetic: every test builds a throwaway git repo and points the checker at it,
so nothing here depends on the state of the repo being checked — including this
one. Run from anywhere:

    python3 scripts/test_check_publication.py
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_publication as cp


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


class _TempRepo(unittest.TestCase):
    """A git repo with tracked files, thrown away after each test."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        _git(self.repo, "init", "-q")

    def track(self, relative: str, text: str) -> Path:
        path = self.repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        _git(self.repo, "add", "--", relative)
        return path

    def denylist(self, text: str) -> Path:
        path = self.repo / "denylist.txt"
        path.write_text(text, encoding="utf-8")
        return path


class WorkItemPrefixTests(_TempRepo):
    """The defect: a private work-item code passes a name-only denylist.

    A client name is a word, so substring matching finds it. An internal
    work-item code is a *family* — `ZQ-20810` and `ZQ-21665` share only a
    prefix — and no single substring catches the family without also catching
    the synthetic examples the docs are required to show. These tests use the
    fictional `ZQ` prefix throughout, so this file carries no private data even
    while it proves that private data is caught.
    """

    def test_work_item_code_with_denylisted_prefix_is_reported(self):
        self.track("docs/metrics.md", "a model attributed the work to `ZQ-20810` anyway")
        deny = self.denylist("work-item-prefix: ZQ\n")

        failures = cp.check_content(
            cp.tracked_files(self.repo), cp.load_denylist(deny), self.repo
        )

        self.assertEqual(len(failures), 1, failures)
        self.assertIn("docs/metrics.md", failures[0])

    def test_synthetic_examples_from_other_prefixes_are_not_reported(self):
        """Acme/Contoso examples are documentation the policy mandates.

        A generic `[A-Z]{2,}-\\d+` ticket regex would reject these, which would
        make the check unrunnable against its own policy file.
        """
        self.track(
            "docs/publication.md",
            "Acme - CAP - ACM-1042 - Checkout Redesign\n"
            "Contoso - CAP - CTS-10042 - Payment Methods Management\n",
        )
        deny = self.denylist("work-item-prefix: ZQ\n")

        failures = cp.check_content(
            cp.tracked_files(self.repo), cp.load_denylist(deny), self.repo
        )

        self.assertEqual(failures, [])

    def test_prefix_match_requires_the_code_shape(self):
        """`ZQ` alone is a two-letter substring; only `ZQ-<digits>` is a code."""
        self.track("docs/prose.md", "the ZQuery subsystem and zqueue helper\n")
        deny = self.denylist("work-item-prefix: ZQ\n")

        failures = cp.check_content(
            cp.tracked_files(self.repo), cp.load_denylist(deny), self.repo
        )

        self.assertEqual(failures, [])

    def test_prefix_match_is_case_insensitive(self):
        self.track("docs/lower.md", "see zq-441 for context\n")
        deny = self.denylist("work-item-prefix: ZQ\n")

        failures = cp.check_content(
            cp.tracked_files(self.repo), cp.load_denylist(deny), self.repo
        )

        self.assertEqual(len(failures), 1, failures)

    def test_failure_text_does_not_echo_the_private_code(self):
        """Output gets pasted into tickets and chat. It must not leak the thing
        it is protecting — neither the matched code nor the configured prefix."""
        self.track("docs/metrics.md", "attributed to `ZQ-20810`\n")
        deny = self.denylist("work-item-prefix: ZQ\n")

        failures = cp.check_content(
            cp.tracked_files(self.repo), cp.load_denylist(deny), self.repo
        )

        joined = "\n".join(failures)
        self.assertNotIn("ZQ-20810", joined)
        self.assertNotIn("20810", joined)
        self.assertNotIn("ZQ", joined)


class ClientNameTests(_TempRepo):
    def test_denylisted_name_is_reported(self):
        self.track("README.md", "built for Initech during 2026\n")
        deny = self.denylist("Initech\n")

        failures = cp.check_content(
            cp.tracked_files(self.repo), cp.load_denylist(deny), self.repo
        )

        self.assertEqual(len(failures), 1, failures)
        self.assertIn("README.md", failures[0])

    def test_name_match_is_case_insensitive(self):
        self.track("README.md", "built for INITECH\n")
        deny = self.denylist("Initech\n")

        failures = cp.check_content(
            cp.tracked_files(self.repo), cp.load_denylist(deny), self.repo
        )

        self.assertEqual(len(failures), 1, failures)

    def test_name_failure_text_does_not_echo_the_name(self):
        self.track("README.md", "built for Initech\n")
        deny = self.denylist("Initech\n")

        failures = cp.check_content(
            cp.tracked_files(self.repo), cp.load_denylist(deny), self.repo
        )

        self.assertNotIn("Initech", "\n".join(failures))

    def test_gitignore_is_exempt(self):
        """.gitignore has to name the paths it excludes."""
        self.track(".gitignore", "docs/CE - Initech notes.md\n")
        deny = self.denylist("Initech\n")

        failures = cp.check_content(
            cp.tracked_files(self.repo), cp.load_denylist(deny), self.repo
        )

        self.assertEqual(failures, [])


class DenylistParsingTests(_TempRepo):
    def test_comments_and_blank_lines_are_ignored(self):
        deny = self.denylist("# a comment\n\n  \nInitech\n")
        parsed = cp.load_denylist(deny)
        self.assertEqual(parsed.names, ["Initech"])
        self.assertEqual(parsed.work_item_prefixes, [])

    def test_both_kinds_parse_from_one_file(self):
        deny = self.denylist("Initech\nwork-item-prefix: ZQ\nwork-item-prefix: AB\n")
        parsed = cp.load_denylist(deny)
        self.assertEqual(parsed.names, ["Initech"])
        self.assertEqual(parsed.work_item_prefixes, ["ZQ", "AB"])

    def test_prefix_directive_tolerates_spacing_and_case(self):
        deny = self.denylist("Work-Item-Prefix:ZQ\nwork-item-prefix:   ab  \n")
        parsed = cp.load_denylist(deny)
        self.assertEqual(parsed.work_item_prefixes, ["ZQ", "ab"])

    def test_a_missing_denylist_is_empty_not_an_error(self):
        parsed = cp.load_denylist(self.repo / "nope.txt")
        self.assertEqual(parsed.names, [])
        self.assertEqual(parsed.work_item_prefixes, [])
        self.assertFalse(parsed.configured)

    def test_a_denylist_with_entries_reports_itself_configured(self):
        parsed = cp.load_denylist(self.denylist("work-item-prefix: ZQ\n"))
        self.assertTrue(parsed.configured)

    def test_an_unparseable_directive_is_rejected_loudly(self):
        """A typo'd directive must not silently become a substring name —
        that is a screen the operator believes is running and is not."""
        deny = self.denylist("work-item-prefix\nInitech\n")
        with self.assertRaises(ValueError):
            cp.load_denylist(deny)

    def test_the_shipped_example_file_parses(self):
        example = cp.REPO_ROOT / "scripts" / "publication-denylist.txt.example"
        parsed = cp.load_denylist(example)
        self.assertEqual(parsed.names, [])
        self.assertEqual(parsed.work_item_prefixes, [])

    def test_the_example_file_documents_the_prefix_directive(self):
        example = cp.REPO_ROOT / "scripts" / "publication-denylist.txt.example"
        self.assertIn("work-item-prefix", example.read_text(encoding="utf-8"))


class ForbiddenPathTests(_TempRepo):
    def test_a_tracked_answer_key_fails(self):
        self.track(
            "timesheet-assistant/tests/evaluation/truth/2026-09-07.json", "{}\n"
        )
        failures = cp.check_paths(cp.tracked_files(self.repo))
        self.assertEqual(len(failures), 1, failures)

    def test_the_truth_readme_is_allowed(self):
        self.track("timesheet-assistant/tests/evaluation/truth/README.md", "# keys\n")
        self.assertEqual(cp.check_paths(cp.tracked_files(self.repo)), [])


class RealRepoTests(unittest.TestCase):
    def test_this_repo_has_no_forbidden_paths_tracked(self):
        self.assertEqual(cp.check_paths(cp.tracked_files(cp.REPO_ROOT)), [])


if __name__ == "__main__":
    unittest.main()
