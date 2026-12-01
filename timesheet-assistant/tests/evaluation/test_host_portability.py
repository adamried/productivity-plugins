"""The skills must execute on a host that is not Claude.

The plugin's "implementation" is prose a model reads, so portability is a
property of the wording, not of any runtime. A skill that says "use the
AskUserQuestion tool" or "Glob for `**/config.yaml`" names Claude Code
affordances; a host without them has been told to do something impossible and
has no documented fallback to fall back to. These tests hold the line at the
level the reviews failed on: a capability the host might happen to have does
not count unless the skill explicitly documents what to do when it is absent.
"""

import re
import unittest
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[2] / "skills"
GENERATE = SKILLS / "generate-timesheet/SKILL.md"
INTERACTIVE = {
    "timesheet-setup": SKILLS / "timesheet-setup/SKILL.md",
    "add-source": SKILLS / "add-source/SKILL.md",
    "remove-source": SKILLS / "remove-source/SKILL.md",
    "timesheet-tune": SKILLS / "timesheet-tune/SKILL.md",
}
ALL_SKILLS = {"generate-timesheet": GENERATE, **INTERACTIVE}


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class ConfigResolutionTests(unittest.TestCase):
    """Gap 1 — config discovery must not assume one host's folder model."""

    def test_every_skill_shares_one_documented_resolution_order(self):
        for name, path in ALL_SKILLS.items():
            with self.subTest(skill=name):
                self.assertIn("Config Resolution Order", read(path))

    def test_resolution_order_is_stated_in_the_generation_skill(self):
        skill = read(GENERATE)
        for phrase in (
            "TIMESHEET_CONFIG_HOME",        # 1. explicit user/environment path
            "conventional user config",     # 2. documented per-user location
            "repository or workspace",      # 3. repo-local, when one exists
            "Ask once",                     # 4. one clear prompt, then stop
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, skill)

    def test_no_skill_assumes_a_connected_project_folder(self):
        for name, path in ALL_SKILLS.items():
            with self.subTest(skill=name):
                self.assertNotIn("connected project folder", read(path))

    def test_paths_are_described_cross_platform(self):
        skill = read(GENERATE)
        self.assertIn("home directory", skill)
        for literal in ("/Users/", "/home/", "~/"):
            with self.subTest(literal=literal):
                for name, path in ALL_SKILLS.items():
                    self.assertNotIn(literal, read(path), f"{name} hardcodes {literal}")


class StructuredQuestioningTests(unittest.TestCase):
    """Gap 2 — interviews must be described as a capability, with a fallback."""

    def test_no_skill_mandates_a_named_question_tool(self):
        for name, path in INTERACTIVE.items():
            with self.subTest(skill=name):
                self.assertNotIn("**AskUserQuestion tool**", read(path))

    def test_named_question_tools_appear_only_as_examples(self):
        for name, path in INTERACTIVE.items():
            for line in read(path).splitlines():
                if "AskUserQuestion" in line:
                    with self.subTest(skill=name, line=line[:60]):
                        self.assertRegex(line, r"example|optional|such as")

    def test_each_interactive_skill_documents_the_capability_and_its_absence(self):
        for name, path in INTERACTIVE.items():
            text = read(path)
            for phrase in (
                "structured questioning",   # the capability, not the tool
                "numbered options inline",  # what to do when it is absent
            ):
                with self.subTest(skill=name, phrase=phrase):
                    self.assertIn(phrase, text)

    def test_each_interactive_skill_accepts_an_explicit_path(self):
        for name, path in INTERACTIVE.items():
            with self.subTest(skill=name):
                self.assertIn("explicit path", read(path))


class FileSearchTests(unittest.TestCase):
    """Gaps 2 and 6 — file search is an optimisation, never a requirement."""

    def test_no_skill_requires_a_recursive_glob_to_find_config(self):
        for name, path in ALL_SKILLS.items():
            with self.subTest(skill=name):
                self.assertNotIn("**/timesheet-config/config.yaml", read(path))

    def test_named_search_tools_appear_only_as_optional_examples(self):
        for name, path in ALL_SKILLS.items():
            for line in read(path).splitlines():
                if re.search(r"\bGlob\b", line):
                    with self.subTest(skill=name, line=line[:60]):
                        self.assertRegex(line, r"example|optional")

    def test_file_search_is_named_as_a_capability(self):
        for name, path in INTERACTIVE.items():
            with self.subTest(skill=name):
                self.assertIn("file-search capability", read(path))


class InlineCollectionTests(unittest.TestCase):
    """Gap 3 — "run it inline" must describe an algorithm, not a subagent."""

    def test_inline_is_the_documented_default_not_a_fallback_to_delegation(self):
        skill = read(GENERATE)
        self.assertIn("Inline (the portable default)", skill)
        self.assertNotIn(
            "If the Agent tool is unavailable or a collector fails, run that "
            "source inline using the same steps.",
            skill,
            "The old wording made inline a one-line escape hatch pointing back "
            "at collector steps; it must be a stated algorithm of its own.",
        )

    def test_parallelism_is_conditional_on_the_host(self):
        skill = read(GENERATE)
        self.assertIn("only if the host supports", skill)
        self.assertIn("Sequential execution is correct", skill)

    def test_per_source_status_is_recorded_with_all_three_outcomes(self):
        skill = read(GENERATE)
        for status in ("`available`", "`partial`", "`unavailable`"):
            with self.subTest(status=status):
                self.assertIn(status, skill)

    def test_missing_evidence_is_never_invented(self):
        skill = read(GENERATE)
        self.assertIn("Never invent", skill)
        self.assertIn("contributes zero sessions", skill)
        self.assertIn("Evidence conservation", skill)


class OptionalDelegationTests(unittest.TestCase):
    """Gap 4 — source-collector is a Claude-host optimisation, and says so."""

    def test_the_generation_skill_calls_delegation_optional(self):
        skill = read(GENERATE)
        self.assertIn("optional Claude-host optimisation", skill)
        self.assertIn("not required runtime behaviour", skill)

    def test_the_collector_agent_is_preserved_for_claude_hosts(self):
        collector = SKILLS.parent / "agents/source-collector.md"
        self.assertTrue(collector.is_file(), "agents/source-collector.md must stay")


class BillingTargetAbsenceTests(unittest.TestCase):
    """Gap 5 — no billing target is a normal run, not a degraded one."""

    def test_null_or_unavailable_target_skips_the_live_mapping_lookup(self):
        skill = read(GENERATE)
        self.assertIn("skip the live billing-mapping lookup", skill)
        self.assertIn("local `project-mapping.md`", skill)

    def test_unavailable_write_back_is_not_a_generation_failure(self):
        self.assertIn(
            "never a failure of timesheet generation",
            read(GENERATE),
        )


if __name__ == "__main__":
    unittest.main()
