# Changelog

Methodology numbers define what an hour means. When they change here, everyone's timesheets change meaning together — that is the point of versioning them.

## 0.9.5 — 2026-11-30

- **Publication cleanup.** The Certinia adapter no longer names an organisation: its org-specific tool-name variants are now `Salesforce:<capability>` and a generic `<Org> Salesforce:<capability>` row (section 2), and the quirks note says the field names were verified in one production org. Binding still falls back to the generic variants and to a user adapter in `timesheet-config/adapters/`. The evaluation runner `run_model_direct.py` reads its endpoint and key-variable names from the environment (`TIMESHEET_EVAL_*`) and defaults to the public vendor endpoints; its providers are `anthropic-api` and `openai-api`. Two internal review notes are removed, and README examples use generic names. No clustering, duration, cap, merge or rounding text changed.
- **MIT license and public addresses.** A `LICENSE` file is added and both manifests declare `"license": "MIT"`. `homepage`, `repository` and the README install lines point at the public repository, and the README gains the ChatGPT install commands.

## 0.9.4 — 2026-11-30

- **Plugin icon** (`assets/logo.png` 512 px, `assets/icon.png` 256 px; `logo` and `composerIcon` in `extensions.com.openai.interface`). ChatGPT showed a grey placeholder because the package shipped no image. The supplied artwork had opaque black corners, so they were made transparent and the image was cropped to the rounded square; it was checked on a white and a dark background. No skill, adapter or methodology text changed.

## 0.9.3 — 2026-11-30

- **OpenAI listing and setup metadata** (`plugin.json`, new `extensions.com.openai` block). `onboardingSkill` points ChatGPT and Codex at `timesheet-setup`, so a user can start setup from the plugin after installing it instead of having to know the phrase. `interface` gives the plugin a display name, descriptions, a category, capability labels and three starter prompts. No icon or colour is set. The block sits in the portable manifest, so the Claude copy carries it too: the two manifests stay byte-identical. `claude plugin validate` passes with one warning, "Unknown field 'extensions'. Claude Code ignores it at load time." New conformance tests check that the setup skill path exists and that the listing text fits OpenAI's published limits. No skill, adapter or methodology text changed.

## 0.9.2 — 2026-11-30

- **Setup stops early in a chat that cannot keep settings** (timesheet-setup, new Step 0). Before asking anything, setup checks that the conversation can read and write a folder that will still exist in a later conversation. A temporary sandbox, a download, or an outputs area that belongs to one conversation does not count. When there is no such folder, setup does not run the interview and never reports settings as saved: it tells the user to open Cowork (Claude) or switch to Work (ChatGPT) and start setup there. Where the host can hand the conversation over, setup continues after the handover; where it cannot, it tells the user to start a new session. Step 1 no longer creates the config home in a per-conversation location.

## 0.9.1 — 2026-11-30

- **Setup offers a schedule** (timesheet-setup, new Step 7): after the practice run, setup asks how drafts should run — weekly (prior work week), daily (previous workday), or "I'll ask for the runs manually". Nothing is preselected. Where the host can create a scheduled task from the conversation, setup proposes one for the user to accept; where it cannot, setup hands over the task prompt and says no schedule exists yet. The scheduled prompt stops after the table, saves the report to `history/`, and never writes to the billing system. No change to generate-timesheet: the existing non-interactive rule and the "save this report" command do the work.

## 0.9.0 — 2026-09-21

- **Pre-render invariants** (generate Phase 3, new step 6): four checks that must hold before a report is shown or written — billing-project allowlist (a raw work key is not a billing project), Needs Mapping separation (never bill a project literally named `Needs Mapping`/`needs_mapping`), evidence conservation (after dedup every retained event lands in exactly one row, never double-counted or dropped), and local-date bounds (convert to the configured timezone before assigning dates; split boundary-spanning sessions per §6 and drop the out-of-range portion). Each was observed failing in the Sept 7–11 2026 model bake-off, not written from intuition; `tests/evaluation/invariant_conformance.py` scores them and `METRICS.md` defines the metric.
- **Mixed-key sessions are apportioned, not clustered away** (generate Phase 2 step 5): sources no longer cluster separately per work key. Each source session is built first, then a session spanning several work keys is prorated by event count per methodology §1 "Mixed-Key Sessions". **This moves totals**, not just presentation: a session that previously became N independent per-key sessions — each earning its own wrap-up buffer and its own `max(duration, finalMinutes)` floor, then rounding up independently — now yields one session's duration split N ways. Measured on the mixed-key fixture (one Jira session, four events, two keys): **89 → 52 billed minutes, −41.6%; 1.50 h → 1.00 h after rounding**. The old rule billed the same stretch of desk time once per key; the new one bills it once. Expect lower totals on days with interleaved work keys, and treat that as a correction rather than a regression.
- **Agent Plugins v1.0.0 manifest** at the plugin root (`plugin.json`, spec 4.1), alongside the existing `.claude-plugin/plugin.json`. Claude Code reads only the latter — pointed at a plugin whose manifest is root-only it reports "No manifest found in directory" — so both ship until it reads the root, and `tests/conformance/` holds them byte-identical to make drift impossible. No methodology or skill content changes; the plugin's five skills already satisfy spec 7.1 (one skill per immediate child of `skills/`, no nesting), and it declares no `mcp.json` because its adapters bind to host-provided MCP tools by tool-name variant table, which spec 6.2 permits.
- **`agents/` stays unnamespaced** — a measured deviation from spec 8.2, not an oversight. The manifest's `agents` field takes plugin-relative paths and `claude plugin validate` accepts them (and errors on a bad path), but the runtime loader ignores it: installing `com.anthropic.claude-code/agents/` plus the field yields **Agents (0)** in the component inventory, against **Agents (1)** for `agents/` at the root. Measured on Claude Code 2.1.277 and re-measured on 2.1.278. The relocated form installs cleanly and fails silently, which would not surface until generate Phase 2 ran without its collectors. Portability is unaffected: v1 defines exactly two component types, skills and MCP servers (spec 7), and conformant clients ignore the rest.
- Methodology numbers themselves are unchanged in this release; §1, §3 and §6 are cited, not edited.

