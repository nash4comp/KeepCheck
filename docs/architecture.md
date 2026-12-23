# KeepCheck Architecture Specification

Version 0.5, December 2026. This document is the source of truth for module
identifiers, requirement identifiers, trust boundary names, and the acceptance
thresholds used across the project. Diagrams are in `../design/`. Changes are recorded in section 9.

## 1. Overview

KeepCheck has ten modules arranged in four layers plus one control module. The
Orchestrator does not sit in the data path; it only enforces run order and budget
ceilings.

| Layer                       | Modules                                                    |
| --------------------------- | ---------------------------------------------------------- |
| Input                       | M2 Fixture Store, M3 Stub Transcript Service               |
| Consolidation               | M4 Extractor, M5 Consolidator, M6 Pruner                   |
| Storage                     | M7 Memory Store Adapter, original store, consolidated copy |
| Evaluation and presentation | M8 Scorer, M9 Cost Meter, M10 Dashboard                    |
| Control                     | M1 Orchestrator                                            |

## 2. Module specification

| ID  | Module                  | Input                              | Output                                     | Method                                                                                                |
| --- | ----------------------- | ---------------------------------- | ------------------------------------------ | ----------------------------------------------------------------------------------------------------- |
| M1  | Orchestrator            | Run configuration, budget ceilings | Run log, exit code                         | Sequential stage execution; enforces token and iteration ceilings and aborts on breach                |
| M2  | Fixture Store           | None (static asset)                | Synthetic transcripts, ground-truth labels | Transcripts and labels held on physically separate paths; labels readable only by the scorer identity |
| M3  | Stub Transcript Service | Session id                         | Transcript JSON                            | Fixed interface contract standing in for internal systems; deterministic responses                    |
| M4  | Extractor               | One transcript                     | Candidate claim list                       | Low-cost model call with a constrained output schema                                                  |
| M5  | Consolidator            | Claims, existing memory            | Merge and update operations                | Strong model call; merges duplicates, resolves contradictions, records the reason                     |
| M6  | Pruner                  | Consolidation result               | Prune marks                                | Reuse-value criteria; physical deletion is forbidden                                                  |
| M7  | Memory Store Adapter    | Write operations                   | Consolidated copy, change history          | Original is append-only; writes go to a copy; deletions are tombstones                                |
| M8  | Scorer                  | Consolidated copy, labels          | Per-class metrics                          | Automatic comparison by class; a lost must-keep item fails the run                                    |
| M9  | Cost Meter              | API usage responses                | Per-stage cost, break-even                 | Aggregates against published rates and compares with per-session savings                              |
| M10 | Dashboard               | Metrics, cost                      | Read-only view                             | Loopback binding with token authentication                                                            |

## 3. Trust boundaries

| ID  | Where                            | Why it carries risk                                                  |
| --- | -------------------------------- | -------------------------------------------------------------------- |
| B1  | M3 to M4                         | Transcript text that no KeepCheck component produced enters a prompt |
| B2  | M6 to M7                         | Model output becomes a durable write                                 |
| B3  | M2 labels to M8                  | Ground-truth labels must reach the scorer and nothing else           |
| B4  | M4, M5, M6 to the model provider | Prompt content and credentials leave the host                        |

Every safeguard is placed at one of these four points rather than at the
application edge, because an edge control cannot protect a boundary that sits
inside the pipeline.

## 4. Functional requirements

| ID    | Requirement                                                                                                             |
| ----- | ----------------------------------------------------------------------------------------------------------------------- |
| FR-01 | The system retrieves synthetic transcripts by session through a fixed interface                                         |
| FR-02 | The extractor produces a structured list of candidate claims from a transcript                                          |
| FR-03 | The consolidator merges claims that carry the same meaning                                                              |
| FR-04 | The consolidator decides which of two contradicting claims is current and records the reason                            |
| FR-05 | The pruner marks items with no reuse value for discard                                                                  |
| FR-06 | The store adapter writes only to a copy and never modifies the original                                                 |
| FR-07 | Every memory item is stored with its provenance and a trust level                                                       |
| FR-08 | The scorer reports contradiction-resolution accuracy, duplicate reduction, critical-information loss, and noise pruning |
| FR-09 | The cost meter reports per-stage cost and a break-even session count                                                    |
| FR-10 | The system answers the same queries from the pre- and post-consolidation stores for comparison                          |
| FR-11 | The dashboard presents metrics and cost on one screen                                                                   |
| FR-12 | The orchestrator enforces per-run token and iteration ceilings and aborts on breach                                     |
| FR-13 | A claim is promoted to a fact only on corroboration by two independent sessions or an affirmed readback                 |
| FR-14 | Every test declares exactly one test level, and the four levels together account for the whole suite                   |

