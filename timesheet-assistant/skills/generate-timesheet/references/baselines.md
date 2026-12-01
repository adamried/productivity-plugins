# Baseline Principles and Dedup Tiers

Per-event baseline tables live in each adapter file. This file defines the shared concepts adapters plug into, plus templates for writing baselines in new custom adapters.

---

## What a Baseline Is

A baseline is the estimated minutes of real work represented by a single observed event (a field change, a page edit, a sent message), assigned **before** clustering and multipliers. Baselines are floors for evidence, not guesses: an event only earns a baseline because it is direct evidence the user acted at that timestamp.

Rules that apply to every adapter:

- Simultaneous events saved in one action share one moment: sum their baselines but respect the adapter's per-action cap.
- Every adapter must define a **per-event (or per-action) cap** so no single event inflates a session.
- Events by identities other than the configured user earn nothing.

---

## Dedup Tiers (Source Priority)

Every adapter declares a tier. When sources overlap in time, higher tiers (lower numbers) win their window; lower-tier concurrent sessions are reduced 50% rather than eliminated (the user may have been multitasking). Sources in the **same tier** merge overlapping same-project windows (methodology §3), never sum.

| Tier | Category | Rationale | Shipped adapters |
|------|----------|-----------|------------------|
| 1 | Declared time (calendar) | Ground truth — actual scheduled duration | m365 (calendar) |
| 2 | Work records & work spans | Explicit, timestamped activity records or real wall-clock spans | jira, github, claude-code |
| 3 | Docs / wiki | Explicit but coarser version records | confluence |
| 4 | Email | Inferred from message metadata | m365 (email) |
| 5 | Chat (all chat platforms tied) | Loosest time signal | m365 (teams), slack |

A new adapter picks the tier matching its evidence quality. Two chat platforms are always the same tier: a conversation that spills across both must merge, not double-count.

---

## Baseline Templates for Custom Adapters

Use these when scaffolding a new adapter. Tune numbers to the source; keep the structure.

### Template A — Declared-time source (tier 1)

Use actual durations, not baselines. Accepted item → full duration; tentative → 50%; declined → 0; all-day items → flag for review, never auto-include. Optionally define prep/follow-up detection (adjacent tracked activity within a small window adds a fixed bonus once per item).

### Template B — Explicit-record source (tier 2–3)

Table of event types → minutes, e.g. major state change 8, content edit 4–6, metadata change 2–3, creation 10, default 5. Cap per action (e.g., 20 min). Optionally classify major/minor with keyword lists.

### Template C — Message-based source (tier 4–5)

- **Micro-message guard:** messages ≤ 10 chars or acknowledgment-only ("ok", "yes", "thanks", bare emoji/link) → 0.5 min. This is the key guard against rapid-fire bursts inflating hours.
- Short post 2 min; threaded reply 3 + 1 per 150 chars; long message (> 500 chars) 5 + 1 per 200 chars beyond 500.
- +2 for a code block; +3 per shared file.
- Cap per message (e.g., 10 min; email-like sources up to 25 with attachment bonuses).
- **Session duration for bursty chat is NOT the sum of baselines.** Use: `max(wallClockSpan + 5 min, longestSingleMessageBaseline)`, with a per-session cap (e.g., 45 min). Email-like threaded sources may instead sum per-message durations within a thread.

### Template D — Checkpoint source (tier 2–3)

For sources whose artifacts mark *completion*, not spans (commits, deploys, published documents). Size-scale the baselines (small change ~10 min, large ~35, with a per-event cap), cluster with a **generous gap** (45–90 min — deep work breathes slower than chat), and rely on billed = max(duration, finalMinutes) so sparse-but-long sessions and dense-but-short bursts both land fairly. Azure DevOps, GitLab, and similar systems follow this template.

### Template E — Session-log source (tier 2)

For sources that record real wall-clock activity (local agent/session logs). No baselines: the span is the evidence. Split on idle gaps (default 30 min), add a small wrap-up (10 min), discard sub-2-minute single exchanges. **Privacy rule:** extract timestamps, location/repo, and work-key pattern matches only — never content.

### Unmeasurable events (calls, huddles, ad-hoc meetings without records)

No baseline, ever. Detect intent signals, record a **candidate**, flag for user confirmation with a suggested default. Only bill confirmed candidates with a user-supplied or configured duration. Inventing time is forbidden.