## 0.8.0 — 2026-07-08 (dry-run feedback release)

- **Suggestion pass for unkeyed sessions** (generate Phase 3): meetings/emails/chats with no work-item key are token-matched against billing project + milestone names (mapping file + the target's seeded project list, fetched read-only if needed) before landing in "Needs Mapping". Clear best match → attributed at confidence 0.55, flagged as "suggested: [project], confirm" — one confirmation resolves it and persists via the learning loop. Suggestions never silently promote.
- **Empty mapping is no longer a silent path:** generate runs the seed by default when the mapping is empty (explicit user acceptance required to skip); setup's dry run warns before validating against an empty mapping and treats "sessions resolve to real projects" as the success criterion.
- certinia-salesforce: seed project list doubles as the suggestion corpus (cached per session).

## 0.7.0 — 2026-07-07

- **Guided association interview** in the mapping seed (certinia-salesforce §9b step 5): key-in-name extraction is a team-specific convention, not a given. When it resolves fewer than half of a user's frequent projects, the seed now fetches active epics (new jira reference procedure) and runs a batched AskUserQuestion matching exercise — most-billed first, token-overlap candidates pre-ranked, "not epic work"/"skip" always offered. Confirmed pairs written as user-verified.
- Setup Step 5b documents the two seed paths (extraction vs. interview) and the extra ~5 minutes for teams without the naming convention.

## 0.6.0 — 2026-07-07 (pilot feedback release)

- **Mapping seed procedure** (certinia-salesforce §9b): pre-fill project-mapping.md from the user's 180-day timecard history + active assignments, auto-extracting work-item keys embedded in Certinia project names. Offered during setup, on "refresh mapping", and whenever generate-timesheet finds an empty mapping. Seeded rows marked unverified.
- Setup hardening from first real dry run: write only adapter-declared identity/settings keys (no invented names or sub-sources); enumerate shipped adapters by listing the folder; numeric questions as discrete options (client slider renders without a visible value).
- claude-code: session-listing MCP tools declared an INVALID binding (Cowork-only scope, no timestamps); probe fails with runtime guidance instead of silently returning nothing.
- m365 quirks: Teams search that can't date-scope reports "partial", never zero; sharepoint rejected as a settings value (no adapter semantics).
- confluence quirk: date-only lastModified → noon assumption + boundary-day flag.

## 0.5.0 — 2026-07-07

- New **github** adapter (tier 2, CALIBRATION PENDING): commits (author-date, diff-size-scaled baselines, 60-min cluster gap), PR/review events, MCP + gh CLI as dual bindings of one adapter. Attribution: key in branch/commit/PR → repo-default table → flag.
- New **claude-code** adapter (tier 2, CALIBRATION PENDING): local session logs as wall-clock spans — covers investigation time that produces no commits. Hard privacy contract: timestamps, repo, and key matches only; never transcript content.
- baselines.md: Template D (checkpoint sources — reusable for Azure DevOps/GitLab later) and Template E (session-log sources); tier table updated.
- adapter-spec: bindings may be CLI-via-Bash or local files — one adapter per product regardless of connection method.
- Pilot before team rollout: validate one dev's real week against both adapters; adjust size baselines via release.

## 0.4.0 — 2026-07-07

- New `timesheet-tune` skill: adjust personal measurement settings (rounding, work week, padding, clustering buffers, huddle default, tentative factor) in place, without re-running setup. Methodology numbers stay release-only; the skill explains the split and offers maintainers the release path.
- README rework: pitch, setup/weekly flow, how-it-works diagram (docs/flow.svg)

## 0.3.0 — 2026-07-06

- Learning loop: resolved "Needs Mapping" answers and confirmed recurring signals persist to `project-mapping.md` (ask-first)
- Push history audit trail: every billing write saves a record to `timesheet-config/history/` (table as pushed, evidence-vs-added split)
- Config: `config_version` field with migrate-on-load check; `user.work_week`; `options.padding` block (policy, daily target hours, fill); m365 `tentative_factor` setting
- Methodology: explicit billed-minutes definition — `max(duration, finalMinutes)`, adapter formulas win (resolves an ambiguity carried from the pre-plugin files)
- Golden fixture added (`tests/`, not shipped in the package): run before each release; unintended number movement blocks the release

## 0.2.0 — 2026-07-06

- Drift guards: required provenance headers on custom adapters; add-source asks "does the team already have one?" and imports before generating; verified adapters promote into plugin releases
- Configurable rounding (`options.rounding`: up | nearest, increment, minimum) and clustering buffers (`options.cluster_gap_minutes`, `options.wrapup_buffer_minutes`)
- `source-collector` agent pinned to a cost-efficient model for per-source collection; billing writes never delegated; scheduled runs stop after the table

## 0.1.0 — 2026-07-06

- Initial conversion of the Time Tracking Assistant project: adapter architecture (jira, confluence, m365, slack, certinia-salesforce target), config allowlist with roles, setup/add-source/remove-source skills
