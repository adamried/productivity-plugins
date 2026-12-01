# productivity-plugins

A plugin marketplace for Claude and ChatGPT.

| Plugin | Version | Description |
|--------|---------|-------------|
| [timesheet-assistant](./timesheet-assistant) | 0.9.5 | Generate billing-ready timesheets from activity evidence across your connected tools. Explicit opt-in sources, adapter architecture, optional Certinia (Salesforce PSA) write-back. |

## First-time setup

Setup takes a few minutes. You do it once.

### 1. Install the plugin

**Claude:** open **Customize > Plugins > Add > Add marketplace** and enter `adamried/productivity-plugins`. Then install **Timesheet Assistant**.

**ChatGPT desktop:** run these two commands in a terminal, then quit and reopen ChatGPT. They need the Codex command line tool.

```
codex plugin marketplace add adamried/productivity-plugins
codex plugin add timesheet-assistant@productivity-plugins
```

### 2. Connect your tools

Connect the tools you work in before you start: Jira and Confluence, Microsoft 365 (calendar, email, Teams), Slack, GitHub, and Salesforce if your hours go to Certinia. Setup offers only the tools that are already connected. Skip any you do not use.

### 3. Open a session that can keep your settings

Your settings are plain files in a folder, so the session needs a folder that will still be there next time.

- **Claude:** open **Cowork** and start a new task with a folder on your computer.
- **ChatGPT:** switch to **Work**.

A plain chat cannot keep the settings. If you start in one, setup tells you where to go and asks you nothing.

### 4. Say "Set up my timesheet"

Setup walks you through these steps:

1. **Settings folder.** It finds your settings folder or asks where to create one.
2. **Your tools.** It lists your connected tools. You choose the ones where you do work that should count. Leave out tools you only read.
3. **A few questions.** Where finished timesheets go, your timezone and work week, and how hours round.
4. **Your identity.** It looks up your account in each tool and shows you the result to confirm.
5. **Your projects.** If you chose a billing system, it offers to pull your recent projects so drafts show project names from the first run. Accept this.
6. **A practice day.** It offers a draft for yesterday so you can check the result.
7. **A schedule.** Weekly, daily, or "I'll ask for the runs manually".

Setup saves nothing to a billing system.

### 5. Generate a timesheet

Say **"Generate my timesheet for last week."** Review the table and confirm anything it flags.

The plugin asks before it saves hours to a billing system, and it never submits a timesheet for you.

To change a setting later, say **"Tune my timesheet settings."** To add or remove a tool, say **"Add a source"** or **"Remove a source."**

More detail is in the [plugin README](./timesheet-assistant/README.md) and the [changelog](./timesheet-assistant/CHANGELOG.md).
