import json
import sys
import tempfile
import unittest
from pathlib import Path

EVAL_DIR = Path(__file__).parent
sys.path.insert(0, str(EVAL_DIR))

from collect_claude_code import collect  # noqa: E402


class ClaudeCodeCollectorTests(unittest.TestCase):
    def write_log(self, root: Path, rows: list[dict]) -> None:
        path = root / "project" / "session.jsonl"
        path.parent.mkdir(parents=True)
        path.write_text("\n".join(json.dumps(row) for row in rows) + "\n")

    def test_extracts_metadata_and_key_without_prompt_content(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_log(
                root,
                [
                    {
                        "type": "user",
                        "timestamp": "2026-09-10T16:00:00Z",
                        "sessionId": "session-1",
                        "uuid": "u1",
                        "cwd": "/work/repo",
                        "gitBranch": "feature/ACM-123-test",
                        "origin": {"kind": "human"},
                        "message": {
                            "role": "user",
                            "content": "Secret words about ACM-123 that must not leak",
                        },
                    },
                    {
                        "type": "assistant",
                        "timestamp": "2026-09-10T16:20:00Z",
                        "sessionId": "session-1",
                        "uuid": "a1",
                        "cwd": "/work/repo",
                        "gitBranch": "feature/ACM-123-test",
                    },
                ],
            )
            result = collect(
                root,
                "2026-09-10T00:00:00Z",
                "2026-09-11T00:00:00Z",
                r"[A-Z][A-Z0-9]+-\d+",
            )

        self.assertEqual(len(result["sessions"]), 1)
        session = result["sessions"][0]
        self.assertEqual(session["work_key"], "ACM-123")
        self.assertEqual(session["duration_minutes"], 30.0)
        self.assertNotIn("Secret", json.dumps(result))

    def test_splits_on_idle_gap_and_discards_single_exchange_noise(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_log(
                root,
                [
                    {
                        "type": "user",
                        "timestamp": "2026-09-10T16:00:00Z",
                        "sessionId": "s",
                        "uuid": "1",
                    },
                    {
                        "type": "assistant",
                        "timestamp": "2026-09-10T16:10:00Z",
                        "sessionId": "s",
                        "uuid": "2",
                    },
                    {
                        "type": "user",
                        "timestamp": "2026-09-10T17:00:00Z",
                        "sessionId": "s",
                        "uuid": "3",
                    },
                ],
            )
            result = collect(
                root,
                "2026-09-10T00:00:00Z",
                "2026-09-11T00:00:00Z",
                r"[A-Z][A-Z0-9]+-\d+",
            )

        self.assertEqual(len(result["sessions"]), 1)
        self.assertEqual(result["sessions"][0]["duration_minutes"], 20.0)

    def test_deduplicates_copied_session_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            rows = [
                {
                    "type": "user",
                    "timestamp": "2026-09-10T16:00:00Z",
                    "sessionId": "s",
                    "uuid": "1",
                },
                {
                    "type": "assistant",
                    "timestamp": "2026-09-10T16:10:00Z",
                    "sessionId": "s",
                    "uuid": "2",
                },
            ]
            self.write_log(root, rows)
            duplicate = root / "copy" / "duplicate.jsonl"
            duplicate.parent.mkdir(parents=True)
            duplicate.write_text("\n".join(json.dumps(row) for row in rows) + "\n")

            result = collect(
                root,
                "2026-09-10T00:00:00Z",
                "2026-09-11T00:00:00Z",
                r"[A-Z][A-Z0-9]+-\d+",
            )

        self.assertEqual(len(result["sessions"]), 1)
        self.assertEqual(result["sessions"][0]["event_count"], 2)


if __name__ == "__main__":
    unittest.main()
