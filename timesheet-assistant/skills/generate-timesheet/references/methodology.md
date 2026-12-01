# Methodology — Clustering, Multipliers, Merging, Confidence, Rounding

Source-agnostic math shared by all adapters. Per-source baselines, multipliers, confidence rows, and clustering parameters live in each adapter file; this file defines the algorithms they plug into.

---

## 1. Session Clustering

A **session** is a group of events treated as a single block of focused work.

### Algorithm

1. Sort all events from one source by timestamp (ascending).
2. Start a new session with the first event.
3. For each subsequent event: if it is within the **cluster gap** of the last event in the current session → extend the session. Otherwise close the session and start a new one.
4. After all events are processed, add the **wrap-up buffer** to the end of each session, unless the adapter defines its own session-duration formula (chat-type adapters usually do).

Parameter precedence: adapter-specific value > config `options.cluster_gap_minutes` / `options.wrapup_buffer_minutes` > default (30 minutes each).

### Session Properties

- `startTime` — timestamp of the first event
- `endTime` — timestamp of the last event + wrap-up buffer
- `duration` — endTime − startTime (minutes), unless the adapter's duration formula overrides
- `workKey` — the resolved work grouping for all events in the session (if mixed, split into sub-sessions below)
- `source` — the adapter name
- `events`, `rawMinutes` (sum of event baselines), `multiplier`, `finalMinutes` (rawMinutes × multiplier), `confidence`

### Billed Minutes (the quantity that aggregates)

A session's billed time is **`max(duration, finalMinutes)`**, unless the adapter defines its own session-duration formula — in that case the adapter's formula IS the billed time (chat-tier adapters do this). Rationale: wall-clock span plus wrap-up buffer is evidenced presence and sets the floor; multiplied raw minutes exceed it only when content volume justifies more time than the span implies. Daily aggregation (§5) sums billed minutes per billing project.

### Mixed-Key Sessions

If a session contains events from more than one workKey:
- Group events by workKey; each group becomes a sub-session.
- Prorate duration by event count: `keyDuration = sessionDuration × (keyEventCount / totalEventCount)`.
- Round independently per sub-session at final aggregation.

---

## 2. Multipliers

Multipliers convert `rawMinutes` to `finalMinutes`. They stack multiplicatively. Source-specific multipliers are defined in each adapter. Cross-platform multipliers below apply to merged sessions:

| Condition | Multiplier |
|-----------|-----------|
| 2 sources active simultaneously (overlapping windows, same project) | ×1.1 |
| 3+ sources active simultaneously | ×1.15 |
| Communication burst — ≥ 5 chat/email messages within 15 minutes | ×1.2 |

**Cap:** the combined multiplier for any single session must not exceed **×2.0**.

---

## 3. Cross-Source Session Merging

After per-source clustering, merge sessions across sources with overlapping time windows. "Same project" means same billing project after mapping.

**Rule A — Same project, overlapping time:**
- Combine into one merged session. Duration = max(endTimes) − min(startTimes). Do NOT sum durations.
- Apply the cross-platform multiplier. Use the higher confidence of the constituents.

**Rule B — Different projects, overlapping time:**
- Keep both sessions. Flag: `[Date] [Time]: Sessions on [A] and [B] overlapped — allocated separately, verify split.`

**Rule C — Declared-time source (tier 1) + concurrent inferred work:**
- The declared-time session (e.g., a calendar meeting) wins its window.
- Inferred sessions fully inside the window: reduce by 50%.
- Partially overlapping: reduce the overlapping portion by 50%, keep the rest at 100%.
- Apply any prep/follow-up additions the declared-time adapter defines.

**Rule D — Wholly contained session:**
- Same project → merge (Rule A). Different projects → Rule B.

**Same-tier dedup:** sources sharing a dedup tier (see `baselines.md`) that overlap on the same project always merge (Rule A), never sum. This is how multiple chat platforms covering one conversation stay single-counted.

---

## 4. Confidence Scoring

Each session gets a score 0.0–1.0 for attribution and time accuracy. Adapter files define source-specific rows. Generic anchors:

| Condition | Score |
|-----------|-------|
| Declared-time event corroborated by tracked work on the same project | 1.0 |
| Multi-source same project | 1.0 |
| Single-source explicit activity record (tracked field change, versioned edit) | 0.9 |
| Single-source explicit record, minor/metadata-only changes | 0.7 |
| Inferred from message metadata with identifiable project keyword | 0.65–0.7 |
| Inferred without a clear project signal | 0.4–0.5 |
| Sporadic single message (no cluster) | 0.3 |

### Applying Confidence

- ≥ 0.8 → include normally.
- 0.5–0.79 → include, add to "Flagged for Review" with the level noted.
- < 0.5 → **reduce duration 20%**, include, and flag as low-confidence.

---

## 5. Rounding Policy

Rounding is configurable via config `options.rounding`. Defaults (used when the config omits the block):

```yaml
options:
  rounding:
    increment_hours: 0.25   # rounding grain
    mode: up                # up = always round up | nearest = round to nearest increment, ties round up
    minimum_hours: 0.25     # floor for any day+project with real activity
```

- Apply at final aggregation only: per billing project, per calendar day. Never round individual sessions.
- **Minimum:** any day+project with real activity shows at least `minimum_hours`, in either mode. Never 0.00 for real activity.
- **Zero days:** genuinely no activity → `0.00`.

| Raw | mode: up | mode: nearest |
|-----|----------|---------------|
| 0.10 | 0.25 | 0.25 *(minimum floor)* |
| 0.26 | 0.50 | 0.25 |
| 0.375 | 0.50 | 0.50 *(tie rounds up)* |
| 1.30 | 1.50 | 1.25 |
| 2.01 | 2.25 | 2.00 |
| 3.50 | 3.50 | 3.50 |

---

## 6. Day Boundary Handling

Sessions spanning midnight split at the boundary:
- Allocate proportionally: `day1 = total × (minutesBeforeMidnight / totalMinutes)`.
- Round each day independently (up to 0.25). The rounded per-day total may slightly exceed the raw total; this is expected.
