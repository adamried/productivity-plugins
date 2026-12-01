# Adapter: Slack

## 1. Metadata

```yaml
adapter: slack
roles: [activity]
tier: 5
identity_keys: [slack_user_id]
settings_keys: [huddle_default_minutes]
```

## 2. Tool Binding

| Capability | Known tool-name variants | Required? |
|------------|--------------------------|-----------|
| search messages (public + private + DM) | `slack_search_public_and_private` | yes |
| search public only | `slack_search_public` | fallback if the above is unavailable (note reduced coverage) |
| resolve user by email | `slack_search_users` | no (setup/probe only) |
| read thread context | `slack_read_thread` | no (attribution aid) |

## 3. Availability Probe

Self-search `from:<@slack_user_id>` over the last day, limit 1. The Slack user ID is distinct from other identities; resolve once via email lookup during setup and store in config.

## 4. Fetch Procedure

```
query: from:<@slack_user_id> after:<YYYY-MM-DD> before:<YYYY-MM-DD>
sort: timestamp, sort_dir: asc
channel_types: public_channel,private_channel,mpim,im
```

Paginate via cursor until the window is exhausted. Only the user's own messages are billable events; surrounding context from others may inform attribution only.

**Exclude:** bot/app messages (ignore `USLACKBOT`); system markers (joins, huddle start/end stubs — empty-text entries); reaction-only interactions. Acknowledgment messages are kept but micro-discounted.

## 5. Event Extraction

Baselines (Template C): count chars stripped of @mentions, URLs, markdown.

| Condition | Base minutes |
|-----------|-------------|
| Micro-message (≤ 10 chars or ack-only: "ok", "yes", "thanks", bare emoji/link) | 0.5 |
| Top-level post | 2 |
| Threaded reply | 3 + 1 per 150 chars |
| Long message > 500 chars | 5 + 1 per 200 chars beyond 500 |
| Code block | +2 |
| File/snippet share | +3 per file |

Cap 10 min per message. The micro-message rule is the key guard against rapid-fire DM bursts inflating hours.

## 6. Clustering Parameters

- Thread (`thread_ts`) is the finest unit within a channel.
- Channel sessions: consecutive messages < 10 min apart. DM/group-DM sessions: < 15 min apart.
- **Session duration formula (do NOT sum baselines across a burst):**

```
sessionDuration = max(wallClockSpan + 5 min, longestSingleMessageBaseline)
```

- Cap 45 min per session before multipliers; anything longer needs corroboration from another source or a flag.

## 7. Attribution Rules

Resolve each session in order:

1. **Work-item key in any message** (config `work_item_pattern` from any tracker source) → that epic via the tracker adapter's hierarchy procedure.
2. **Channel name** contains a key or a mapping-file keyword → matched project.
3. **Message content keywords** matching the mapping file.
4. **DM counterpart association:** the mapping file may define known counterpart → default project associations (confidence 0.6). Do NOT blanket-flag DMs — substantive DM work is normal; flag only when nothing resolves, with a one-line snippet.
5. **Known team-wide/social channels** (per mapping file) → the mapping file's chat default project.
6. **External/vendor shared channels** (per mapping file) → attribute only on a keyword/epic signal, else flag. Never assume vendor-channel chatter is billable delivery work.
7. Unresolved → "Needs Mapping" with channel/DM name and snippet.

## Huddles and Calls (inference only — never silently billed)

The Slack API exposes no huddle object, duration, or participants. Signals: intent phrases (`huddle`, `huddle?`, `can we huddle`, `hop on`, `jump on a call`, `quick call`) and adjacent empty-text system stubs.

- On detection, record a **candidate huddle** at that timestamp. Do NOT allocate time.
- Flag: `[Date] [Time]: Possible huddle in [channel/DM with X] — confirm and add duration. Suggested default 15 min.`
- Bill only on user confirmation, using their supplied duration or `huddle_default_minutes` (if > 0) for confirmed candidates.

## 8. Confidence

| Condition | Confidence |
|-----------|-----------|
| Session with work-item key in-thread | 0.8 |
| Identifiable project keyword | 0.65 |
| DM attributed via known-counterpart association | 0.6 |
| No clear project signal | 0.4 |
| Candidate huddle (unconfirmed) | not scored — excluded until confirmed |

## Chat-Tier Dedup

Slack shares tier 5 with all other chat adapters (e.g., Teams). Overlapping windows on the same project → merge (Rule A), never sum. Different projects → Rule B. A calendar meeting still wins its window (Rule C) — chat during meetings is already counted in the meeting.

## 11. Known Quirks

- Huddle start/end markers arrive as empty-text Slackbot entries — they carry no duration and must not become events.
- Search timestamps are Unix epoch (`Message_ts`); use them, not the local-time display string.
