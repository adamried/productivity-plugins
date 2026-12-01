# Adapter Specification

An adapter is one markdown file that teaches the generate-timesheet skill how to use one connector as a timesheet source or billing target. Shipped adapters live in `references/adapters/`; user-defined adapters live in the user's `timesheet-config/adapters/` and follow the same format. A user adapter with the same name as a shipped one overrides it — that is how installed (read-only) plugins get org-patched. Every adapter has these sections, in order:

---

## 1. Metadata (required)

```yaml
adapter: <kebab-case-name>
roles: [activity | reference | target]   # one or more
tier: <1-5>                               # required if role includes activity; see baselines.md
identity_keys: [<config keys this adapter reads from identities:>]
settings_keys: [<config keys this adapter reads from its sources entry>]
provenance:                               # required for custom adapters; makes drift auditable
  created_by: <person>
  created: <YYYY-MM-DD>
  generated_with: <model/tool used to draft it>
  based_on: <plugin version, or "imported from <person>" if adopted from a teammate>
```

Roles:
- **activity** — evidence of the user's billable work. Fetched in Phase 2.
- **reference** — read-only lookups (mapping pages, epic hierarchies). Never produces events.
- **target** — the billing system written to in Phase 5. Usually also defines a live project lookup.

A connector may hold multiple roles, declared separately, so "I read data from here" is never confused with "the user worked here."

## 2. Tool Binding (required)

A capability table mapping each operation the adapter needs to known tool-name variants. MCP servers for the same product expose different tool names; list every variant observed.

| Capability | Known tool-name variants | Required? |
|------------|--------------------------|-----------|
| search issues | `searchJiraIssuesUsingJql`, `jira_search` | yes |

At runtime the skill binds each capability to the first available variant. If a **required** capability has no available variant, the source is reported unavailable and skipped with a note — never silently, never substituted.

Bindings are not limited to MCP tools. A capability may bind to a **CLI command via Bash** (declare the command and its availability check, e.g., `gh auth status`) or to **local files** (declare the path and what may be read). MCP vs. CLI vs. local file is a binding decision inside ONE adapter — never a reason for a second adapter for the same product.

## 3. Availability Probe (required for activity role)

One lightweight call that confirms the connector works and the identity resolves (e.g., a self-search over the last day). On failure: skip source, note in output.

## 4. Fetch Procedure (activity role)

Exact queries/calls to retrieve the user's activity for a date range, including pagination, identity filtering, and exclusion rules (bots, system messages, automated mail, reaction-only interactions).

## 5. Event Extraction (activity role)

How raw results become events: `{timestamp, workKey, baselineMinutes, source, detail}`. Include the baseline table (built from a template in `baselines.md`), per-event/action caps, and how the adapter resolves each event's `workKey` (its source-native grouping: epic, space, channel, meeting).

## 6. Clustering Parameters (activity role)

- cluster gap (default 30 min) and wrap-up buffer (default 30 min), or
- a custom session-duration formula (required for chat-tier sources) and per-session cap.

## 7. Attribution Rules (activity role)

Ordered resolution ladder from session → billing project, ending in "flag for review" — never in a guess. Reference the user's mapping file for org-specific tables (keywords, counterpart associations, default projects). Adapters hold logic; mappings hold data.

## 8. Source-Specific Multipliers and Confidence (activity role)

Multiplier table (conditions × factors) and confidence rows that extend methodology §4. Omit if defaults suffice.

## 9. Reference Procedures (reference role)

Lookups this adapter offers other phases (e.g., fetch live billing mapping, resolve work-item hierarchy). Inputs, calls, outputs, caching guidance.

## 10. Target Procedures (target role)

- **Live project lookup:** resolve an unmapped workKey to a billing project (search strategy, tiebreakers, caching, when to offer writing the result back to the user's mapping file — always ask first).
- **Write procedure:** exact object model and call sequence to save hours. Must honor the skill's hard rules: summary + explicit confirmation before writing, evidence-vs-added disclosure when overrides exist, save-only (never submit), report results.

## 11. Known Quirks

Connector-specific pitfalls (API caching bugs, field-name variations, rate limits) and their workarounds.

---

# Writing a New Adapter

0. **Check for an existing team adapter first.** Ask the plugin maintainer or teammates whether one exists for this product. Two independently generated adapters for the same product WILL drift — different baselines, tiers, and attribution silently break cross-user comparability. Import an existing adapter verbatim rather than generating a parallel one.
1. Copy this section order into `timesheet-config/adapters/<name>.md`.
2. Pick roles and tier honestly — chat-like evidence is tier 5 even if the product is fancy.
3. Build the baseline table from the closest template in `baselines.md`. Templates exist precisely to keep independently written adapters convergent: deviate from template numbers only with a stated reason.
4. Interview the user for org-specific attribution data and put it in their mapping file, not the adapter.
5. Probe the real connector once and record actual tool names and response shapes in Tool Binding.
6. Fill in the `provenance` block.
7. Add the source to `config.yaml` via the add-source skill.
8. **Share it back.** Once verified against real data, send the adapter to the plugin maintainer for inclusion in the next plugin release. Local copies are for iteration; the plugin is the team's sync point.
