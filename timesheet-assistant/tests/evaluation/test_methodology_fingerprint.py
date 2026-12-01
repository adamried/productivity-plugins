import contextlib
import dataclasses
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

EVAL_DIR = Path(__file__).parent
sys.path.insert(0, str(EVAL_DIR))

import methodology  # noqa: E402
import methodology_fingerprint as mf  # noqa: E402


@contextlib.contextmanager
def _attr(module, name, value):
    """Temporarily point a module-level path somewhere else."""
    original = getattr(module, name)
    setattr(module, name, value)
    try:
        yield
    finally:
        setattr(module, name, original)


class TestSkillTreeMatchesBaseline(unittest.TestCase):
    """The guard itself: generated numbers are only valid for a stated revision."""

    def test_skill_tree_has_not_drifted_from_the_scored_revision(self):
        baseline = mf.load_baseline()
        current = mf.fingerprint()
        if baseline["combined"] == current["combined"]:
            return

        moves = mf.drift(baseline, current)
        self.fail(
            "The generate-timesheet prose changed, so any published score is stale.\n"
            f"{mf.describe_drift(moves)}\n\n"
            "This is expected after a rewrite. Re-score the affected runs, then run\n"
            "  python3 methodology_fingerprint.py --write\n"
            "in the same commit as the new scorecard. Do not re-baseline on its own —\n"
            "that silently reattributes old numbers to new text."
        )


class TestFingerprintDetectsChanges(unittest.TestCase):
    """A guard that cannot fail is not a guard. Prove each kind of drift trips it."""

    def setUp(self):
        self.baseline = {
            "files": {
                "skills/generate-timesheet/SKILL.md": "aaa",
                "skills/generate-timesheet/references/methodology.md": "bbb",
            }
        }
        self.baseline["combined"] = mf.combined_digest(self.baseline["files"])

    def _current(self, files):
        return {"combined": mf.combined_digest(files), "files": files}

    def test_edited_file_changes_the_combined_digest(self):
        current = self._current(
            {
                "skills/generate-timesheet/SKILL.md": "aaa",
                "skills/generate-timesheet/references/methodology.md": "CHANGED",
            }
        )
        self.assertNotEqual(self.baseline["combined"], current["combined"])
        self.assertEqual(
            mf.drift(self.baseline, current)["changed"],
            ["skills/generate-timesheet/references/methodology.md"],
        )

    def test_added_file_changes_the_combined_digest(self):
        files = dict(self.baseline["files"])
        files["skills/generate-timesheet/references/adapters/new.md"] = "ccc"
        current = self._current(files)
        self.assertNotEqual(self.baseline["combined"], current["combined"])
        self.assertEqual(
            mf.drift(self.baseline, current)["added"],
            ["skills/generate-timesheet/references/adapters/new.md"],
        )

    def test_removed_file_changes_the_combined_digest(self):
        files = {"skills/generate-timesheet/SKILL.md": "aaa"}
        current = self._current(files)
        self.assertNotEqual(self.baseline["combined"], current["combined"])
        self.assertEqual(
            mf.drift(self.baseline, current)["removed"],
            ["skills/generate-timesheet/references/methodology.md"],
        )

    def test_rename_alone_is_drift(self):
        """Same content under a new path still moves the surface a model reads."""
        current = self._current(
            {
                "skills/generate-timesheet/SKILL.md": "aaa",
                "skills/generate-timesheet/references/method.md": "bbb",
            }
        )
        self.assertNotEqual(self.baseline["combined"], current["combined"])

    def test_line_endings_alone_are_not_drift(self):
        """A Windows checkout must not read as a methodology change."""
        with tempfile.TemporaryDirectory() as tmp:
            unix = Path(tmp) / "unix.md"
            windows = Path(tmp) / "windows.md"
            unix.write_bytes(b"cap: 90 minutes\nround: nearest 0.25\n")
            windows.write_bytes(b"cap: 90 minutes\r\nround: nearest 0.25\r\n")
            self.assertEqual(
                mf._digest(unix.read_text(encoding="utf-8")),
                mf._digest(windows.read_text(encoding="utf-8")),
            )


