# Dashboard runner: thin entry point onto the read-only view (M10).
"""Serves the recorded runs on one screen, read-only (FR-11).

    python run_dashboard.py
    python run_dashboard.py --port 9000
    python run_dashboard.py --results results/baselines

It exists for the same reason run_pipeline.py does: the module lives under
src/, which is not on the path of a fresh clone, so `python -m dashboard`
fails with No module named dashboard unless the reader knows to set
PYTHONPATH first. A README that assumes that knowledge is a README that does
not reproduce, and the instruction to set it differs by shell.

The view never writes. It binds to the loopback interface only, requires a
token minted at startup, and answers every method but GET with 405, so a
screen that reads a measurement cannot alter it.
"""

from __future__ import annotations

import sys

sys.path.insert(0, "src")

from dashboard.__main__ import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
