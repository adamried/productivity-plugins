# Adapter: Certinia (FinancialForce PSA) via Salesforce

Billing target and live project lookup for orgs running Certinia PSA on Salesforce.

## 1. Metadata

```yaml
adapter: certinia-salesforce
roles: [target, reference]
identity_keys: []                # resolved live via getCurrentUser
settings_keys: [billable_default]
```

## 2. Tool Binding

| Capability | Known tool-name variants | Required? |
|------------|--------------------------|-----------|
| SOQL query | `Salesforce:query`, `<Org> Salesforce:query`, `salesforce_query`, `soql_query` | yes |
| get current user | `Salesforce:getCurrentUser`, `<Org> Salesforce:getCurrentUser`, `salesforce_get_current_user` | yes |
| create record | `Salesforce:create`, `<Org> Salesforce:create`, `salesforce_create` | yes (target writes) |
| update record | `Salesforce:update`, `<Org> Salesforce:update`, `salesforce_update` | yes (target writes) |
| describe object | `describeSObject`, `salesforce_describe` | no (field-name fallback) |

Some organizations publish their own Salesforce connector, and its tools carry the organization's name as a prefix; the `<Org> Salesforce:*` rows stand for those. The other variants cover standard Salesforce MCP connectors. If none bind in your org, create a copy of this adapter in `timesheet-config/adapters/` with your connector's actual tool names — user adapters override shipped ones of the same name.

## 9. Reference Procedure: Live Project Lookup

Resolve an unmapped workKey (epic) to a Certinia Work entry. Run whenever Phase 3 mapping encounters an epic absent from the user's mapping file. Cache results per session.

**Step 1 — Build search candidates:** the epic key exact (e.g., `ACM-1042`); the 2–3 most distinctive words from the epic summary with stop words and platform tokens removed (`a, an, the, and, or, of, for, in, on, to, is, with, by`, plus org platform names — see the user's mapping file). Generate hyphenated and unhyphenated variants.

**Step 2 — Query:**

```soql
SELECT Id, Name, pse__Is_Active__c
FROM pse__Proj__c
WHERE (Name LIKE '%<epic_key>%' OR Name LIKE '%<kw1>%' OR Name LIKE '%<kw2>%')
  AND pse__Is_Active__c = TRUE
ORDER BY Name LIMIT 20
```

If the active-flag field differs in the org, drop the filter and post-filter (confirm with describe).

**Step 3 — Tiebreakers:** 0 results → retry once without the active filter; still 0 → flag `[NEEDS-BILLING-PROJECT] <key> <summary> — no project found; likely not created by finance yet.` 1 result → use it. 2+ → (a) unique exact key substring in Name wins; (b) highest token overlap with the epic summary (Jaccard, winner must lead by > 0.10); (c) the candidate appearing in the user's `pse__Timecard__c` history over 180 days; (d) still tied → flag `[AMBIGUOUS-MAPPING]` with all candidates and the token-overlap default.

If the summary is fewer than 3 words after stop-word removal, require an exact key match — generic words match too noisily. When an epic spans Cap/NonCap projects, prefer the Name containing "CAP" if the epic is capitalized roadmap work; else present both.

**Step 4 — Milestone resolution:** capitalized epic projects DO require a Milestone. Always run:

```soql
SELECT Id, Name FROM pse__Milestone__c WHERE pse__Project__c = '<project_id>'
```

Expect exactly one child named `Project Work` — use it. Unfamiliar milestone sets → check the user's recent timecards, else flag. Non-epic activity milestones (maintenance, admin, training, PTO) come from the user's mapping file, not this lookup.

**Step 5 —** On a high-confidence resolution, offer to write the row back to the user's mapping file. Ask first; never auto-update.

**Suggestion corpus:** the project + milestone name list produced by §9b steps 2–3 doubles as the corpus for the generate skill's Phase 3 suggestion pass (token-matching unkeyed meeting/email/chat labels against project names). If Phase 3 needs it and no seed ran this session, run steps 1–3 read-only (no mapping writes) and cache the list for the session.

## 9b. Reference Procedure: Mapping Seed (setup / refresh / empty mapping)

Pre-fill the user's `project-mapping.md` from Certinia itself, so first runs don't dump everything into "Needs Mapping". Run during setup, on "refresh mapping", or when generate-timesheet finds an empty mapping. Always ask before writing; mark every written row `(seeded from Certinia <date> — verify)`; never overwrite manually maintained rows.

1. **Resolve the Resource ID** (same as Target Step 0).
2. **Historical projects** — the user's last 180 days of timecards, frequency-ranked:
   ```soql
   SELECT pse__Project__r.Name, pse__Milestone__r.Name, pse__Start_Date__c
   FROM pse__Timecard__c
   WHERE pse__Timecard_Header__r.pse__Resource__c = '<resource_id>'
     AND pse__Start_Date__c >= <180 days ago>
   ```
   (Respect the caching quirk in §11 — vary field lists between consecutive SELECTs.)
3. **Assigned projects** — staffed but perhaps not yet billed:
   ```soql
   SELECT pse__Project__r.Name FROM pse__Assignment__c
   WHERE pse__Resource__c = '<resource_id>' AND pse__Closed_for_Time_Entry__c = FALSE
   ```
   If the object or fields differ in the org, describe once and adapt; if inaccessible, skip gracefully and note it.
4. **Extract work-item keys from project names:** regex the config `work_item_pattern` against every project Name returned. Each match auto-generates an epic → Work entry row for Section 1. Where the org convention embeds keys in project names, the epic cache builds itself. **This convention is team-specific — do not assume it holds.**
5. **Guided association interview (when extraction is thin):** if step 4 resolved keys for fewer than half of the user's frequently used projects, the pairing must be discovered, not hoped for. Fetch the user's active work groupings from the enabled tracker's reference procedure (e.g., the jira adapter's active-epics list). Then interview via **AskUserQuestion**, batched up to 4, most-billed projects first: "Which epic does [project] correspond to?" with candidates pre-ranked by token overlap (same Jaccard logic as §9 tiebreaker b), plus always "Not epic work — it's a category (maintenance/admin/training)" and "Skip". Confirmed pairs are written as **user-verified** (outranks seeded-unverified). Stop after the frequent projects; the long tail resolves at runtime.
6. **Seed non-epic structure:** distinct non-epic projects + milestones observed (e.g., Maint Planned, NonProj, Training, PTO) populate the milestone reference and activity-type sections; the most frequent non-epic pair becomes the suggested ceremonies/chat default and padding-fill candidate — presented to the user as suggestions, never silently set.
7. Report what was seeded: N key-extracted rows, N user-verified associations, N non-epic entries, and anything ambiguous left out.

