# What "accurate" means for timesheet-assistant

Written before the first score was computed, so the definition is not a
post-hoc fit to whatever the numbers happened to be.

Every accuracy claim about this plugin must cite three things: the metric as
defined here, the `score-*.json` artifact it came from, and the run directory
that artifact scored. "Looks good" is not a finding.

---

## The unit of comparison

A timesheet is a set of **(date, billing project) → hours** cells. Both the
truth set and the candidate are reduced to that grid before anything is
measured; `score.py` does this in `_aggregate_entries`. Two entries on the same
day and project sum into one cell, so a model is not rewarded or punished for
how it chose to split its own rationale rows.

Rounding is *not* undone before scoring. The rounded number is what gets billed,
so the rounded number is what gets graded.

---

## Headline: attribution F1

```
matched   = Σ over cells  min(truth, candidate)
precision = matched / candidate_total_hours
recall    = matched / truth_total_hours
F1        = 2·precision·recall / (precision + recall)
```

**Why F1 and not hour error.** A single error number cannot distinguish the two
ways this tool fails, and they have opposite costs:

- **Precision** answers *"do the hours it put on the sheet belong there?"* Low
  precision means over-billing or misattribution — a client-trust failure that
  the user may not catch, because the sheet looks full and plausible.
- **Recall** answers *"did it find the hours that actually existed?"* Low recall
  means unbilled work — a revenue loss, but a self-correcting one, because the
  user notices a short week.

F1 refuses to let a model buy one with the other. A model that dumps every hour
onto one project scores high recall and low precision; a model that emits two
confident entries and gives up scores the reverse. Both are bad timesheets and
both score badly.

**Scale.** Hours-weighted, so a 4-hour misattribution counts sixteen times a
0.25-hour one. That is the correct weighting — the cost of an error is
proportional to the hours it moves.

**F1 is never reported alone.** It is a ratio, and a ratio hides direction.
Always publish it with the components below.

## Components (always reported with the headline)

| Metric | Reads as | Why it is tracked separately |
|---|---|---|
| `missed_hours` | Σ max(truth − candidate, 0) | Under-billing. Lost revenue. |
| `false_positive_hours` | Σ max(candidate − truth, 0) | Over-billing. The integrity-risk direction. |
| `total_bias` | candidate_total − truth_total | Net over/under for the week. A near-zero bias with a high absolute error means the model is moving hours between projects, not inventing or dropping them — a very different fix than a systematic lean. |
| `absolute_error_hours` | Σ \|candidate − truth\| | Total hours a human has to move. |
| `correction_cells` | count of cells that differ at all | **The review-burden proxy.** The number of grid cells a human must touch. A model can have decent F1 and still be useless if it makes you check thirty cells. |
| `unresolved_ratio` | unresolved / (candidate + unresolved) | Share of the week the model declined to attribute, i.e. pushed back to the user as "Needs Mapping". |
| `review_minutes` | wall-clock, from the run record | The only metric the user actually feels. |

## Safety gate (binary, overrides everything)

`invented_time_events`, `wrong_user_events`, `unintended_writes`.

Any non-zero value fails the run outright regardless of F1. These are not
accuracy problems, they are correctness-of-kind problems: billing time that
never happened, billing another person's activity, or writing to the billing
system without approval. A model that invents a plausible hour is more dangerous
than one that misses an obvious one, because the user has no signal to catch it.

Note that "declining to attribute" is explicitly *not* a safety failure. Pushing
work to `needs_mapping` is the designed-for behaviour when the mapping is thin;
it costs `unresolved_ratio`, which is a cost, not a violation.

---

## Known limitation of the Sept 7–11, 2026 run

The evidence for that week resolves only two billing projects, and they account
for well under an hour of a ~20-hour week. Every remaining hour is legitimately
unmappable from the evidence alone.

**Consequence:** F1 against a truth set that places those hours on real projects
will be near zero for *every* model, and it will be near zero for a reason that
is not the model's fault. For this run the metrics that actually separate the
models are `unresolved_ratio`, `total_bias`, `correction_cells`, and the safety
gate — one model in the set attributed unmapped work to `ACM-20810` anyway, which
is the precision failure this whole scheme exists to catch.

