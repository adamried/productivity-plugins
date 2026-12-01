# Adapter: GitHub

Developer activity: commits, pull requests, reviews. **Calibration pending** — baselines below are estimates until validated against a pilot dev's real week; treat outputs as conservative.

## 1. Metadata

```yaml
adapter: github
roles: [activity]
tier: 2
identity_keys: [github_login]
settings_keys: [orgs, repos, work_item_pattern, include_reviews]
```

## 2. Tool Binding

MCP and gh CLI are two bindings of the same capabilities — never two adapters.

| Capability | MCP variants | CLI binding (via Bash; requires `gh auth status` success) | Required? |
|------------|--------------|-------------------------------------------------------------|-----------|
| resolve current user | `get_me` | `gh api user` | yes |
| commits by author in range | `search_commits`, `list_commits` | `gh search commits --author=<login> --author-date=<start>..<end>` or `gh api repos/{o}/{r}/commits?author=&since=&until=` | yes |
| PRs authored/updated in range | `search_pull_requests`, `list_pull_requests` | `gh search prs --author=<login> --updated=<start>..<end>` | yes |
| PR details, reviews, comments | `pull_request_read` | `gh pr view <n> --json reviews,comments,files,additions,deletions` | for reviews |

Bind MCP first if present; fall back to CLI. Same extraction rules either way.

## 3. Availability Probe

Resolve current user + one cheap search over the last day. If neither binding works, source unavailable.

## 4. Fetch Procedure

Scope to `settings.orgs`/`settings.repos`. Use **author-date** consistently (commit-date is rewritten by rebases). Fetch: commits authored by the user in range; PRs authored or updated by the user; reviews submitted; PR/issue comments (if `include_reviews`). Paginate fully. Dedup commits by SHA (force-pushes resurface them).

**Exclude:** bot/automation commits; empty merge commits (2 min flat if kept by settings); commits authored outside the range even if pushed inside it.

## 5. Event Extraction

Baselines (Template D — checkpoint source; artifacts mark completion, not spans):

| Event | Base minutes |
|-------|-------------|
| Commit, ≤10 changed lines | 10 |
| Commit, 11–100 lines | 15 |
| Commit, 101–400 lines | 25 |
| Commit, >400 lines | 35 |
| +>10 files touched | +5 |
| Merge commit (no real diff) | 2 |
| PR opened | 10 (+5 if description > 500 chars) |
| Review: approve-only | 5 |
| Review with comments | 10 (cap 30) |
| PR/issue comment | 3 + 1 per 150 chars |

Cap 45 min per commit event.

**workKey ladder:** `work_item_pattern` match in branch name → commit message → PR title/body → repo default from the mapping file's repo table → flag. Keys are near-universal in orgs that enforce a keyed branch convention; the repo table is the real fallback elsewhere.

## 6. Clustering Parameters

Cluster gap **60 min** (coding rhythm is slower than chat), wrap-up buffer 30 min. Billed = max(duration, finalMinutes) per methodology — this is what keeps a 3-hour session with one big commit from billing like a typo fix, and a burst of tiny commits from over-billing.

## 8. Multipliers and Confidence

| Condition | Multiplier |
|-----------|-----------|
| Session cumulative diff > 1000 lines | ×1.3 |
| Review ping-pong ≥ 3 exchanges on one PR in session | ×1.15 |

| Condition | Confidence |
|-----------|-----------|
| Key in branch/commit/PR | 0.9 |
| Repo-default attribution | 0.6 |
| Neither | flag, Needs Mapping |

## Cross-Source Notes

Tier 2 with jira and claude-code: a dev updating the ticket while pushing commits, or committing during a Claude Code session, merges (Rule A) — never sums. Calendar still wins its windows.

## 11. Known Quirks

- Squash merges collapse commit history — PR-level events compensate; don't double-count squashed commits plus the squash commit.
- Author-date comes from the dev's machine clock; a timestamp wildly outside the push window → flag rather than trust.
- `gh search commits` needs recent gh versions; fall back to per-repo `gh api` listing.
- Commit counts understate investigation time by design. The claude-code adapter exists to cover that gap; enable both for devs.
