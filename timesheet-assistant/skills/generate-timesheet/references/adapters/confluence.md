# Adapter: Confluence

## 1. Metadata

```yaml
adapter: confluence
roles: [activity, reference]
tier: 3
identity_keys: [jira_account_id]   # Atlassian accountId is shared
settings_keys: [spaces, mapping_page_id, work_item_pattern]
```

## 2. Tool Binding

| Capability | Known tool-name variants | Required? |
|------------|--------------------------|-----------|
| CQL search | `searchConfluenceUsingCql`, `confluence_search` | yes |
| get page (body + version + history) | `getConfluencePage`, `confluence_get_page` | yes |

## 3. Availability Probe

CQL `contributor = "<accountId>" AND lastModified >= now("-7d")` limit 1.

## 4. Fetch Procedure

```
CQL: contributor = "<accountId>"
     AND lastModified >= "<start>" AND lastModified <= "<end>"
     AND space in (<settings.spaces>)
     ORDER BY lastModified ASC
```

For each result, get page details: `version.number`, `version.by.accountId`, `version.when`, `history.createdBy.accountId`, `history.createdDate`, `body.storage.value`.

## 5. Event Extraction

### Preferred: revision history table

Scan `body.storage.value` for a `<table>` whose header row contains (case-insensitive, partial match): a Version column (`Version|Ver|Rev|#`), Date (`Date|Updated|Modified`), Author (`Author|Editor|Updated By|Modified By`), Changes (`Changes|Description|Summary|What Changed|Notes`).

If found: extract data rows; match the Author cell against the user's accountId (`<ri:user ri:account-id>` mention), display name, or email; keep only matching rows. Each row → one event: timestamp = parsed Date (date-only → noon in user's timezone), classification from Changes keywords.

- **Major keywords:** `major`, `added`, `rewrote`, `restructured`, `created`, `significant`, `updated [section]`, `new [section]`
- **Minor keywords:** `minor`, `typo`, `fix`, `format`, `style`, `cleanup`, `whitespace`

### Fallback: version inference (no table)

- `version == 1` and creator is the user → one creation event at `history.createdDate`.
- `version == 1` and creator is NOT the user → skip, flag (possible CQL false positive).
- `version > 1`, latest author is the user → one event at `version.when`, classified major.
- `version > 1`, latest author is NOT the user → one event at the CQL `lastModified` (approximate), classified minor (conservative); flag: `Page "[title]" — user is a contributor but not the latest author; version count [N]; time may be underestimated.`
- High version count with no table → still ONE inferred event, plus flag: `Page "[title]" has [N] versions but no revision history table; estimate may be low.`
- `version == 1` but `lastModified != createdDate` → treat as creation event.

### Baselines (Template B)

| Condition | Base minutes |
|-----------|-------------|
| Page creation (version 1) | 10 |
| Major edit | 8 |
| Minor edit | 4 |

Default when unclassifiable: major if version delta ≥ 2 from previous known version, else minor.

### workKey resolution

Scan the first 500 chars of `body.storage.value` for `settings.work_item_pattern` (e.g., a work-item key). First match → that key's epic (via the jira adapter's hierarchy reference procedure) becomes the workKey. No match → workKey = `SPACE:<spaceKey>`.

## 6. Clustering Parameters

Defaults: cluster gap 30 min, wrap-up buffer 30 min.

## 7. Attribution Rules

1. Epic workKey → billing project via mapping file.
2. `SPACE:` workKey → the user's mapping file must define space → billing project defaults (including personal-space handling). Unlisted spaces → "Needs Mapping".

Parallel Jira+Confluence work on the same epic is expected: do not drop events, let merge Rule A handle it.

## 8. Multipliers and Confidence

| Condition | Multiplier |
|-----------|-----------|
| Page body > 3000 chars | ×1.3 |
| ≥ 3 versions of the same page in one session | ×1.2 |
| > 2 unique contributors in the session window | ×1.1 |

| Condition | Confidence |
|-----------|-----------|
| Event from a revision history table row | 0.9 |
| Inferred without revision history table | 0.75 |

## 9. Reference Procedures

- **Live billing-mapping fetch:** if `settings.mapping_page_id` is set, fetch that page in Phase 1 and parse its mapping table (workKey/category → billing project). Merged per SKILL.md Phase 1 rules.

## 11. Known Quirks

- `getConfluencePage` returns only the latest version's metadata; full per-version history would need one API call per version — that is why the revision history table is the preferred evidence.
- Trust the CQL `contributor` filter for inclusion, but never attribute the latest version to the user without checking `version.by.accountId`.
- **Date-only timestamps (observed):** some results return `lastModified` as a bare date with no time. Assume noon in the user's timezone (consistent with the revision-table rule), and when such an event lands on the first or last day of the requested range, flag it: the true edit may belong to the adjacent day.