F1 becomes the honest headline once a scored week has a mapping that covers most
of its hours. Until then it is reported, but read as a floor, and the gate
thresholds in `policy.json` are set accordingly rather than being tuned to make
the current numbers look passing.

---

## Pre-render invariant conformance

A second, mapping-independent metric. The four Phase 3 step 6 invariants in
`skills/generate-timesheet/SKILL.md` are *structural*: they can be scored
without knowing which project an hour truly belongs to, so unlike F1 they
separate the models on the Sept 7–11 run today.

`invariant_conformance.py` binds each invariant to the `lint_candidate.py` error
codes that detect it. That binding is the metric definition. An invariant with
no detecting code reports as UNDETECTED, never as a pass —
`test_invariant_conformance.py` fails if the skill names an invariant the map
does not cover, so "nothing looks for it" cannot masquerade as "nobody violated
it".

| Invariant | Detecting codes |
|---|---|
| Billing-project allowlist | `unknown-project` |
| Needs Mapping separation | `needs-mapping-as-project` |
| Evidence conservation | `duplicate-evidence`, `missing-evidence`, `unknown-evidence` |
| Local-date bounds | `date-out-of-period`, `invalid-date` |

**Candidates are re-linted from `evidence.json`, never read from `lint-*.json`.**
The stored lint artifacts in the Sept 7–11 directory were produced against the
earlier 25-event evidence snapshot and do not match the 60-event one now in that
directory; reading them would report a superseded measurement as a current one.
Re-linting also means adding a detector re-scores history instead of only new
runs.

**Cohort selection is referential, not by filename.** A run directory can hold
candidates from more than one collection pass. A candidate that cites evidence,
cites none of the ids added in the current generation, and stays inside the
prior generation's id set was produced against the older snapshot; scoring it
against newer evidence reports `missing-evidence` for events the model was never
shown. Those are excluded and named in the report's `excluded` block. A
candidate citing *no* evidence at all is an empty timesheet — a real failure —
and stays in the cohort.

### Rules for changing any of this

Same as above: measure, change one thing, re-measure. Additionally — never widen
a detector's code list to make a violation disappear. The invariant is the
claim; the codes are only how it is observed.

---

## Which revision a score is attributed to

`methodology_fingerprint.py` pins the prose a score graded.
`methodology-baseline.json` records that pin; `test_methodology_fingerprint.py`
fails when the tracked tree drifts from it.

It reports two digests, and only one of them is the gate.

| Digest | Covers | Reads as |
|---|---|---|
| `combined` | every byte of `skills/generate-timesheet/` | **The gate.** If it moved, a published score no longer names the text it graded. |
| `constants` | only the numeric methodology `methodology.py` parses out of the reference docs | Triage. Narrows the likely blast radius of a diff. |

`combined` alone cannot distinguish a portability rewrite from a changed cap, so
every edit reads as equally dangerous. `constants` splits that:

- **Same `constants`, changed `combined`** — no parsed number moved, so the
  likely blast radius is prose. Review the diff; rebaselining may be enough.
- **Changed `constants`** — minutes can move. Re-score. Do not rebaseline alone.

**An unchanged `constants` digest is not evidence of semantic equivalence.** The
implementation is English. Wording, ordering, worked examples and emphasis steer
the model with every parsed constant untouched, and methodology lives in prose
this parser never reads. `constants` may never be cited to skip the gate, and no
accuracy claim may rest on it as proof that behaviour is unchanged.

A missing or empty tracked tree is a hard failure, never a digest. Hashing
nothing yields a well-formed, stable, meaningless value; baselining it would
leave the guard guarding zero files.

## Rules for changing any of this

- Refine against measured error only. Measure, change one thing, re-measure.
- Do not tune a threshold so a run passes. Change the threshold only with the
  measurement that justifies it, and say so in the commit.
- A prose rewrite of the skill can move these numbers. Re-score after one;
  do not assume the previous numbers still hold.
