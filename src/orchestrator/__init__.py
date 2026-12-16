# Orchestrator package (M1). Stage order and per-run ceilings. Not in the data path.
from .orchestrator import (
    EXIT_BUDGET,
    EXIT_LOST,
    EXIT_OK,
    STAGES,
    FixtureOutcome,
    Orchestrator,
    RunConfig,
    RunLog,
    StageRecord,
    all_fixtures,
)
from .report import (
    render,
    render_comparison,
    render_cost,
    render_outcome,
)

__all__ = [
    "EXIT_BUDGET",
    "EXIT_LOST",
    "EXIT_OK",
    "STAGES",
    "FixtureOutcome",
    "Orchestrator",
    "RunConfig",
    "RunLog",
    "StageRecord",
    "all_fixtures",
    "render",
    "render_comparison",
    "render_cost",
    "render_outcome",
]
