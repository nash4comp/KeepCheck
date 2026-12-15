# Source layout

Implementation began in Unit 4, the data path was completed in Unit 5, and
Unit 6 added control, measurement, and presentation. This file records the
layout so that the module identifiers used in `../docs/architecture.md`, in
the design diagrams, and in commit messages all refer to the same thing. The
Status column states what exists.

| Package          | Module | Responsibility                                 | Status      |
| ---------------- | ------ | ---------------------------------------------- | ----------- |
| `orchestrator/`  | M1     | Run order, token and iteration ceilings        | Done        |
| `fixture_store/` | M2     | Loads transcripts; never loads labels          | Done        |
| `stub_service/`  | M3     | Serves transcripts over the frozen contract    | Done        |
| `extractor/`     | M4     | Transcript to candidate claims                 | Done        |
| `consolidator/`  | M5     | Merge duplicates, resolve contradictions       | Done        |
| `pruner/`        | M6     | Mark items with no reuse value                 | Done        |
| `store_adapter/` | M7     | Every durable write; copy-on-write, tombstones | Done        |
| `scorer/`        | M8     | Per-class metrics against the label set        | Done        |
| `cost_meter/`    | M9     | Token accounting and break-even                | Done        |
| `dashboard/`     | M10    | Read-only view, loopback binding               | Done        |

Three packages are not in the table above, because they are not modules of the
architecture.

`model_adapter/` is the boundary B4: the one place a model client may be
imported. It holds the interface, a deterministic fake, and a provider client
whose call is still deferred. Nothing in the test suite reaches it, which is
why the suite needs no key, no network, and no budget.

`metrics/` is the instrumentation M1 reads. It is not in the data path and no
module below it knows it is being measured: usage is taken as the difference
across a stage boundary rather than reported by the stage.

`query/` is the comparison FR-10 asks for. It puts the same question to the
store before and after consolidation, so the measurements can state what
consolidation gained as well as what it destroyed.

## Three rules that constrain the code

**The pipeline identity holds no credential for `fixtures/labels/`.** M2 loads
transcripts only. Label loading belongs to M8 under a separate identity. This is
NFR-06, and it is what keeps the loss-rate measurement meaningful.

**Only M7 performs a durable write.** No other module may touch the store
directly. This is what makes copy-on-write and tombstone deletion impossible to
bypass by changing a prompt or a pruning rule.

**The model classifies; the rules decide.** A model assigns a claim its subject
and says what it amounts to once phrasing is set aside. What is kept, merged,
buried, left for review, or promoted to a fact is settled by pure functions in
`consolidator/rules.py` and `pruner/pruner.py`, which import no model, no
network, and no filesystem. Every irreversible action therefore has a decision
that can be unit tested and re-run to the same result. The per-stage cost table
shows what this costs: the model spend of a run falls entirely on M4, and the
five stages that decide what survives spend nothing.

## Build order

The dependency chain decides the order of work: the stub contract is frozen
first, then the stub service and the pipeline, then the scorer once the fixture
schema is settled, then integration and measurement.

The contract was frozen at 1.0.0 in Unit 4, and the three modules that need no
model call were built against it in the same unit. Taking the deterministic
layer first means the safety checks can run on every push before any billed
call exists to make them expensive.

Unit 5 completed the data path from M4 to M8 on that footing. The model sits
behind an injected interface, so the whole path is exercised by a fake.

Unit 6 added the control module, the cost meter, the query comparison, and the
dashboard, and FR-13 on top of the consolidation rules. What remains is the
provider call itself and the measurement fixture beyond its hundred items.
