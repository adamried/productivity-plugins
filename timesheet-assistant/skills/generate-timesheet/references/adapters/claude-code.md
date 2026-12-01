# Adapter: Claude Code Sessions

Local Claude Code session logs as activity evidence. This is the strongest duration signal for developers — real wall-clock spans, including investigation that never produces a commit. **Calibration pending** — validate against a pilot dev's week before team rollout.

## Privacy Contract (non-negotiable)

Extract ONLY: entry timestamps, session working directory / git repo / branch, and matches of `work_item_pattern` in user messages. Never read, quote, summarize, or copy transcript content into the timesheet, flags, or any output. Flags reference session id + repo + time window only. If a session can't be attributed without reading content, flag it unattributed — do not read deeper.

## 1. Metadata

```yaml
adapter: claude-code
roles: [activity]
tier: 2
identity_keys: []                      # local logs belong to the machine's user
settings_keys: [logs_path, work_item_pattern]
```

## 2. Tool Binding

Local-file source — no MCP tools. Requires shell/file access on the machine holding the logs (the dev's own machine running Claude Code).

| Capability | Binding |
|------------|---------|
| locate session logs | Bash: list `<logs_path>/*/**.jsonl` (default `~/.claude/projects/`) |
| read entry timestamps + metadata | Bash (`jq` over jsonl) or Read — timestamps, cwd, git branch, message role only |

**Invalid bindings (observed):** session-listing MCP tools (e.g., Cowork's `session_info` list/read) are NOT a valid binding — they see only Cowork sessions, not Claude Code activity, and expose no reliable per-entry timestamps. If direct file access to `logs_path` is unavailable (sandboxed/Cowork runtime without the user's home dir), the probe MUST fail with: "claude-code source unavailable in this runtime — run where Claude Code logs are locally readable (the dev's machine), or remove this source from config." Never substitute session-listing tools to avoid reporting unavailability.

## 3. Availability Probe

`logs_path` exists and contains at least one `.jsonl` modified in the last 30 days. Otherwise: source unavailable (note: logs are per-machine; a dev working across machines has gaps).

## 4. Fetch Procedure

Find session files with entries inside the date range (file mtime prefilter, then entry timestamps). Per session extract: ordered entry timestamps (user and assistant events), cwd/repo, git branch when recorded, and `work_item_pattern` matches from user-message text via regex — pattern matching is not content reading; discard everything but the matched key.

## 5. Event Extraction (Template E — session-log source)

No baselines. The span IS the evidence:

1. Within each transcript, cluster entry timestamps with a **30 min idle gap** — a terminal left open overnight splits into its real working blocks.
2. Each cluster = one session: span = first entry → last entry, + **10 min wrap-up** (small, because spans are already real time).
3. Sessions under 2 minutes with a single exchange: discard as noise.

**workKey ladder:** most frequent `work_item_pattern` key in the cluster's user messages → key in git branch name → repo/cwd via the mapping file's repo table → flag (session id + repo + window only).

## 8. Confidence

| Condition | Confidence |
|-----------|-----------|
| Key in prompts | 0.9 |
| Key in branch name | 0.85 |
| Repo-default attribution | 0.6 |
| Unattributed | flag, Needs Mapping |

## Cross-Source Notes

Tier 2. Commits pushed during a session (github adapter) merge under Rule A — the span wins, checkpoints corroborate. Calendar wins its window (Rule C): a meeting during a background agent run discounts the session 50% for that stretch.

## 11. Known Quirks

- Assistant-event timestamps count as activity, so long agent runs bill as supervised time even if the dev stepped away — disclosed bias, conservative gap (30 min) is the guard. If a team finds this over-counts, tighten via plugin release, not private config.
- Logs are per-machine and may be pruned; generate timesheets weekly, not retroactively months later.
- Cowork sessions live elsewhere and are deliberately out of scope — for those, tag a session billable at start rather than inferring after the fact.
- Directory-encoded project paths in `logs_path` differ across OSes; match on the decoded cwd.
