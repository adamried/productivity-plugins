---
name: remove-source
description: Remove one or more sources from the timesheet assistant's config allowlist. Use when the user says "remove a source", "stop tracking [tool]", "drop [tool] from my timesheet", or "disable [tool] as a timesheet source".
---

# Remove Source

Remove entries from the config allowlist. Editing config is the only action — adapter files are never deleted, so re-adding later is instant.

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

## Steps

1. Locate `timesheet-config/config.yaml` through the **Config Resolution Order** above. Missing → nothing to remove; point to timesheet-setup.
2. If the user named the source(s), confirm the match. Otherwise list currently enabled sources (with roles) and ask which to drop — multiSelect structured questioning where the host has it (AskUserQuestion is one example), numbered options inline otherwise: "Which sources should stop counting toward your timesheet?"
3. Special cases:
   - Removing a source that also holds the `reference` role used for live mapping (e.g., a wiki hosting the mapping page): ask whether to keep the reference role while dropping activity. Roles are independent.
   - Removing the `billing_target`: confirm the user wants table-only output going forward.
4. Edit `config.yaml`: remove the entries (or just the dropped roles). Leave `identities` values in place — they are harmless and useful on re-add. Leave custom adapter files in `timesheet-config/adapters/` untouched.
5. Show the updated allowlist and remind the user that add-source re-enables anything later.
