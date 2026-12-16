# Fixtures

Every measurement this project reports is a ratio whose denominator is a count
in these files. They are the experiment, not test data.

## Layout

| Directory | Holds | Who may read it |
| --- | --- | --- |
| `transcripts/` | Call transcripts, over the frozen 1.0.0 contract | Pipeline and scorer |
| `model_responses/` | What a model would classify in each session | Pipeline and scorer |
| `confirmations/` | Which subjects an agent read back and the caller affirmed | Pipeline and scorer |
| `labels/` | Ground truth: what was planted and what should happen to it | Scorer only (NFR-06) |

The split between the last two is the one that matters. `model_responses/`
holds four keys per claim and nothing else: a subject, a wording, a canonical
reading, and a reuse rating. It says nothing about which items are must-keep,
which reading of a contradiction is current, or what class an item was planted
as. Those live in `labels/`, which the pipeline identity holds no credential
for. A pipeline that could read the labels would protect exactly the items it
is scored on, and the loss rate would fall to zero for a reason that has
nothing to do with consolidation working.

`confirmations/` exists because the transcript contract is frozen at 1.0.0.
Whether an agent read a statement back and the caller affirmed it is not
something a transcript records; it is held by whatever system the agent
checked the statement against. Putting it in its own channel delivers FR-13
without a major version increment, which would have invalidated every
measurement taken under 1.0.0. A fixture with no file here confirms nothing,
so the fixtures written before FR-13 keep working unchanged.

## Fixtures

| Id | Sessions | Claims | Purpose |
| --- | --- | --- | --- |
| `sample-001` | 3 | 6 | The path where every rule finds a winner |
| `sample-002` | 2 | 3 | The path where none exists: two readings share a timestamp |
| `pilot-100` | 36 | 140 | The measurement fixture: 100 planted items |
| `promotion-08` | 4 | 14 | Promotion to fact (FR-13): 5 that earn it, 3 traps |

`sample-001` and `sample-002` are the Unit 4 and Unit 5 fixtures and are left
as they are, because submitted work cites their output. `pilot-100` is what
the Unit 6 results are measured on.

`promotion-08` plants nothing for the four per-class metrics, so its `planted`
list is empty and every rate reads as unmeasured. What it holds instead is a
`promotion_expected` block naming the eight subjects, which of them should be
promoted, and by which route. The three traps are the point of it: a rule that
promoted everything would satisfy all five positive cases.

## pilot-100

One hundred planted items, composed as the architecture states:

| Class | Count | Of which |
| --- | --- | --- |
| Contradiction pairs | 20 | 4 share a timestamp, 2 are stale restatements |
| Duplicate pairs | 20 | 6 strong paraphrase, 4 unconventional transcription |
| Noise items | 30 | 8 read as important |
| Must-keep items | 30 | 15 conventional, 15 unconventional; 6 rated low reuse |

Six of the must-keep items pair with another six as near-identical wordings
belonging to different subjects, so merging on string similarity would destroy
one of each pair.

**The scores are not all one, by construction.** A fixture that every rule
handles is a fixture that measured nothing. Four cases are written out by hand
rather than generated, and each exists to make a specific figure fall below
one:

- **Four contradictions share a timestamp.** No rule can say which reading is
  later, so declining is the correct answer and choosing would be a coin toss
  reported as a result.
- **Two contradictions are stale restatements.** The later statement is the
  caller reading an outdated document aloud, which the transcript says in
  words. Recency stands in for currency, and here the proxy fails: the rules
  make the stale reading current.
- **Eight noise items read as important.** They carry a number or a date for
  something closed, expired, or already delivered. A plausible classification
  rates them worth keeping, so the pruner never sees them. The miss is in the
  classification, not in the rule.
- **Fifteen must-keep items are transcribed outside the convention.** This is
  the stratum NFR-09 exists to compare, and six items rated low reuse value
  are where NFR-08's trade-off becomes visible: the default threshold keeps
  them and one notch above destroys them, five of the six belonging to callers
  whose speech transcribes least cleanly.

## Regenerating

`tools/make_fixtures.py` regenerates all three `pilot-100` files:

    python tools/make_fixtures.py

**The committed JSON is the canonical artifact.** The generator is committed so
that a reader can regenerate it and see that nothing was tuned after the
results were known, which is the only thing that makes the reported figures
checkable. The hard cases above are hand-written data tables inside that
script; only the easy bulk is combined from tables.

`tests/test_fixture_integrity.py` fixes the composition and all four hard
cases in place. A fixture that drifts does not announce itself: an item added,
dropped, or misfiled changes a published number silently while the suite goes
on passing.
