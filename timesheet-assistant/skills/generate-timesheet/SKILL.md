---
name: generate-timesheet
description: Generate a billing-ready timesheet by inferring time from activity evidence across the user's explicitly configured sources. Use when the user says "generate timesheet", "generate my timesheet for [range]", "what did I work on [day/week]?", "time report", "how much time on [project/epic]?", "show breakdown", "add X hours to [project] on [day]", or asks to push/save the timesheet to their billing system (Salesforce, Certinia, etc.).
---

# Generate Timesheet

Infer billable time from activity evidence in the user's configured sources and render a billing-ready table. Four principles override everything else:

1. **Never invent time.** If data is ambiguous or missing, flag it rather than guessing. Any day+project with real activity shows at least 0.25 hr; genuinely empty days show 0.00.
2. **The config allowlist is absolute.** Query ONLY sources listed in the user's config with role `activity`. Never enumerate available connectors at generation time. A connector that is connected but not listed does not exist for this workflow.
3. **Declared time beats inferred time.** Higher dedup tiers win their time windows (see `references/baselines.md`).
4. **Disclosure before write-back.** Hours not backed by source evidence (manual overrides, padding, leveling) must be itemized to the user, evidence-backed vs. added, before anything is written to the billing target.

Narrate progress at each phase boundary so the user can follow along. Be concise. If a tool call fails or returns unexpected data, describe the issue and ask the user how to proceed — do not silently skip a source.

## Phase 0 — Load Configuration


**Config Resolution Order.** The config home is wherever the user keeps their
`timesheet-config/` folder. Resolve it with the first of these that succeeds, and say
which one you used:

1. An explicit path the user gave in this conversation, or the path in the
   `TIMESHEET_CONFIG_HOME` environment variable if the host exposes environment variables.
2. The conventional user config location for this host: a `timesheet-config` folder under
   the user's config directory, or failing that directly under the user's home directory.
   Build paths by joining segments with the host's own separator — do not assume a
   particular platform's path literals.
3. `timesheet-config/config.yaml` relative to the root of the current repository or workspace,
   when the host has one. A file-search capability may be used to find it
   below the root; that is an optional optimisation (for example Claude Code's Glob
   tool), never a requirement — checking the expected path directly is enough.
4. Ask once for an explicit path to an existing `timesheet-config` folder, or offer to run
   **timesheet-setup**. Then stop: do not keep searching, and do not improvise a config.
1. Locate `timesheet-config/config.yaml` through the **Config Resolution Order** above.
2. If no config exists, stop and tell the user to run the **timesheet-setup** skill first. Do not improvise a source list.
3. Parse the config: user identities, timezone, `sources` allowlist (each entry: adapter name, roles, settings), `billing_target`, `options`. Check `config_version` (this plugin expects **1**): if missing or older, show the user what needs to change to reach the current shape and offer to migrate the file — ask before rewriting, never migrate silently.
4. Load the billing mapping file (default `timesheet-config/project-mapping.md`, in the same folder as the config). If `billing_target` is null or its adapter cannot be bound, skip the seed and use the local `project-mapping.md` exactly as it stands. Otherwise, if the file is missing or effectively empty and the billing target adapter defines a mapping seed procedure, **run it now** (one-line confirmation, framed as the default path — "Your mapping is empty; I'll pull your recent billing projects from [target] first so this run can actually categorize things. OK?"). Proceeding with an empty mapping requires the user to explicitly accept that nearly everything will land in "Needs Mapping".
5. Resolve each enabled adapter to its file: check `timesheet-config/adapters/<adapter>.md` first (user adapters override shipped ones of the same name), then `references/adapters/<adapter>.md` inside this skill. If an enabled adapter's file is missing from both, tell the user and ask how to proceed.
6. Read `references/adapter-spec.md` once so adapter files are interpreted consistently.

## Phase 1 — Parse Request & Confirm Date Range

1. Extract the date range from the user's request. Resolve relative terms ("last week", "yesterday", "this week") against today's date in the user's configured timezone. "Week" means the days in config `user.work_week` (default mon–fri) within the prior/current ISO week; those same days define the output columns and zero-fill. Interpret bare dates ("March 10-14") in the current year unless context says otherwise.
2. Display the resolved range for confirmation: "I'll generate your timesheet for **Mon Mar 10 – Fri Mar 14, 2026** (America/Los_Angeles). Does that look right?" Wait for confirmation, or proceed if the user already said yes / go ahead.
3. If `billing_target` is null, or its adapter could not be bound, skip the live billing-mapping lookup and use the local `project-mapping.md` alone. Otherwise, if any enabled source has role `reference` and its adapter defines a live billing-mapping fetch, fetch it now and merge with the local mapping file. Live data wins over local rows except rows the local file marks as manual overrides. An unavailable target degrades write-back only — it is never a failure of timesheet generation, which finishes at the Phase 4 table.