## 10. Target Procedure: Writing Timecards

**Step 0 — Identify the user:** `getCurrentUser` → `user_id`, then:

```soql
SELECT Id, Name FROM Contact WHERE pse__Salesforce_User__c = '<user_id>'
```

The Contact Id is the **Resource ID** for all timecard operations. Store for the conversation.

**Object model:** `pse__Timecard_Header__c` (one project/milestone per week) auto-generates one `pse__Timecard__c` Split holding daily hours. One UI row = one Header + one Split. **Weeks run Sunday–Saturday; `pse__Start_Date__c` is always the Sunday.**

**Read existing week:**

```soql
SELECT Id, Name, pse__Project__r.Name, pse__Milestone__r.Name, pse__Total_Hours__c,
       pse__Status__c, pse__Sunday_Hours__c, pse__Monday_Hours__c, pse__Tuesday_Hours__c,
       pse__Wednesday_Hours__c, pse__Thursday_Hours__c, pse__Friday_Hours__c,
       pse__Saturday_Hours__c, pse__Timecard_Header__c
FROM pse__Timecard__c
WHERE pse__Timecard_Header__r.pse__Resource__c = '<resource_id>'
  AND pse__Start_Date__c = <sunday>
```

**Create a new line item (two steps, in order):**

1. Create the Header: `pse__Resource__c`, `pse__Project__c`, `pse__Milestone__c`, `pse__Start_Date__c` (Sunday), `pse__End_Date__c` (Saturday), `pse__Billable__c` (false unless explicitly billable — validation errors otherwise), and `pse__Status__c: "Saved"` (**mandatory** — null status renders read-only in the UI).
2. Query for the auto-created Split by `pse__Timecard_Header__c = '<new_header_id>'`. **NEVER create a Split manually** — PSA generates it with linked transaction records; manual Splits duplicate and desync the UI.

**Write hours (dual-write required):** update the Split's day fields (`pse__Monday_Hours__c` … `pse__Sunday_Hours__c`), then update the **Header** with the same day fields — the Header update triggers PSA's rollup recalculation. Split-only writes leave totals at zero. Only include days being changed. Hours in 0.25 increments.

**Hard rules** (in addition to the skill's Phase 5 rules): save only, never submit — Submit triggers approval workflows the user must initiate in the UI. Show the create/update summary (project, milestone, days, hours) and get explicit confirmation before any write. Disclose evidence-backed vs. added hours when overrides/padding exist.

## 11. Known Quirks

- **MCP query caching (critical):** the connector's cache key appears to depend on the SELECT field list/order, not the WHERE clause. Two row-returning SELECTs with identical field lists can return the same (wrong) record even with different filters — across calls and within one parallel batch. `COUNT()` queries are immune. For any row-returning SELECT where the wrong row matters (e.g., finding a Split right after creating its Header): include the filtering foreign key in the SELECT list and verify the echoed value matches the filter; vary the field list/order from the immediately preceding query; never batch row-returning SELECTs with identical field lists in parallel. Verify every result before writing to a returned ID.
- Field names verified in one production org: `pse__Proj__c.Name/Id`, `pse__Timecard__c.pse__Project__r.Name`, `pse__Milestone__c.pse__Project__c/Name`. On field errors, describe `pse__Proj__c` to confirm org-specific names.
