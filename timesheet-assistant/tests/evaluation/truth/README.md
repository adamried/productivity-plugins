# Answer keys

One adjudicated truth set per scored week, named for the run directory it
grades: `truth/<run-name>.json` scores `runs/<run-name>/`.

The run directories are gitignored — they hold real evidence collected from live
work accounts. **The keys themselves are gitignored too** (`truth/*.json`), for
the same reason: a key is a real person's billable week against real internal
project codes. This file is the only tracked thing in the directory. See
[`PUBLICATION.md`](../../../../PUBLICATION.md) for why, and for how to hand a
key to someone else.

Because a key never enters git, it is free to carry exactly what scoring needs
and nothing more: dates, billing project names, and hours. No meeting titles, no
attendee names, no message text, no file paths.

## Schema

```json
{
  "schema_version": 1,
  "period": {
    "start": "2026-09-07",
    "end": "2026-09-11",
    "timezone": "America/Los_Angeles"
  },
  "entries": [
    { "date": "2026-09-07", "project": "Contoso - CAP - CTS-10042 - Payment Methods Management", "hours": 0.5 }
  ],
  "provenance": {
    "adjudicated_by": "Adam Riedthaler",
    "adjudicated_on": "2026-09-18",
    "method": "structured review of the collected evidence"
  }
}
```

- `period` must match the candidate period. Only the truth set carries a
  `timezone`; candidates emit `{start, end}` (see `lint_candidate.py`).
- `entries[].project` is the billing project **name**, matching
  `evidence.json → billing_projects[].name` exactly. Scoring is string-equality
  on that name, so a renamed project needs the key updated with it. The name
  above is synthetic — `Contoso` is a reserved fictional company. Keep it that
  way: this file is tracked, so a real project string pasted in here is a real
  project string in git history forever.
- Two entries on the same date and project sum into one cell. Splitting or
  merging rows does not change the score.
- Hours are the **rounded, billable** numbers — what would actually be
  submitted. Do not record pre-rounding minutes.
- Days with no billable work are simply absent. There is no zero-fill here; a
  candidate that bills a genuinely empty day earns false-positive hours.

`provenance` is not scored. It records who adjudicated the key and how, so a
later disagreement about a number has somewhere to start.

## The fields above are the whole schema

`score.py` rejects a key carrying anything else — at the top level, in `period`,
in an entry, or in `provenance`. The allowlist is enforced by the scorer rather
than described here, because a rule that only exists in a README is a rule that
erodes.

There was a `provenance.notes` array. It is gone deliberately: unscored free
text sitting next to sensitive data is exactly where meeting titles and attendee
names end up six weeks from now, and "keep it to adjudication reasoning" is not
a constraint anything checks. Adjudication reasoning that is worth keeping
belongs in the issue thread that produced the key, which is where the
disagreement will be argued anyway.

## Adding a key

1. Read the run's `evidence.json` and draft an allocation.
2. Get the person whose week it was to correct the draft — the evidence cannot
   tell you what was billable, only what left a trace.
3. Write the key, then `python3 score_runs.py --run-dir … --truth … --policy policy.json`.
