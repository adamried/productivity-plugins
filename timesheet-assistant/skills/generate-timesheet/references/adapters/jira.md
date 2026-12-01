# Adapter: Jira

## 1. Metadata

```yaml
adapter: jira
roles: [activity, reference]
tier: 2
identity_keys: [jira_account_id]
settings_keys: [project_keys, work_item_pattern]
```

## 2. Tool Binding

| Capability | Known tool-name variants | Required? |
|------------|--------------------------|-----------|
| search issues (JQL, with changelog) | `searchJiraIssuesUsingJql`, `jira_search` | yes |
| get single issue | `getJiraIssue`, `jira_get_issue` | yes |
| get changelogs in batch | `jira_batch_get_changelogs` | no (fallback: expand changelog on search) |
| resolve current user | `atlassianUserInfo`, `jira_get_user_profile` | no (setup/probe only) |

## 3. Availability Probe

Search `project in (<project_keys>) AND updatedDate >= -1d` with maxResults 1. Failure → source unavailable.

## 4. Fetch Procedure

```
JQL: project in (<project_keys>) AND updatedDate >= "<start>" AND updatedDate <= "<end>"
fields: summary, status, issuetype, parent, priority
expand: changelog
```

Then filter: keep only `changelog.histories[]` entries where `history.author.accountId == identities.jira_account_id`. Paginate until the window is exhausted.

## 5. Event Extraction

For each kept history entry, for each item in `history.items`, record one event. `workKey` = the issue's resolved epic (see hierarchy below).

Baselines per changelog item (Template B):

| Field changed | Base minutes |
|---------------|-------------|
| `status` | 8 |
| `description` | 6 |
| `comment` | 6 |
| `resolution` | 5 |
| `story_points` / `storyPoints` | 5 |
| `summary` | 4 |
| `issuelinks` / `link` | 4 |
| `sprint`, `attachment`, `fixVersions` | 3 |
| `assignee`, `priority`, `labels`, `components` | 2 |
| any other field | 5 |

Multiple items in one history entry happened in one save: sum them, **cap 20 min per history entry** before multipliers.

### Epic Hierarchy Resolution

- Epic → itself. Story/Bug/Task → `parent` (should be the epic). Sub-task → parent story → that story's parent epic.
- Maximum 2 hops. No epic after 2 hops → `workKey = UNKNOWN:<issueKey>`. Break on cycles (stop if an issueKey repeats). Cache resolved keys for the session.

## 6. Clustering Parameters

Defaults: cluster gap 30 min, wrap-up buffer 30 min.

## 7. Attribution Rules

`workKey` (epic) → billing project via the user's mapping file; unmapped epics go to the target adapter's live lookup, then "Needs Mapping". `UNKNOWN:` keys are flagged with the issue key and summary.

## 8. Multipliers and Confidence

| Condition | Multiplier |
|-----------|-----------|
| Content delta > 1500 chars (description/comment diff) | ×1.4 |
| > 3 field changes in one history entry | ×1.2 |
| ≥ 3 comments in one session | ×1.2 |
| > 2 unique users changed the same issue in the session window | ×1.15 |

| Condition | Confidence |
|-----------|-----------|
| Session includes status change or description edit | 0.9 |
| Minor fields only (labels, sprint, assignee) | 0.7 |

## 9. Reference Procedures

- **Work-item hierarchy lookup** for other adapters: given an issue key found in a message/page/meeting (matching `settings.work_item_pattern`), resolve its epic via the same hierarchy walk and return the epic workKey.
- **Active epics list** for the billing target's mapping seed association interview: `project in (<project_keys>) AND issuetype = Epic AND updatedDate >= -90d` → key + summary + status. Cheap, one query.
- **Live mapping page fetch** is a Confluence reference procedure, not Jira's.

## 11. Known Quirks

- Two Atlassian MCP servers may be connected simultaneously with different tool names; bind by variant table, use one server consistently within a run.
- `expand: changelog` may truncate long changelogs; if `changelog.total > changelog.maxResults` on an issue, fetch that issue's full changelog individually.
