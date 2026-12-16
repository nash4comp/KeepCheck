# Tests

Implementation began in Unit 4. The order below is deliberate: the first test
guards the design decision that everything else depends on.

Run the suite from the repository root with `pytest`. It needs no API key and
makes no network call, because it exercises only the deterministic part of the
pipeline. That is what makes it safe to run on every push; see the note on the
split below.

## Checks

| Test                                        | Guards                                                                    | Requirement   | Status      |
| ------------------------------------------- | ------------------------------------------------------------------------- | ------------- | ----------- |
| `test_original_store_immutable`             | The original store is byte-identical before and after a consolidation run | NFR-03, FR-06 | Done        |
| `test_pipeline_cannot_read_labels`          | The pipeline identity fails when it attempts to open `fixtures/labels/`   | NFR-06        | Done        |
| `test_deletion_leaves_tombstone`            | No item disappears without a tombstone record                             | FR-06, NFR-04 | Done        |
| `test_provenance_is_required_on_every_item` | Every stored item carries its source session and trust level              | FR-07         | Done        |
| `test_run_aborts_on_budget_breach`          | A run exceeding its token or iteration ceiling stops                      | FR-12         | Not started |
| `test_scorer_fails_run_on_must_keep_loss`   | Losing a must-keep item fails the run rather than lowering a score        | FR-08         | Not started |

The two remaining checks need the orchestrator (M1) and the scorer (M8), which
arrive with pipeline implementation and first measurement.

## Why immutability is tested first

The whole safety argument rests on consolidation touching only a copy. If that
is ever violated, a bad run becomes unrecoverable and the project loses the one
property that makes the experiment safe to repeat. The check is a hash comparison
of the original store taken before and after each run, and it runs on every
execution rather than only in the test suite.

## Why label isolation is a test, not a convention

A convention can be broken by a later refactor without anyone noticing. A failing
test makes the breach visible at the moment it is introduced. If the pipeline
could read which items are marked must-keep, it would protect exactly those items
and the reported loss rate would approach zero for the wrong reason.

The test asserts that the label file exists before expecting the refusal.
Without that assertion it would also pass with the labels absent, which would
prove nothing about access separation.

## What this suite deliberately leaves out

The extractor, consolidator and pruner (M4 to M6) call a model. Their output is
not deterministic and each call is billed, so running them on every push would
drain the budget while producing unstable failures. Those stages belong to a
separately triggered run with a token ceiling, not to this suite.
