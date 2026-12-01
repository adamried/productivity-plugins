# Publication policy

This repo is **distribution-shaped**. `.claude-plugin/marketplace.json` names an
owner, a version and a published plugin entry — it exists so other people can
install from it. Whether it is private or public is a setting, not a
property. Git history is permanent: anything client-identifying that lands in a
commit is still there the day the repo flips public, whether or not the file
survives to that day.

So the rule is not "clean it up before we publish." The rule is **it never goes
in**, because the only reliable scrub is the one that was never needed.

---

## What must never be committed

| Class | Where it shows up | Rule |
|---|---|---|
| Collected evidence | `timesheet-assistant/tests/evaluation/runs/` | Gitignored. Real calendar, chat, commit and ticket activity from live work accounts. |
| Answer keys | `timesheet-assistant/tests/evaluation/truth/*.json` | Gitignored. A real person's billable week against real internal project codes. |
| Stray config notes | `timesheet-assistant/docs/CE - *.md` | Gitignored. These name a client in the *filename*. |
| Client names | anywhere in a tracked file | Use a synthetic example. See below. |
| Real internal project strings | anywhere in a tracked file | Use a synthetic example. See below. |

Everything in that table is enforced by `.gitignore` plus
`scripts/check_publication.py`. Neither is a substitute for noticing.

## Synthetic examples

Documentation legitimately needs to show what a project string looks like — the
whole key-in-name convention is unreadable without one. Use a reserved fictional
company, not a real client:

```
Acme - CAP - ACM-1042 - Checkout Redesign
Contoso - CAP - CTS-10042 - Payment Methods Management
```

`Acme` and `Contoso` are both conventionally fictional and will not be mistaken
for a real account by a reader or by a future contributor copying the pattern
forward. Keep the *shape* real — client, account code, work-item key, workstream
— because the shape is the thing being documented. The identity is not.

---

## The three decisions behind this file

Recorded here so they are not re-litigated from scratch.

### Tier 1 — convention examples: **genericized**

Four tracked files named a real client purely to illustrate the key-in-name
convention (`CHANGELOG.md`, two adapter references, `timesheet-setup/SKILL.md`).
This was defensible — it revealed who the author bills and nothing more — and the
alternative of leaving it was on the table.

Genericized anyway, for two reasons that only apply because this repo ships:

1. These lines are **installed documentation**. They are read by strangers on
   their machines. A real client name there is gratuitous in a way it would not
   be in a private notes file.
2. The naming added no instructional value. Every one of those sentences is
   making the point *"this convention is team-specific — do not assume it
   holds."* A concrete synthetic string demonstrates the convention better than
   a company name does, because the reader can see the pattern they need to
   match.

### Tier 2 — the schema example in `truth/README.md`: **replaced**

That one was different in kind: a live internal project string — client,
account code, work-item key, workstream — presented as a schema example. Not an
illustration, a real record, in the file that teaches the next person how to
write a key. Replaced with a `Contoso` equivalent of the same shape, plus a
standing note in that file about why.

### Tier 3 — answer keys: **gitignored, not tracked**

The keys are the largest publication risk in the repo: per-day billable hours
against internal project codes for a real week of a real person's work.

Three dispositions were available — publish from rewritten history, gitignore
the keys, or pseudonymize with a resolved mapping. **Gitignore.** The reasoning:

- **Tracking the key buys nothing operationally.** `score_runs.py` takes
  `--truth <path>` as an explicit argument, so it scores a key from anywhere on
  disk. And the key grades a run directory under `runs/`, which is *already*
  gitignored — so a fresh clone could never have run the gate regardless. A
  tracked key would have been a permanent record of a real billable week,
  grading evidence that is not there.
- **Publishing from rewritten history fails the actual goal.** It makes every
  release depend on somebody remembering to run `filter-repo` correctly, which
  is a manual data review before every cut. The point of this file is that
  there is no such review.
- **Pseudonymization is the expensive option and buys the least.** Scoring is
  string-equality on the project name, so a pseudonymized key does not compare
  against candidate output without a mapping layer — new code, on the scoring
  path, to protect a file that does not need to be in git at all.

This decision was taken **before any key was committed**, so there is no history
to rewrite. Keep it that way; the cost of reversing it rises the moment a key
lands.

#### Consequence: handing a key to someone else

A key is now a local artifact, so it does not arrive with a clone. To give
someone a scored week, send the key and the run directory together, out of band,
with the same care as any other billing data. The receiving side drops them at:

```
timesheet-assistant/tests/evaluation/truth/<run-name>.json
timesheet-assistant/tests/evaluation/runs/<run-name>/
```

and scores as normal. Nothing else changes.

This means **the scoring gate cannot run in CI from a clean checkout**, and that
is intended. Accuracy numbers are published as `score-*.json` artifacts citing
the run they scored (see `tests/evaluation/METRICS.md`), not regenerated by a
build.

---

## Before publishing

Run the check from the repo root:

```
python3 scripts/check_publication.py
```

It fails if a private-data path is tracked, and — if you have a local denylist
configured — if a tracked file mentions something on it. Copy
`scripts/publication-denylist.txt.example` to
`scripts/publication-denylist.txt` and fill it in; **that file is gitignored on
purpose**, because a tracked list of the things you are trying to keep out of
the repo would defeat the entire exercise.

The denylist takes two kinds of entry, because the two kinds of private data
hide differently:

| Entry | Matches |
|---|---|
| a bare line, e.g. `Acme Corporation` | that text anywhere in a tracked file, case-insensitively |
| `work-item-prefix: ACME` | `ACME-<digits>` as a whole token, case-insensitively |

A client name is a word, so a substring match finds it. An internal work-item
code is a *family* — the codes differ but share a prefix — and no substring
catches the family. A bare two-letter prefix entry would flag every unrelated
word containing those letters; a generic `[A-Z]+-\d+` ticket regex would flag
the synthetic `ACM-1042` and `CTS-10042` examples this very document is required
to show, so the check could not pass its own policy file. Declaring the prefix
and matching the code *shape* catches the family and nothing else.

Only the prefix goes in the local file, so no real code is ever committed.
Failures name the offending file and the denylist **entry number** — never the
matched text, and never the configured pattern — because this output gets pasted
into tickets and chat. A malformed `work-item-prefix:` line is a hard error
(exit 2), not a silently-ignored one: a typo that fell through to a substring
name would leave you believing a screen was running when it was not.

`scripts/test_check_publication.py` covers all of this in throwaway git repos,
so the checker's own tests never depend on the state of this repo:

```
python3 scripts/test_check_publication.py
```

Neither check is a substitute for reading your own diff. They catch the
mistakes that have already been made once.