class TestRealSkillTreeIsCovered(unittest.TestCase):
    def test_fingerprint_covers_the_whole_generating_surface(self):
        """Every file the model reads is hashed, not just the two obvious ones."""
        names = set(mf.fingerprint()["files"])
        self.assertIn("skills/generate-timesheet/SKILL.md", names)
        self.assertIn("skills/generate-timesheet/references/methodology.md", names)
        self.assertTrue(
            any("references/adapters/" in name for name in names),
            "adapter files carry clustering parameters and caps; they must be covered",
        )
        on_disk = {
            str(path.relative_to(mf.PLUGIN_ROOT))
            for path in mf.SKILL_DIR.rglob("*")
            if path.is_file()
        }
        self.assertEqual(names, on_disk)

    def test_a_real_edit_to_the_real_tree_trips_the_guard(self):
        """End to end, against the actual file, then restored."""
        skill = mf.SKILL_DIR / "SKILL.md"
        original = skill.read_bytes()
        baseline = mf.fingerprint()
        try:
            skill.write_text(
                original.decode("utf-8") + "\n<!-- deliberate methodology change -->\n",
                encoding="utf-8",
            )
            after = mf.fingerprint()
            self.assertNotEqual(baseline["combined"], after["combined"])
            self.assertEqual(
                mf.drift(baseline, after)["changed"],
                ["skills/generate-timesheet/SKILL.md"],
            )
        finally:
            skill.write_bytes(original)
        self.assertEqual(mf.fingerprint()["combined"], baseline["combined"])


class TestCli(unittest.TestCase):
    def test_bare_invocation_prints_the_combined_digest(self):
        proc = subprocess.run(
            [sys.executable, str(EVAL_DIR / "methodology_fingerprint.py")],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn(mf.fingerprint()["combined"], proc.stdout)

    def test_baseline_records_the_unreleased_changes(self):
        """Every unscored methodology edit stays visible until a score lands.

        Deliberately asserts the list is non-empty rather than a count: a
        hard-coded number goes stale on the next recorded edit and teaches
        whoever hits it to adjust the number instead of reading the list.
        """
        baseline = json.loads(mf.BASELINE_PATH.read_text(encoding="utf-8"))
        self.assertIsNone(
            baseline["last_scored"],
            "last_scored is set, so this assertion should now check the scorecard",
        )
        self.assertTrue(baseline["unreleased_methodology_changes"])


EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()


class TestEmptyOrMissingTreeFailsLoudly(unittest.TestCase):
    """An absent skill tree must not fingerprint as the SHA-256 of nothing.

    The digest of an empty surface is well formed, stable and entirely
    meaningless. If it can be printed or written, the recovery guidance in this
    module ("run --write") can baseline zero files, and the guard that exists to
    catch prose drift silently stops guarding.
    """

    def test_missing_skill_dir_raises_instead_of_digesting_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            with _attr(mf, "SKILL_DIR", Path(tmp) / "does-not-exist"):
                with self.assertRaises(mf.EmptyMethodologyTreeError):
                    mf.fingerprint()

    def test_empty_skill_dir_raises_instead_of_digesting_nothing(self):
        """Directories but no readable files is still a zero-file surface."""
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp) / "generate-timesheet"
            (empty / "references").mkdir(parents=True)
            with _attr(mf, "SKILL_DIR", empty):
                with self.assertRaises(mf.EmptyMethodologyTreeError):
                    mf.fingerprint()

    def test_empty_tree_never_yields_the_empty_digest(self):
        """Whatever the failure mode, e3b0c442... must never be returned."""
        with tempfile.TemporaryDirectory() as tmp:
            with _attr(mf, "SKILL_DIR", Path(tmp) / "gone"):
                try:
                    produced = mf.fingerprint()["combined"]
                except mf.EmptyMethodologyTreeError:
                    return
        self.assertNotEqual(produced, EMPTY_SHA256)

    def test_empty_tree_cannot_be_written_to_the_baseline(self):
        """--write against an empty tree must leave the baseline byte-identical."""
        with tempfile.TemporaryDirectory() as tmp:
            baseline = Path(tmp) / "methodology-baseline.json"
            before = json.dumps({"combined": "sentinel", "files": {"a": "b"}})
            baseline.write_text(before, encoding="utf-8")
            with _attr(mf, "SKILL_DIR", Path(tmp) / "gone"), _attr(
                mf, "BASELINE_PATH", baseline
            ):
                with self.assertRaises(mf.EmptyMethodologyTreeError):
                    mf.main(["--write"])
            self.assertEqual(baseline.read_text(encoding="utf-8"), before)

    def test_cli_exits_nonzero_and_prints_no_digest_for_an_empty_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [sys.executable, str(EVAL_DIR / "methodology_fingerprint.py")],
                capture_output=True,
                text=True,
                env={**os.environ, "TIMESHEET_SKILL_DIR": str(Path(tmp) / "gone")},
            )
        self.assertNotEqual(proc.returncode, 0, proc.stdout)
        self.assertNotIn(EMPTY_SHA256, proc.stdout)


