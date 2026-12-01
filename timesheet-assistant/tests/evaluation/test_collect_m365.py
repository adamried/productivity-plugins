import sys
import unittest
from pathlib import Path

EVAL_DIR = Path(__file__).parent
sys.path.insert(0, str(EVAL_DIR))

from collect_m365 import normalize_call_result  # noqa: E402


class NormalizeCallResultTests(unittest.TestCase):
    def test_parses_single_json_text_content(self):
        raw = {
            "content": [{"type": "text", "text": '{"value":[{"subject":"A"}]}'}],
            "isError": False,
        }
        self.assertEqual(
            normalize_call_result(raw),
            {"value": [{"subject": "A"}]},
        )

    def test_preserves_non_json_content(self):
        raw = {
            "content": [{"type": "text", "text": "plain response"}],
            "isError": False,
        }
        self.assertEqual(normalize_call_result(raw), raw)

    def test_rejects_error_results(self):
        raw = {
            "content": [{"type": "text", "text": "Graph denied the request"}],
            "isError": True,
        }
        with self.assertRaisesRegex(RuntimeError, "Graph denied"):
            normalize_call_result(raw)


if __name__ == "__main__":
    unittest.main()
