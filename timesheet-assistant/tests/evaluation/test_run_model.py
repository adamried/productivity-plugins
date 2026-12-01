import sys
import unittest
from pathlib import Path

EVAL_DIR = Path(__file__).parent
sys.path.insert(0, str(EVAL_DIR))

from run_model import extract_candidate, instruction_bundle  # noqa: E402


class ExtractCandidateTests(unittest.TestCase):
    def test_extracts_candidate_between_tags(self):
        output = "noise\n<candidate-json>{\"period\":{\"start\":\"2026-09-07\",\"end\":\"2026-09-11\"},\"entries\":[]}</candidate-json>\nmore"
        candidate = extract_candidate(output)
        self.assertEqual(candidate["entries"], [])

    def test_extracts_last_candidate_when_prompt_echo_contains_tags(self):
        output = (
            "instruction between <candidate-json> and </candidate-json>\n"
            "<candidate-json>{\"period\":{},\"entries\":[]}</candidate-json>"
        )
        candidate = extract_candidate(output)
        self.assertEqual(candidate["entries"], [])

    def test_rejects_missing_tags(self):
        with self.assertRaisesRegex(ValueError, "candidate-json"):
            extract_candidate('{"entries": []}')

    def test_rejects_non_object_json(self):
        with self.assertRaisesRegex(ValueError, "object"):
            extract_candidate("<candidate-json>[]</candidate-json>")

    def test_includes_m365_adapter_for_microsoft_sources(self):
        plugin_root = Path(__file__).resolve().parents[2]
        bundle = instruction_bundle(
            plugin_root,
            {"source_status": {"calendar": {}, "email": {}, "teams": {}}},
        )
        self.assertIn("# Adapter: Microsoft 365 (Calendar, Email, Teams)", bundle)
        self.assertEqual(bundle.count("# Adapter: Microsoft 365 (Calendar, Email, Teams)"), 1)


if __name__ == "__main__":
    unittest.main()
