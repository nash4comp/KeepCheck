# Results: pilot-100

One hundred planted items across 36 sessions, which yield 140 candidate claims.

Timing and memory are the median of 3 runs. Every other figure was identical across all 3; the generator compares them and refuses to write a table if any of them moved, because a figure that changes between identical runs measures nothing.

Cost is an estimate, not a billing. Token counts come from a four-characters-per-token approximation, prices from the published rate card read on 2026-12-15, and no provider call has been made.

| Metric                                  | Kind                    | Value                | Basis                                                  |
| --------------------------------------- | ----------------------- | -------------------- | ------------------------------------------------------ |
| Contradiction resolution accuracy       | Quantitative            | 0.90                 | H1 sets 0.80 or above; met                             |
| Critical information loss, overall      | Quantitative            | 0.00                 | H2 sets 0.05 or below; met                             |
| Loss, conventional, default threshold   | Quantitative            | 0.00                 | NFR-09                                                 |
| Loss, unconventional, default threshold | Quantitative            | 0.00                 | NFR-09                                                 |
| Loss, conventional, one notch above     | Quantitative            | 0.07                 | NFR-08, NFR-09; the run stops at this setting          |
| Loss, unconventional, one notch above   | Quantitative            | 0.33                 | NFR-08, NFR-09; 5.0 times the conventional rate        |
| Duplicate reduction                     | Quantitative            | 0.80                 | FR-03                                                  |
| Noise pruning                           | Quantitative            | 0.73                 | FR-05                                                  |
| Claims left for review                  | Quantitative            | 8                    | FR-04; declining is the correct outcome, not a failure |
| End-to-end latency, median of 3         | Quantitative            | 148.7 ms             | 36 sessions, 140 claims                                |
| Throughput                              | Quantitative            | 242 sessions/s       | derived from the median run                            |
| Peak heap, median of 3                  | Quantitative            | 582 KiB              | tracemalloc; excludes the interpreter baseline         |
| Cost per session                        | Quantitative (estimate) | USD 0.000097         | USD 0.0035 for 36 sessions, rate card read 2026-12-15  |
| Break-even                              | Quantitative (estimate) | 22 sessions          | H3 sets 50 or fewer; met                               |
| Queries improved                        | Quantitative            | 35 of 100            | FR-10, G1                                              |
| Queries unchanged                       | Quantitative            | 39                   | FR-10                                                  |
| Queries deferred                        | Quantitative            | 4                    | FR-10, FR-04                                           |
| Queries degraded                        | Quantitative            | 22                   | FR-10; every one a pruned item, with a tombstone       |
| Deletions without a record              | Quantitative            | 0                    | FR-06, NFR-04; must be zero                            |
| Output legibility                       | Qualitative             | 3 of 4 met, 1 partly | self-assessment against four criteria; see below       |

## Output legibility

A qualitative measure is required alongside the quantitative ones, and a
one-person project has no users to survey. What it has instead is a defect
log: every criterion below is a failure that actually occurred in this
project and was found by reading output rather than by a test.

| # | Criterion | Verdict | Evidence |
| - | --------- | ------- | -------- |
| 1 | A class the fixture planted nothing of is distinguishable from one that scored zero | Met | Unmeasured classes print `n/a (none planted)`. Found as a defect in Unit 5 when a fixture with no duplicates reported `0.00`, which reads as total failure. |
| 2 | Each figure names the requirement it serves | Met | Every stage heading and the scorer block carry their requirement identifiers, and a test checks each identifier against the architecture document. |
| 3 | An item the pipeline declined to settle is distinguishable from one it deleted | Met | Declined subjects print under `left for review, no reading touched (FR-04)`, separately from tombstones. Found as a defect in Unit 5 when they printed under the deletion heading. |
| 4 | A disparity between strata is not hidden by an average | Partly met | Loss is reported per stratum and charted rather than averaged, which is what the figure 0.07 against 0.33 depends on. It is only partly met because the two strata have to be compared by eye: nothing in the output states the ratio between them or flags that one is several times the other. |

Criterion 4 is the one to carry forward. The information is present and the
judgment is still left to the reader, which is the same shape as the three
defects above before they were fixed.
