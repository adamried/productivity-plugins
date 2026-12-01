import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2] / "skills/generate-timesheet/SKILL.md"


class SkillGuardrailTests(unittest.TestCase):
    def setUp(self):
        self.skill = SKILL.read_text(encoding="utf-8")

    def test_generation_skill_contains_bakeoff_guardrails(self):
        for phrase in (
            "Do not cluster separately per work key",
            "Billing-project allowlist",
            "Evidence conservation",
            "Local-date bounds",
            "Needs Mapping separation",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, self.skill)

    def test_mixed_key_apportionment_cites_the_rule_that_apportions(self):
        """Mixed-key apportionment is methodology §1, not §3 Rule B.

        §3 Rule B resolves *overlapping sessions on different billing projects*
        and its prescription is "keep both sessions and flag" — it apportions
        nothing. It also runs in Phase 3 (cross-source merge), one phase after
        the per-source clustering this step describes. §1 "Mixed-Key Sessions"
        is the rule that actually prorates a session across work keys.
        """
        self.assertIn('methodology §1 "Mixed-Key Sessions"', self.skill)
        self.assertNotIn(
            "§3 Rule B",
            self.skill,
            "Phase 2 clustering must not cite §3 Rule B for apportionment; "
            "§3 Rule B keeps both sessions and flags, and runs in Phase 3.",
        )


if __name__ == "__main__":
    unittest.main()
