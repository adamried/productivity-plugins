---
name: add-source
description: Add a new activity source, reference source, or billing target to the timesheet assistant's config allowlist. Use when the user says "add a source", "add [tool] to my timesheet", "start tracking [tool]", "track my [tool] activity", or wants a newly connected MCP/connector to count toward their timesheet.
---

# Add Source

Add a connector to the timesheet config allowlist, scaffolding a custom adapter if no shipped one exists. Use the host's structured questioning capability for all decisions.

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
4. Ask once for an explicit path, or offer to run **timesheet-setup**. Then stop.

## Step 1 — Load Config

Locate `timesheet-config/config.yaml` through the **Config Resolution Order** above. Missing → direct the user to run timesheet-setup instead.

## Step 2 — Identify the Candidate

If the user named a tool, use it. Otherwise inventory available MCP tools, subtract already-enabled sources, and ask which connector to add, one option per detected product (for example one AskUserQuestion call).

## Step 3 — Role and Semantics

Ask, using structured questioning where available (for example AskUserQuestion):

1. **Role:** activity source (my work happens here) / reference only (lookups, never billed) / billing target.
2. If activity: **which shipped adapter fits**, when ambiguous (e.g., a new Atlassian connector → existing jira/confluence adapters vs. a genuinely new product → custom adapter).

## Step 4a — Shipped Adapter Path

If an adapter exists in `generate-timesheet/references/adapters/` for this product: collect its `settings_keys` and `identity_keys` values (resolve identities automatically where the connector offers a current-user tool; confirm with the user), append the source entry to `config.yaml`, done.

## Step 4b — Custom Adapter Path

No shipped adapter → BEFORE generating anything, ask (for example via AskUserQuestion): "Does your team already have an adapter for this product — from a teammate or a pending plugin update?" If yes, import that file into `timesheet-config/adapters/` verbatim (record `based_on: imported from <person>` in its provenance) and skip to Step 5. Independently generated adapters for the same product drift and silently break cross-user comparability; importing beats regenerating, always.

Otherwise scaffold `timesheet-config/adapters/<name>.md` following `generate-timesheet/references/adapter-spec.md`:

1. **Probe the connector once** — call its most obvious search/list tool for the user's recent activity and record actual tool names and response shapes into the Tool Binding section. Build the parser from observed output, not assumptions.
2. Interview, using structured questioning where options are enumerable (for example AskUserQuestion): What counts as a work event here? Which tier does the evidence resemble — declared time, explicit records, or messages (pick the matching baseline template from `baselines.md`)? How does an event map to a project (attribution ladder)? What should be excluded?
3. Write the adapter with all required spec sections, including a filled `provenance` block. Stick to the baseline template numbers unless there's a stated reason to deviate — templates are what keep separately authored adapters convergent. Unmeasurable event types get the candidate-and-flag treatment, never auto-billing.
4. Add org-specific attribution data (keywords, defaults) to `project-mapping.md`, not the adapter.
5. Append the source entry to `config.yaml`.

## Step 5 — Verify

Run the new adapter's availability probe and a one-day fetch. Show the user a sample of extracted events and ask whether the baselines and attribution look sane before finishing. Adjust if not.

For custom adapters: after verification, suggest sharing the adapter file with the plugin maintainer so it ships in the next plugin release — that is how the team stays on one set of numbers.

Report the updated allowlist when done.
