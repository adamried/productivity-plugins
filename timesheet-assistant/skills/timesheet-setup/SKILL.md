---
name: timesheet-setup
description: One-time onboarding for the timesheet assistant. Use when the user says "set up my timesheet", "timesheet setup", "configure the timesheet assistant", "onboard me", or when generate-timesheet finds no config file. Detects connected tools, interviews the user with structured questions, and writes the timesheet-config folder.
---

# Timesheet Setup

Interview the user and generate their `timesheet-config/` folder. Use the host's structured questioning capability for every decision point — enumerated options, not open-ended prose questions. Never enable a source the user did not explicitly select.

## Host Capabilities

Two host capabilities are used below, and neither is required:

- **Structured questioning** — asking a question with enumerated choices; Claude Code's
  AskUserQuestion tool is one example. When the host has no such capability, ask the questions
  directly in the conversation as numbered options inline, one message per batch, and read the
  user's reply. Never silently pick a default for them.
- **File search** — a recursive **file-search capability** for locating files below a directory
  (Glob is one example). It is an optional optimisation only: the **Config Resolution Order**
  below reaches the config by checking known paths, and the user can always supply an
  explicit path instead.

## Config Resolution Order

Resolve the config home with the first of these that succeeds, and say which one you used:

1. An explicit path the user gave, or `TIMESHEET_CONFIG_HOME` if the host exposes environment
   variables.
2. The conventional user config location for this host: a `timesheet-config` folder under the
   user's config directory, or failing that directly under the user's home directory. Join path
   segments with the host's own separator rather than assuming a platform's literals.
3. `timesheet-config/config.yaml` relative to the root of the current repository or workspace,
   when the host has one.
4. Ask once for an explicit path to an existing config home. Then stop searching — this skill creates one in Step 1 instead.

## Step 0 — Check This Conversation Can Keep the Settings

Setup writes settings files, and every later run reads them. Before asking the user anything, check that this conversation can read and write a folder that will still be there in a later conversation: a folder on the user's computer, or a workspace or project folder the user can open again.

These do not count: a temporary sandbox, a file offered as a download, or an outputs area that belongs to this one conversation.

If there is no such folder, stop here. Do not run the interview, and never say settings were saved. Tell the user three things in plain words:

1. **What is wrong:** "This kind of chat can't keep your timesheet settings. I would have to ask you everything again next time."
2. **Where to go.** In Claude: "Open Cowork, start a new task there, and say 'set up my timesheet'." In ChatGPT: "Switch to Work and say 'set up my timesheet'." On another host, name the mode that works with folders if you know it; otherwise say setup needs a mode that can work with a folder.
3. **Nothing is lost:** no questions have been asked yet.

Some hosts can move a conversation into a mode that works with folders; ChatGPT handing a chat over to Work is one example. When the host offers that, accept it and continue from Step 1 there. When it does not, the user has to start a new session: say so, so they do not wait in this one.

If you cannot tell whether a folder will last, ask once: "Can you open this folder again later, outside this chat?" Continue only on yes.

## Step 1 — Locate or Create the Config Home

Walk the **Config Resolution Order** above. If a `config.yaml` is found, ask whether to update it (rerun relevant steps, preserve unchanged answers) or start fresh. If none is found, ask where the config home should live — an explicit path, or the conventional user config location — and create it there. Config must live in user-editable files. Never create the config home in a location Step 0 rules out.

## Step 2 — Detect Available Connectors

Inventory currently available MCP tools and group them by product (Atlassian/Jira/Confluence, Microsoft 365, Slack, Salesforce, and any others present). This inventory is used ONLY to build the question options below. Detection is not enablement.

Also enumerate the shipped adapters by listing the generate-timesheet skill's `references/adapters/` folder — do not assume or recall the list. Offer a source only with its shipped adapter's actual capabilities and sub-sources; anything else is the add-source custom path, not an improvised config entry.

## Step 3 — Interview

Ask in this order. With structured questioning, batch up to 4 questions per call where sensible (for example one AskUserQuestion call); without it, ask the same batch as numbered options inline. Present numeric answers as discrete labeled options ("8 hours", "6 hours", "Custom…") — never range/slider-style inputs, which some clients render without showing the selected value.

1. **Activity sources** (multiSelect): "Which of these tools represent places you actually DO work that should count toward your timesheet?" Options = detected connectors with a shipped or plausible adapter. Nothing preselected conceptually: the user must actively choose each one. Connectors used only for looking things up should NOT be selected.
2. **Sub-source granularity:** if M365 is selected, ask which sub-sources count (calendar / email / Teams chat, multiSelect).
3. **Billing target:** "Where should the finished timesheet be written?" Options from detected connectors with a target-role adapter (e.g., Certinia/Salesforce), plus "None — table output only".
4. **Timezone** (offer likely options based on locale, allow custom) and **work week** — which days count when they say "week" (default Mon–Fri; offer Sun–Thu, Mon–Sat, custom).
5. **Options:** huddle/call default minutes for confirmed candidates (0 = always ask); whether padding/leveling to a daily target is ever allowed (if yes: the daily target hours — default 8, part-timers differ — plus an optional default fill project/category for added hours, or "ask each time"; note the mandatory evidence-vs-added disclosure).
6. **Rounding policy:** mode — "Always round up (conservative, favors the timesheet)" vs. "Round to nearest increment (ties round up — more accurate)"; increment (0.25 hr default). The 0.25 hr minimum for any day with real activity applies in both modes.

## Step 4 — Resolve Identities

For each selected source, resolve the user's identity automatically where possible and confirm rather than ask cold:

