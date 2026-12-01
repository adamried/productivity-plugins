# Timesheet Assistant

Tired of manually keeping track of everything you do? Context switching so hard that writing down how you spent each minute would itself need a timesheet line? Your work already leaves a trail — tickets you touched, pages you edited, meetings you sat through, Slack threads you survived. **This plugin reads the trail and writes the timesheet.**

![How it works](docs/flow.svg)

If you need to adjust how things are measured or calculated — rounding, work week, padding, session buffers — say **"tune my timesheet settings"** and your config updates in place. The deeper methodology (baselines, confidence scoring, caps) is versioned with the plugin so everyone's hours stay comparable; changing those is a plugin release, not a setting.

## Set up once — about 5 minutes

1. **Install the plugin.** One click; it's available everywhere.
2. **Pick a config home.** A folder your agent host can read and write — a connected project/workspace folder, or the conventional config folder under your home directory. Your settings live there, in plain files you can read and edit.
3. **Connect your tools.** Atlassian, Microsoft 365, Slack, Salesforce — whatever applies to you.
4. **Say `/timesheet-setup`.** Answer a few multiple-choice questions: which tools count as *your work* (not just things you read), where hours get written, how rounding behaves.

That's the whole setup. No instructions to write, no prompt to maintain.

## Every week after

1. Say **"generate my timesheet for last week."**
2. Review the table; confirm anything flagged ("add a 15 min huddle with Sam on Tuesday").
3. Say **"push to Certinia."** You see exactly what's evidence-backed before anything is written, and every push saves a receipt to your `history/` folder.
4. Hit **Submit** in Certinia yourself — the one step it deliberately won't do for you.

It asks a few mapping questions the first week or two; answers stick, so it gets quieter every run. Prefer zero effort? Schedule it weekly and have the draft table waiting Monday morning.

## Skills

| Skill | Purpose |
|-------|---------|
| `timesheet-setup` | One-time onboarding: detects your connected tools, interviews you, writes your config |
| `generate-timesheet` | The core workflow: "generate my timesheet for last week" |
| `add-source` | Opt a new connector in (uses a shipped adapter or scaffolds a custom one) |
| `remove-source` | Opt a source out |
| `timesheet-tune` | Adjust personal measurement settings (rounding, work week, padding, buffers) without redoing setup |

## Design Principles

- **Explicit opt-in.** Only sources listed in your config are ever queried. Connected-but-unlisted connectors are invisible to the workflow — information-sourcing tools never get mistaken for places you do billable work.
- **Roles per connector:** `activity` (evidence of your work), `reference` (read-only lookups), `target` (where hours are written). One connector can hold several, declared separately.
- **Never invents time.** Ambiguous or unmeasurable activity (like chat huddles) is flagged for your confirmation, never auto-billed. Manually padded or leveled hours are always disclosed evidence-vs-added before any push.
- **Adapter architecture.** Each source is one markdown file declaring tool bindings, event extraction, baselines, clustering, and attribution. Shipped: Jira, Confluence, Microsoft 365 (Calendar/Email/Teams), Slack, GitHub (commits/PRs — MCP or gh CLI), Claude Code sessions (wall-clock spans, metadata only — never transcript content), plus a Certinia (Salesforce PSA) billing target. New connector = one new adapter file in your config folder; the plugin core never changes.
- **Versioned methodology.** The numbers that define what an hour means change only through plugin releases — recorded in CHANGELOG.md and regression-checked against a golden fixture — so everyone's timesheets keep meaning the same thing.
- **Tunable where it's personal.** Rounding (always-up vs. nearest), work week, padding target, and clustering buffers are per-user config. Judgment values (baselines, confidence bands, caps) are deliberately not.
- **Cost containment (where the host allows it).** On a Claude host, per-source collection runs in `source-collector` subagents pinned to a cost-efficient model, so the heavy token work stays cheap regardless of which model drives the conversation. Billing writes never run in subagents. Hosts without subagents run the same collection inline in the main conversation — slower and not cost-optimised, but the same methodology and the same output.
- **Host-neutral.** The skills are prose, not Claude API calls. They name capabilities (structured questioning, file search, concurrency, subagents) rather than tools, and document a fallback for each, so a non-Claude host such as Pi executes them by asking questions inline and collecting sources sequentially.

## Keeping a Team in Sync

The plugin is the sync point; `timesheet-config/adapters/` is staging. Before generating a custom adapter, check whether a teammate already has one and import it (add-source asks this first). Every custom adapter carries a provenance header (who, when, generated-with) so drift is auditable. Once an adapter is verified against real data, send it to the plugin maintainer for the next release — two independently generated adapters for the same product will diverge on baselines and attribution, and cross-user numbers silently stop being comparable. Watch CHANGELOG.md when updating: methodology changes are called out there.

## Your Data Layout

The plugin is read-only after install. Everything personal lives in your config home:

```
timesheet-config/
├── config.yaml          # identities, source allowlist, billing target, options
├── project-mapping.md   # your org's work-key → billing project data — grows as you answer mapping questions
├── adapters/            # your custom adapters for non-shipped connectors
└── history/             # audit trail: every pushed timesheet, with its evidence-vs-added split
```

Run `timesheet-setup` to create it.

## Requirements

- An agent host that can read and write files, and a folder to use as the config home. Claude Cowork or ChatGPT Work with a connected project folder are recommended but not required; any host with file access works, with optional capabilities (subagents, structured questioning, recursive file search) degrading to documented fallbacks.
- MCP connectors for whichever sources you enable (Atlassian, M365, Slack, Salesforce, ...) — or CLI/local-file bindings where an adapter supports them (gh CLI, Claude Code logs)
