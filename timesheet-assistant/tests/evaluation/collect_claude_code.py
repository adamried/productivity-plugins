#!/usr/bin/env python3
"""Collect privacy-preserving activity spans from Claude Code JSONL logs."""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

IDLE_GAP_MINUTES = 30
WRAP_UP_MINUTES = 10


def parse_timestamp(value: str) -> datetime:
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    return datetime.fromisoformat(value)


def message_text(message: Any) -> str:
    if not isinstance(message, dict):
        return ""
    content = message.get("content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(
            str(item.get("text", ""))
            for item in content
            if isinstance(item, dict) and item.get("type") == "text"
        )
    return ""


def iter_rows(root: Path) -> Iterable[dict[str, Any]]:
    for path in root.rglob("*.jsonl"):
        try:
            with path.open(encoding="utf-8") as handle:
                for line in handle:
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(row, dict):
                        yield row
        except (OSError, UnicodeError):
            continue


def collect(
    root: Path,
    start: str,
    end: str,
    work_item_pattern: str,
) -> dict[str, Any]:
    start_dt = parse_timestamp(start)
    end_dt = parse_timestamp(end)
    key_pattern = re.compile(work_item_pattern)
    sessions: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)

    for row in iter_rows(root):
        if row.get("type") not in {"user", "assistant"}:
            continue
        raw_timestamp = row.get("timestamp")
        session_id = row.get("sessionId")
        if not isinstance(raw_timestamp, str) or not isinstance(session_id, str):
            continue
        try:
            timestamp = parse_timestamp(raw_timestamp)
        except ValueError:
            continue
        if not start_dt <= timestamp < end_dt:
            continue

        identity = row.get("uuid") or (
            f"{raw_timestamp}:{row.get('type')}:{row.get('parentUuid', '')}"
        )
        keys: list[str] = []
        if row.get("type") == "user" and row.get("origin", {}).get("kind") == "human":
            keys = key_pattern.findall(message_text(row.get("message")))

        sessions[session_id][str(identity)] = {
            "timestamp": timestamp,
            "cwd": row.get("cwd"),
            "git_branch": row.get("gitBranch"),
            "work_keys": keys,
        }

    output: list[dict[str, Any]] = []
    for session_id, unique_events in sessions.items():
        events = sorted(unique_events.values(), key=lambda event: event["timestamp"])
        clusters: list[list[dict[str, Any]]] = []
        for event in events:
            if not clusters:
                clusters.append([event])
                continue
            gap = (event["timestamp"] - clusters[-1][-1]["timestamp"]).total_seconds() / 60
            if gap > IDLE_GAP_MINUTES:
                clusters.append([event])
            else:
                clusters[-1].append(event)

        for index, cluster in enumerate(clusters, start=1):
            if len(cluster) == 1:
                continue
            first = cluster[0]["timestamp"]
            last = cluster[-1]["timestamp"]
            span_minutes = (last - first).total_seconds() / 60
            if span_minutes < 2 and len(cluster) <= 2:
                continue

            cwd = next(
                (event["cwd"] for event in reversed(cluster) if event.get("cwd")),
                None,
            )
            branch = next(
                (
                    event["git_branch"]
                    for event in reversed(cluster)
                    if event.get("git_branch")
                ),
                None,
            )
            prompt_keys = Counter(
                key for event in cluster for key in event.get("work_keys", [])
            )
            if prompt_keys:
                work_key = prompt_keys.most_common(1)[0][0]
                confidence = 0.9
                attribution = "prompt-key"
            else:
                branch_keys = key_pattern.findall(branch or "")
                work_key = branch_keys[0] if branch_keys else None
                confidence = 0.85 if work_key else 0.0
                attribution = "branch-key" if work_key else "unattributed"

            output.append(
                {
                    "id": f"claude-code:{session_id}:{index}",
                    "source": "claude-code",
                    "session_id": session_id,
                    "start": first.isoformat(),
                    "end": last.isoformat(),
                    "duration_minutes": round(span_minutes + WRAP_UP_MINUTES, 3),
                    "event_count": len(cluster),
                    "cwd": cwd,
                    "git_branch": branch,
                    "work_key": work_key,
                    "confidence": confidence,
                    "attribution": attribution,
                }
            )

    output.sort(key=lambda item: (item["start"], item["id"]))
    return {
        "source": "claude-code",
        "status": "available",
        "period": {"start": start, "end_exclusive": end},
        "privacy": "timestamps, cwd, branch, and regex-matched work keys only",
        "sessions": output,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--logs", type=Path, default=Path.home() / ".claude/projects")
    parser.add_argument("--start", required=True, help="Inclusive ISO-8601 timestamp")
    parser.add_argument("--end", required=True, help="Exclusive ISO-8601 timestamp")
    parser.add_argument("--work-item-pattern", default=r"[A-Z][A-Z0-9]+-\d+")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    result = collect(args.logs.expanduser(), args.start, args.end, args.work_item_pattern)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