class TestConstantsDigest(unittest.TestCase):
    """An *additional* digest over the parsed numeric constants.

    The file fingerprint answers "did the prose move". It cannot tell a
    portability rewrite from a change to a cap, so every edit reads as equally
    dangerous. The constants digest narrows that: identical constants plus
    changed files means review and possibly rebaseline may be enough; changed
    constants means the numbers can move and a re-score is required.

    It is strictly additive. Prose can steer the model with every parsed
    constant untouched, so an unchanged constants digest is never evidence of
    semantic equivalence, and the file fingerprint stays the gate.
    """

    def setUp(self):
        methodology.load.cache_clear()
        self.addCleanup(methodology.load.cache_clear)

    def test_constants_digest_is_deterministic(self):
        self.assertEqual(mf.constants_digest(), mf.constants_digest())

    def test_constants_digest_is_reported_alongside_the_file_digest(self):
        current = mf.fingerprint()
        self.assertEqual(current["constants"], mf.constants_digest())
        self.assertNotEqual(
            current["constants"],
            current["combined"],
            "the two digests must be distinguishable in a report",
        )

    def test_prose_only_change_leaves_the_constants_digest_stable(self):
        """A portability rewrite that touches no parsed constant.

        The file digest must move (it is the conservative gate) while the
        constants digest holds, which is the whole point of adding it.
        """
        core = methodology.REFERENCES / "methodology.md"
        original = core.read_bytes()
        before_files = mf.fingerprint()["combined"]
        before_constants = mf.constants_digest()
        try:
            core.write_text(
                original.decode("utf-8")
                + "\n<!-- editorial note: no parameter, cap or formula touched -->\n",
                encoding="utf-8",
            )
            methodology.load.cache_clear()
            self.assertNotEqual(before_files, mf.fingerprint()["combined"])
            self.assertEqual(before_constants, mf.constants_digest())
        finally:
            core.write_bytes(original)
            methodology.load.cache_clear()

    def test_changed_numeric_constant_changes_the_constants_digest(self):
        """Edit the multiplier cap ×2.0 → ×3.0; the digest must move."""
        core = methodology.REFERENCES / "methodology.md"
        original = core.read_bytes()
        text = original.decode("utf-8")
        self.assertIn("must not exceed **×2.0**", text)
        before_constants = mf.constants_digest()
        try:
            core.write_text(
                text.replace("must not exceed **×2.0**", "must not exceed **×3.0**", 1),
                encoding="utf-8",
            )
            methodology.load.cache_clear()
            self.assertEqual(methodology.load().multiplier_cap, 3.0)
            self.assertNotEqual(before_constants, mf.constants_digest())
        finally:
            core.write_bytes(original)
            methodology.load.cache_clear()
        self.assertEqual(mf.constants_digest(), before_constants)

    def test_missing_methodology_document_raises(self):
        """No silent fallback when a required reference doc is absent."""
        with tempfile.TemporaryDirectory() as tmp:
            with _attr(methodology, "REFERENCES", Path(tmp) / "references"):
                methodology.load.cache_clear()
                with self.assertRaises(methodology.MethodologyDriftError):
                    mf.constants_digest()

    def test_constants_digest_covers_every_declared_field(self):
        """A field added to the dataclass must enter the digest, not be forgotten."""
        covered = set(mf.constants_payload())
        declared = {f.name for f in dataclasses.fields(methodology.Methodology)}
        self.assertEqual(covered, declared)

    def test_cli_reports_both_digests_and_labels_their_meaning(self):
        proc = subprocess.run(
            [sys.executable, str(EVAL_DIR / "methodology_fingerprint.py")],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn(mf.fingerprint()["combined"], proc.stdout)
        self.assertIn(mf.constants_digest(), proc.stdout)
        self.assertIn("constants", proc.stdout)


if __name__ == "__main__":
    unittest.main()
