---
name: timesheet-tune
description: Adjust how the timesheet assistant measures and calculates for this user — rounding mode, work week, padding target and fill, clustering buffers, huddle default, tentative-meeting factor. Use when the user says "tune my timesheet", "adjust rounding", "change my work week", "change how time is measured or calculated", "adjust the baselines", or "update my timesheet settings". For methodology-level changes (baselines, confidence, caps) it explains the plugin-release path instead of editing config.
---

# Timesheet Tune

Adjust personal measurement settings in `timesheet-config/config.yaml` without re-running full setup. Use the host's structured questioning capability for every decision.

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

1. Locate `timesheet-config/config.yaml` through the **Config Resolution Order** above. Missing → direct the user to timesheet-setup.
2. If the user named a setting, go straight to it. Otherwise ask which to adjust (multiSelect where the host supports it, for example AskUserQuestion; otherwise numbered options inline): **rounding** (mode up/nearest, increment), **work week** (which days "week" means), **padding** (policy, daily target hours, default fill), **clustering buffers** (cluster gap, wrap-up buffer), **huddle default minutes**, **tentative-meeting factor** (m365).
3. For each selected setting: show the current value and what it does in one line, then ask for the new value with sensible options.
4. Write the changes to `config.yaml`, list exactly what changed, and note it takes effect next run. If a timesheet was generated earlier in this conversation, offer to regenerate it under the new settings.

## The Line Between Settings and Methodology

Settings above vary by **person** (schedule, role, taste) and belong in config. Methodology numbers — per-event baselines, multipliers, confidence bands, session caps, dedup tiers — define what an hour **means** for everyone who uses the plugin, and are deliberately not configurable. They change only through plugin releases, so the whole team's hours stay comparable.

If the user asks to change a methodology number:

1. Explain the split and the reason (two users with different baselines produce incomparable timesheets that look identical).
2. **If they maintain the plugin** (the plugin source folder or repo is accessible to them): offer the release path — edit the adapter or methodology file in source, add a CHANGELOG.md entry stating what moved and why, re-run `tests/golden-day.md` (updating its expected values intentionally if the change is the point), bump the version in `.claude-plugin/plugin.json` and the marketplace manifest, and republish. Offer to do these steps with them now.
3. **Otherwise:** suggest sending the request to the plugin maintainer, and note which file the change belongs in so the request is concrete.

Never edit shipped adapter numbers by writing a same-name override into `timesheet-config/adapters/` just to change a baseline — that is drift wearing a disguise. Overrides exist for tool-name binding fixes, not for private methodology forks.