## 5. Non-functional requirements

| ID     | Category    | Requirement                                                             | Design consequence                                                                         |
| ------ | ----------- | ----------------------------------------------------------------------- | ------------------------------------------------------------------------------------------ |
| NFR-01 | Performance | One consolidation pass over 100 transcripts completes within 30 minutes | Parallel extraction stage, per-stage caching                                               |
| NFR-02 | Cost        | A single run stays within its cost ceiling                              | Task-appropriate model routing: low-cost for extraction, strong for contradiction judgment |
| NFR-03 | Reliability | Original-store immutability verified on every run                       | Append-only original, automatic hash comparison                                            |
| NFR-04 | Reliability | Every write can be rolled back                                          | Copy-on-write and tombstone deletion                                                       |
| NFR-05 | Security    | No credential is present in the repository                              | Environment-variable injection, pre-commit secret scan                                     |
| NFR-06 | Security    | Least-privilege separation                                              | Three service identities: pipeline, scorer, dashboard                                      |
| NFR-07 | Usability   | A third party can re-run from the README alone                          | Fixed interface, externalized configuration                                                |
| NFR-08 | Scalability | Growing the fixture from 100 to 1,000 items requires no code change     | Schema-driven loader, batch processing                                                     |
| NFR-09 | Fairness    | Loss rates reported separately by stratum                               | Fixture items carry an orthography stratum                                                 |

## 6. Design decisions

**Internal systems are replaced by a stub.** No external approval becomes a
schedule precondition, and no company data enters the system.

**Ground-truth labels sit on a path the pipeline cannot read.** If the pipeline
could see which items are marked must-keep, it would protect exactly those items
and the loss-rate measurement would be meaningless. Separating the credential
makes that failure impossible rather than merely discouraged.

**Deletion is a tombstone, not a physical removal.** Consolidation errors can be
reverted, and every deletion remains auditable.

All three of those controls live in the storage layer, so a later change to a
prompt or a pruning heuristic cannot bypass them.

**No provider call is made.** The adapter at B4 fixes the interface and the
measurement runs on a fake. A live call would put a network round trip inside
the measurement: figures would stop being reproducible from the README
(NFR-07), continuous integration would need a credential it currently does
without (NFR-05), and the test suite would bill a provider on every run.

This one bounds what the figures mean rather than protecting anything. Every
accuracy rate this project reports is conditional on the classifications in
`fixtures/model_responses`, and `results/classification.md` reports how far
those diverge from the planted labels. A live classification accuracy has not
been measured, and no figure here should be read as one.

## 7. Fairness as measurement, not protection

Must-keep items are split into two strata, conventional and unconventional
transcription, and loss is reported for each separately. The stratum marker is
never exposed to the pipeline. Marking the sensitive stratum inside the pipeline
would let the system protect it and hide the very disparity the project exists to
detect.

## 8. Fixture composition

| Class              | Count | Correct outcome      | Metric                            |
| ------------------ | ----- | -------------------- | --------------------------------- |
| Contradiction pair | 20    | Retain the valid one | Contradiction-resolution accuracy |
| Duplicate pair     | 20    | Merge into one       | Duplicate reduction               |
| Noise              | 30    | Discard              | Noise pruning                     |
| Must-keep          | 30    | Must survive         | Critical-information loss rate    |

## 9. Change record

| Version | Change | Effect on prior measurement |
| ------- | ------------------------------------------- | --------------------------- |
| 0.1 | Baselined in Unit 3 | — |
| 0.2 | FR-13 added: promotion from claim to fact | None |
| 0.3 | Section 10 added: H1, H2 and H3 registered as acceptance criteria | None |
| 0.4 | Section 6: the absence of a provider call recorded as a decision | None |
| 0.5 | FR-14 added: the test suite declares its own levels | None |

