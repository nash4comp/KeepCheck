# Pipeline runner: thin entry point onto the Orchestrator (M1).
"""Runs the whole pipeline over the fixtures with a deterministic fake model.

Where demo.py shows the three modules frozen in Unit 4, this runs the path the
Unit 5 work completed and the Unit 6 work put under a control module: a
transcript becomes candidate claims (FR-02), pure rules decide what happens to
them (FR-03, FR-04, FR-05), one copy-on-write run applies those decisions
(FR-06, FR-07), the scorer measures the result against labels the pipeline
cannot read (FR-08, NFR-06), and the orchestrator holds the whole thing to its
per-run ceilings (FR-12).

    python run_pipeline.py
    python run_pipeline.py --fixtures sample-002
    python run_pipeline.py --token-ceiling 1      # exercises the abort path

The sequencing used to live in this file. It moved to src/orchestrator so that
stage order and ceiling enforcement could be unit tested, which they cannot be
while they are statements in a script. What stayed here is the entry point the
README documents and demo.py's neighbour, both left where readers of the
submitted Unit 4 and Unit 5 material expect to find them.

The model is replaced by FakeModelAdapter, so the run needs no API key, no
network, and no budget, and it prints the same figures every time.
"""

from __future__ import annotations

import sys

sys.path.insert(0, "src")

from orchestrator.__main__ import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