- Atlassian: current-user tool (`atlassianUserInfo` or variant) → accountId.
- Slack: search users by the user's email → Slack user ID.
- M365: `get_me` → primary email.
- Salesforce target: resolved live at push time; nothing stored.

Show resolved identities for confirmation before writing.

## Step 5 — Write the Config

Create in the resolved config home:

```
timesheet-config/
├── config.yaml
├── project-mapping.md      # billing mapping (skeleton if new)
├── adapters/
│   └── README.md           # "custom adapters go here; see adapter-spec"
└── history/                # created on first push/save — audit trail of generated timesheets
```

`config.yaml` shape:

```yaml
config_version: 1
user:
  timezone: <tz>
  work_week: [mon, tue, wed, thu, fri]
identities:
  jira_account_id: <id>
  slack_user_id: <id>
  email: <email>
sources:                      # allowlist — ONLY these are ever queried
  - adapter: jira
    roles: [activity, reference]
    settings:
      project_keys: [<KEY>]
      work_item_pattern: '<KEY>-\d{4,6}'
  - adapter: confluence
    roles: [activity, reference]
    settings:
      spaces: [<spaces>]
      mapping_page_id: <id or null>
  # ... only what the user selected
billing_target:
  adapter: certinia-salesforce   # or null
options:
  huddle_default_minutes: 0
  padding:
    policy: disclose-before-push         # or never
    daily_target_hours: 8
    fill: null                           # billing project/category for added hours; null = ask each time
  rounding:
    increment_hours: 0.25
    mode: up                             # or nearest
    minimum_hours: 0.25
```

Ask source-specific settings as needed while writing (tracker project keys, wiki spaces, optional live mapping page ID).

**Key discipline (hard rule):** write ONLY the `identity_keys` and `settings_keys` each adapter declares, with exactly those names — never invent alternatives (`atlassian_account_id`, `sub_sources`, etc. are drift). Never add sub-sources an adapter does not define. The generate skill binds by the adapter's declared keys; invented keys silently break collection.

## Step 5b — Seed the Billing Mapping

If the chosen billing target's adapter defines a **mapping seed procedure** (certinia-salesforce §9b does), offer to run it now. It pulls the user's recent timecard projects and active assignments, auto-extracts work-item keys embedded in project names, and pre-fills `project-mapping.md` — so first runs resolve instead of dumping everything into "Needs Mapping". Mark seeded rows unverified. Strongly recommend accepting; skipping means a noisy first week.

Key-in-name extraction only works where the team's naming convention embeds work-item keys (e.g., `Acme - CAP - ACM-1042 - Checkout Redesign`). For teams without it, the seed procedure's **guided association interview** kicks in: a short batched matching exercise pairing their most-billed projects with their active epics. Budget five extra minutes of setup for those users — it replaces weeks of "Needs Mapping" flags.

`project-mapping.md` skeleton sections: (1) work-key → billing project override cache; (2) non-project milestone/category reference; (3) activity-type → category table; (4) keyword table for unkeyed references; (5) chat defaults — team-wide channels, known DM counterpart → project associations, vendor channels; (6) space defaults if a wiki source is enabled. Populate whatever the user can provide now; empty sections are fine — the live lookup and "Needs Mapping" flow fill them over time.

## Step 6 — Validate

Offer a dry run: generate a one-day timesheet for yesterday. **Before running it, check the mapping is non-empty** — if the user skipped Step 5b, warn plainly: "Without the seed, this dry run will show hours but almost no project names. Run the seed first?" Confirm sources bind, identity filters return the user's own activity, and mapping resolves at least partially — a dry run where most sessions resolve to real projects is the success criterion, not just clean collection. Report what worked and what needs attention.

## Step 7 — Offer a Schedule

Ask one question, with structured questioning where the host has it and as numbered options inline where it does not: "How do you want your timesheet drafts to run?" Nothing is preselected, and no schedule is ever created that the user did not choose.

1. **Weekly** — a draft of the prior work week, ready on the first morning of the next one. Default: the first day of `user.work_week` at 8:00 in the configured timezone. Let the user change the day and time.
2. **Daily** — a draft of the previous workday, each work-week morning. Default 8:00. "Previous workday" follows `user.work_week`, so the first run of the week covers the last workday of the week before.
3. **I'll ask for the runs manually** — no schedule. Tell the user the phrase to use ("generate my timesheet for last week") and stop.

For Weekly or Daily:

- **Scheduling is a host capability, not a requirement.** Scheduled tasks in Claude Cowork and in ChatGPT are two examples. When the host can create a scheduled task from the conversation, propose one and let the user accept it through the host's own confirmation. When it cannot, show the task prompt below, tell the user where the host's scheduling page is, and say plainly that no schedule exists yet. Never report a schedule as created unless the host confirmed it.
- **Check for an existing one first.** Ask whether a timesheet schedule already exists on this host. Do not create a second one; offer to replace or keep it.
- **Task prompt** (fill in the range and the resolved config home; change nothing else):
  `Generate my timesheet for <last week | the previous workday> using the timesheet-config folder at <config home>. This is a scheduled run: do not wait for confirmations, stop after the table, save this report, and do not write to the billing system.`
- **Point the task at the config home** so the run can read the settings and save the draft beside them.
- **Tell the user three things:** the draft is saved to the `history` folder in the config home; a run that uses a folder on their computer needs the computer awake and the app open, and may run late if it was not; saving hours to the billing system never happens on a schedule and always needs a live session.
- **Where to change it:** the host's own scheduled-tasks page is the record. Running setup again does not alter an existing schedule.

Close by telling the user: `generate-timesheet` runs the workflow; `add-source` / `remove-source` manage the allowlist later.