## Phase 2 — Per-Source Collection

**Inline (the portable default).** Iterate the enabled activity sources yourself, in config order, running each adapter's steps below in the main conversation. Collect sources concurrently only if the host supports concurrent tool calls. Sequential execution is correct and complete — slower, not degraded. Record one status per source as you go: `available` (capabilities bound, range fetched), `partial` (bound, but a capability or a page of data was missing), `unavailable` (a required capability could not be bound, or every fetch failed). Carry those statuses into the Phase 4 note about unavailable sources. An `unavailable` source contributes zero sessions; a `partial` source contributes exactly what it returned and nothing more. Never invent sessions, events or minutes to stand in for data a source did not return — Evidence conservation in Phase 3 is checked against what was actually collected.

**Delegation (optional Claude-host optimisation).** On a Claude host where the Agent tool is available, launch one `source-collector` agent per enabled activity source, in parallel, passing each: the resolved adapter file path, that source's config entry and relevant identities, the date range, and the paths to `references/methodology.md` and `references/baselines.md`. Collectors are pinned to a cost-efficient model so per-source fetch/extract/cluster work does not consume the main session's model budget. Each collector returns its session list plus notes (unavailable capabilities, flags, candidate huddles) and its own `available` / `partial` / `unavailable` status. This is a cost and latency optimisation, not required runtime behaviour: `agents/source-collector.md` is kept for Claude-host compatibility, and a host without subagents runs the inline path above to the same result. If a collector fails, fall back to the inline path for that source.

For each config `sources` entry with role `activity`, in config order, execute its adapter file (directly or via collector):

1. **Bind tools.** Match the adapter's required capabilities against currently available tools using the adapter's known tool-name variants. If no variant of a required capability is available, mark the source unavailable, note it in the output ("[Source] data not available — excluded"), and continue with the other sources. Never substitute a different connector.
2. **Probe availability** per the adapter's lightweight check.
3. **Fetch** activity in the date range, filtered to the user's identity for that source (from config `identities`).
4. **Extract events** per the adapter's rules. Every event gets: `{timestamp, workKey, baselineMinutes, source, detail}`. `workKey` is the source-native grouping the adapter resolves (epic, space, channel, meeting subject).
5. **Cluster into sessions** using the adapter's clustering parameters and the algorithm in `references/methodology.md` §1. Apply the adapter's session-duration formula and caps. Do not cluster separately per work key: build each source session first, then apportion a mixed-key session with methodology §1 "Mixed-Key Sessions" (group events by workKey, prorate duration by event count, round each sub-session independently at final aggregation).

Store all sessions in one flat list across sources.

## Phase 3 — Assembly

Apply `references/methodology.md` in this order:

1. **Cross-source merge** (§3, Rules A–D) using the dedup tiers defined in `references/baselines.md`. Same-tier chat sources with overlapping windows on the same project merge into one window — never summed.
2. **Cross-platform multipliers** (§2) applied before rounding; combined multiplier capped at ×2.0.
3. **Confidence scoring** (§4) using the adapter confidence tables plus the generic bands. Low-confidence sessions are retained, discounted per the bands, and flagged.
4. **Map work keys → billing projects** using the merged mapping. For unmapped keys, if the billing target adapter defines a live lookup, run it (cache results for the session).
   **Suggestion pass for unkeyed sessions:** sessions with no work-item key (meetings, email threads, chats) that the mapping's keyword tables did not resolve are NOT sent straight to "Needs Mapping". First token-overlap their labels — meeting title, email subject, channel name, DM counterpart — against the billing project and milestone names from the mapping file plus the target's seeded/active project list (fetch via the target's seed queries if not already cached this session). A clear best match (same Jaccard logic and >0.10 lead as the live-lookup tiebreaker) becomes a **suggestion**: attribute the session to it at confidence 0.55 (flag band — included, flagged as "suggested: [project], confirm"), so one user confirmation resolves it and the learning loop persists it. No clear match → "Needs Mapping" as before. Suggestions are never silently promoted: they always appear in Flagged for Review until confirmed once.
5. **Round and aggregate** (§5): sum per billing project per calendar day, round per the configured rounding policy (`options.rounding`; default mode rounds up), zero-fill empty days in the range.
6. **Run pre-render invariants.** Fix any violation before showing or writing the report:
   - **Billing-project allowlist:** every nonzero billable row must exactly match a project from the merged mapping or live billing-target lookup. A raw work key is not a billing project.
   - **Needs Mapping separation:** unmapped work appears only under `Needs Mapping`; never create a billable project literally named `Needs Mapping` or `needs_mapping`.
   - **Evidence conservation:** after deduplication, every retained evidence event/session contributes to exactly one mapped row or one `Needs Mapping` item. No evidence may be counted twice or silently dropped.
   - **Local-date bounds:** convert timestamps to the configured timezone before assigning dates. Every output date must be inside the confirmed range; split boundary-spanning sessions per methodology §6 and exclude the out-of-range portion.

## Phase 4 — Render Output

```markdown
## Time Report: [Date Range]

| Billing Project | [Mon Mar 10] | ... | Total |
|-----------------|--------------|-----|-------|
| [project string] | 0.00 | 2.50 | X.XX |
| **TOTAL** | **X.XX** | ... | **XX.XX** |

### Source Breakdown (say "show breakdown" to see)
- [Source A]: X.XX hrs | [Source B]: X.XX hrs | ...

### Needs Mapping
- [workKey] - [name] (X.XX hours) — suggested: [closest match if identifiable]

### Flagged for Review
- [Date] [Time]: [conflict, low-confidence item, suggestion awaiting confirmation, or unconfirmed candidate such as a huddle]
```

Column headers use `Mon Mar 10` format. Include only days inside the requested range. Note any sources that were unavailable or excluded.

## Phase 5 — Optional Billing Write-Back

Only if config defines a `billing_target`. After presenting the table, ask: "Would you like me to add or update these entries in your [billing system] timesheet?"

If the user confirms, follow the target adapter's write procedure exactly. Hard requirements, regardless of adapter:

- Show a summary of what will be created/updated (project, day, hours) and get explicit confirmation before writing.
- If any hours were manually overridden, padded, or leveled, itemize evidence-backed vs. added hours in that summary. Once the user has seen the split and confirmed scope, proceed without re-asking.
- Padding/leveling, when the user requests it and `options.padding.policy` allows: level low days toward `options.padding.daily_target_hours`. Added hours go to `options.padding.fill` (a billing project/category from the mapping file) when set; when null, ask where the fill belongs. Padding never happens unrequested.
- Save only. Never submit/approve through the API — the user submits through the billing UI.
- Report what was written and flag any errors.
- **Never delegate billing writes to subagents.** Writes run in the main conversation, where the user's confirmations were given.
- Unconfirmed suggestions do not get pushed silently: at push time, list them for confirm/reassign/drop before the write summary.

**Non-interactive / scheduled runs:** the confirmation gates in Phases 1 and 5 (and huddle confirmation) require a live user. When running from a scheduled task, skip the range-confirmation wait, generate through Phase 4, and stop — leave the table for the user to review and push in a live session. Never write to the billing target non-interactively.

## Learning Loop — Persisting the User's Answers

The assistant gets quieter over time only if resolved ambiguity is saved. When the user resolves a "Needs Mapping" item, confirms a suggestion, corrects an attribution, or confirms the same recurring signal twice (a DM counterpart's project, a channel's project, a meeting series), offer to persist the answer to the matching section of `project-mapping.md` (epic cache, keyword table, chat attribution data, or space defaults). Ask before writing; note what was saved. Never persist one-off overrides ("add 30 min to X on Tuesday") — only reusable mappings.

## Push History (audit trail)

After every successful billing write, save a record to `timesheet-config/history/<start>-to-<end>-pushed-<date>.md` containing: the final table as pushed, the evidence-backed vs. added-hours split if any overrides existed, what was created vs. updated, and any flags the user overrode. Create the folder if needed. On "save this report" (no push), save the same format minus the write log.

## Adjustments and Quick Commands

| User says | Action |
|-----------|--------|
| "Generate timesheet for [range]" / "What did I work on [day/week]?" | Full workflow |
| "Show breakdown" | Per-source hours for the last generated table |
| "Add X hours to [project] on [day]" | Apply manual override, regenerate table, note the override |
| "Refresh mapping" | Re-fetch live billing mapping and/or re-run the billing target's mapping seed |
| "How much time on [workKey] this week?" | Single-key summary |
| "Push to [billing system]" / "Save to [billing system]" | Phase 5 + history record |
| "Save this report" | Write the current table to `timesheet-config/history/` without pushing |
| "Add a X min huddle/call with [person] on [day]" | Confirm a flagged candidate and allocate time |

## Edge Cases

- **No activity found:** state clearly which sources returned nothing. Do not fabricate events.
- **Overlapping meetings:** list both; allocate to the one with more corroborating activity context.
- **Sessions spanning midnight:** split at the boundary per `references/methodology.md` §6.
- **User not the author:** if a source shows another user as the actor, exclude that event.
- **Unconfirmed candidates** (e.g., chat huddles/calls with no duration signal): always flag, never auto-bill.
