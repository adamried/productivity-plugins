# Golden Fixture — One Day, Three Sources

Regression fixture for methodology changes. Run this before every release: compute the timesheet for the events below strictly per the current methodology and adapters, then compare against the expected outputs. Any deviation must be either a bug in the run or an intentional, changelogged methodology change. This file is excluded from the packaged `.plugin`.

## Config (fixture)

```yaml
config_version: 1
user: { timezone: America/Los_Angeles, work_week: [mon, tue, wed, thu, fri] }
options:
  rounding: { increment_hours: 0.25, mode: up, minimum_hours: 0.25 }
```

Mapping: epic `EX-100` → billing project `Example Co - EX-100 - Cap - Widget Revamp`.

## Input events — Wednesday, all same day, all epic EX-100

**Jira** (tier 2): 09:00 status change (8 min) · 09:12 comment (6 min) · 09:20 description edit (6 min). All separate history entries, single user.

**Slack** (tier 5), channel `#ex-feature`, EX-100 key present in thread: 10:05 top-level post, 40 chars (2 min) · 10:07 "ok" (micro, 0.5 min) · 10:12 threaded reply, 200 chars (3 + 1 = 4 min).

**Calendar** (tier 1): "EX-100 sprint check", 13:00–13:30, accepted, no adjacent prep/follow-up activity.

## Expected math

**Jira session:** events 09:00–09:20 within 30-min gaps → one session. Duration = 20 + 30 wrap-up = 50 min. rawMinutes = 20; no multipliers apply (1 comment ≠ burst; ≤3 fields per entry; single user) → finalMinutes = 20. **Billed = max(50, 20) = 50.** Confidence 0.9 (status + description edit).

**Slack session:** one channel session (gaps < 10 min). Adapter formula: max(wallClock 7 + 5, longest baseline 4) = **12 min billed**. Confidence 0.8 (key in-thread). Note the per-message baselines (6.5 summed) are NOT the duration.

**Calendar:** declared **30 min**. Confidence 1.0 (same-project tracked work that day).

**Merging:** no time windows overlap → no merges, no cross-platform multipliers.

**Daily total, EX-100:** 50 + 12 + 30 = 92 min = **1.5333 hrs**.

## Expected output

| Rounding mode | Wed | Total |
|---------------|-----|-------|
| `up` (fixture config) | **1.75** | 1.75 |
| `nearest` (sensitivity check) | **1.50** | 1.50 |

Both modes must produce exactly these values. The two modes diverging on this fixture is intentional — it verifies the rounding config is actually honored.

## Also verify on every release

- Source breakdown reports Jira 50 / Slack 12 / Calendar 30 (pre-rounding minutes).
- No "Flagged for Review" entries (all confidence ≥ 0.8).
- Zero-fill: Mon/Tue/Thu/Fri show 0.00.
- A hypothetical huddle-intent message ("can we huddle?") added to the Slack session must produce a flagged zero-billed candidate, never minutes.