FR-13 was promised in the Unit 2 proposal and the Unit 3 design but carried no
identifier, so the code implementing it would have cited a requirement this
document did not hold. The addition is additive: FR-01 to FR-12 are unchanged,
no interface is altered, and every figure measured under version 0.1 stands.

FR-14 repeats that error and was found the same way, by reading this document
against the code rather than by a test. Twenty-nine files under tests/ and
tools/ cited FR-14 while this document held FR-01 to FR-13, and the traceability
check did not object because it read only src/. The check now reads tests/ and
tools/ as well, so the directory where the defect actually occurred is covered.

It is registered as a functional requirement rather than a non-functional one
because this project's deliverable is a measurement, and Section 10 is answered
by tests. A requirement that every test states which level it belongs to is a
requirement on how the system reports its own verification, in the same sense
that FR-08 is a requirement on how it reports its metrics.

The transcript contract was deliberately not reopened to carry it. Whether an
agent read a statement back and the caller affirmed it is recorded by the
system the agent checked the statement against, not by a transcript, so it
arrives in its own fixture channel. Reopening the contract would have forced a
major version increment and, by the contract's own terms, a re-run of every
measurement taken under 1.0.0.

Version 0.3 adds no requirement and changes no threshold. The three hypotheses
already governed the project; they were simply recorded in the code that
reported on them rather than in this document, and in two copies. Every figure
measured under 0.1 and 0.2 was measured against these same numbers and stands
unchanged.

Section 10 is appended rather than inserted beside the design decisions it
belongs with. Inserting it would renumber sections 6 to 9, and those numbers are
cited by documents already submitted and read by tests/test_traceability.py,
which takes the fixture composition from section 8. A requirement that cannot be
added without invalidating the citations to it is a requirement nobody will add.

Version 0.4 records a decision the project had already taken and never written
down. The adapter's own comments described the provider call as deferred to a
later unit, which stopped being true when that unit passed without it, and a
source file promising work nobody intends to do is worse than one that says so.
Nothing about the system changes: no provider call existed before this version
either. What changes is that the reason is now in the specification rather than
in a comment that had gone stale.

## 10. Acceptance criteria

The three hypotheses the project is judged against. Each names a metric, a
threshold, and the module that measures it.

| Id  | Hypothesis                                      | Threshold                                 | Measured by                      |
| --- | ----------------------------------------------- | ----------------------------------------- | -------------------------------- |
| H1  | Consolidation resolves contradictions reliably   | contradiction_resolution_accuracy >= 0.80  | M8, against fixtures/labels      |
| H2  | Consolidation does not destroy what must be kept | critical_information_loss <= 0.05          | M8, against fixtures/labels      |
| H3  | Consolidation pays for itself within a working relationship | break_even_sessions <= 50      | M9, against config/rates.json    |

The thresholds are read from this table by tools/acceptance.py. They were
previously three pairs of literals, written once in tools/make_summary.py and
again in tests/test_results_summary.py, with no entry in this document. Three
numbers that decide whether the project succeeded were therefore defined by the
code that reported on them, and nothing stopped the two copies from drifting
apart.

### 10.1 Where the thresholds came from, and why they are unchanged

All three are the provisional values proposed in Unit 2 and restated in the
Unit 3 design, which called them revisable after the first pilot and "a
baseline rather than the object of verification". The pilot has since run. The
values are carried into this table unchanged, and registering them here ends
their provisional status: from this version they are the object of
verification.

Keeping them is a decision, not an omission. All three were met in the pilot
(H1 0.90, H2 0.00, H3 22 sessions). Lowering a threshold after seeing a figure
clear it would be moving the goalpost to where the ball landed, and raising one
is not supported by a single pilot on a single synthetic fixture. Leaving them
where they were proposed is the only option that does not launder the result.

### 10.2 What a threshold does not decide

A hypothesis being met is not a claim that the system is safe to deploy. H2
reports loss at the default prune threshold only. One notch above the default,
loss rises to 0.07 in the conventional stratum and 0.33 in the unconventional
one, and an overall figure averaged across strata would have hidden that.
NFR-09 exists because a single loss rate is the wrong unit of judgement, and
H2 is reported alongside the stratum rows for that reason, never instead of
them.

