# Metrics collection: stage latency, throughput, and peak allocation for one run.
"""What a run cost in time and memory.

These are the quantitative figures that carry no circularity. The accuracy
metrics in the scorer compare a consolidation against labels, and the
classification that drove it came from a fake holding the answer the fixture
planted, so those figures measure the resolution rules rather than a model.
Elapsed time and allocated bytes have no such problem. They are what the
machine actually did.

Two honesty constraints shape this module.

Timing is not deterministic. The same input takes a different number of
microseconds on two runs of the same machine, so these figures are kept out of
the run's printed output unless asked for, and the determinism check on that
output stays meaningful. A caller that wants them takes a median over repeated
runs and discards the first, because the first run pays for imports and a cold
file cache; this module records every run rather than averaging internally, so
that the spread stays visible to whoever reports it.

Memory is Python's, not the process's. tracemalloc sees allocations made by the
interpreter and nothing else: no C extension arena, no interpreter baseline, no
resident set. Calling the result peak memory without that qualification would
overstate what was measured, so the field is named for what it is and the
limitation travels with the number into the report.
"""

from __future__ import annotations

import json
import tracemalloc
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from time import perf_counter

SCHEMA_VERSION = "1.0.0"

# What the memory figure is, stated once and carried into every artifact that
# reports it, so a reader never has to assume it means resident set size.
MEMORY_BASIS = (
    "peak Python heap allocation as reported by tracemalloc; excludes the "
    "interpreter baseline, C extension arenas, and process resident set size"
)


@dataclass(frozen=True)
class StageTiming:
    """How long one stage of one fixture took."""

    module: str
    requirement: str
    seconds: float


@dataclass
class RunMetrics:
    """Time and memory for one whole run.

    Stage timings accumulate across fixtures, so a run over two fixtures holds
    two M4 entries. Summing by module is the report's job, not this one's: a
    collector that pre-aggregated would hide a fixture that was unusually slow.
    """

    stages: list[StageTiming] = field(default_factory=list)
    overhead_seconds: float = 0.0
    wall_seconds: float = 0.0
    peak_python_bytes: int = 0
    sessions: int = 0
    claims: int = 0
    memory_basis: str = MEMORY_BASIS

    @property
    def stage_seconds(self) -> dict[str, float]:
        """Total seconds per module, in the order the modules first appear."""
        totals: dict[str, float] = {}
        for timing in self.stages:
            totals[timing.module] = totals.get(timing.module, 0.0) + timing.seconds
        return totals

    @property
    def stage_total_seconds(self) -> float:
        """The stage timings added up."""
        return sum(timing.seconds for timing in self.stages)

    @property
    def measured_seconds(self) -> float:
        """Everything the instrumentation accounted for.

        Stages plus overhead. Overhead is the work around the stages that a
        run still has to do: reading the fixture, listing its sessions, and
        creating and removing the work area the copy is written into. It is not
        a pipeline stage, but leaving it out would let the stage timings look
        like the whole cost of a run when they are about half of it.

        What remains between this and wall_seconds is process-level time the
        collector cannot attribute, chiefly imports on the first run.
        """
        return self.stage_total_seconds + self.overhead_seconds

    @property
    def sessions_per_second(self) -> float | None:
        """Throughput in sessions, or None if the run was too fast to divide."""
        return self.sessions / self.wall_seconds if self.wall_seconds else None

    @property
    def claims_per_second(self) -> float | None:
        """Throughput in claims, or None if the run was too fast to divide."""
        return self.claims / self.wall_seconds if self.wall_seconds else None

    def as_dict(self) -> dict:
        """A JSON-ready record of this run, for results/."""
        return {
            "schema_version": SCHEMA_VERSION,
            "wall_seconds": round(self.wall_seconds, 6),
            "measured_seconds": round(self.measured_seconds, 6),
            "stage_total_seconds": round(self.stage_total_seconds, 6),
            "overhead_seconds": round(self.overhead_seconds, 6),
            "stage_seconds": {
                module: round(seconds, 6)
                for module, seconds in self.stage_seconds.items()
            },
            "peak_python_bytes": self.peak_python_bytes,
            "memory_basis": self.memory_basis,
            "sessions": self.sessions,
            "claims": self.claims,
            "sessions_per_second": _round(self.sessions_per_second),
            "claims_per_second": _round(self.claims_per_second),
        }


def _round(value: float | None) -> float | None:
    """Round a rate, keeping None distinct from zero."""
    return None if value is None else round(value, 3)


class MetricsCollector:
    """Times stages and watches allocation for the length of one run.

    Used as a context manager so that tracemalloc is always stopped, including
    on the path where a ceiling aborts the run. Leaving it running would make
    every later measurement in the same process wrong.
    """

    def __init__(self, track_memory: bool = True) -> None:
        self._track_memory = track_memory
        self._metrics = RunMetrics()
        self._started: float | None = None
        self._owns_tracemalloc = False

    def __enter__(self) -> "MetricsCollector":
        if self._track_memory and not tracemalloc.is_tracing():
            tracemalloc.start()
            self._owns_tracemalloc = True
        self._started = perf_counter()
        return self

    def __exit__(self, *exc_info: object) -> None:
        if self._started is not None:
            self._metrics.wall_seconds = perf_counter() - self._started
        if self._owns_tracemalloc:
            _, peak = tracemalloc.get_traced_memory()
            self._metrics.peak_python_bytes = peak
            tracemalloc.stop()
            self._owns_tracemalloc = False

    @contextmanager
    def stage(self, module: str, requirement: str):
        """Time one stage, recording it even if the stage raises."""
        start = perf_counter()
        try:
            yield
        finally:
            self._metrics.stages.append(
                StageTiming(module, requirement, perf_counter() - start)
            )

    @contextmanager
    def overhead(self):
        """Time work that is not a pipeline stage but is still part of a run."""
        start = perf_counter()
        try:
            yield
        finally:
            self._metrics.overhead_seconds += perf_counter() - start

    def count(self, *, sessions: int = 0, claims: int = 0) -> None:
        """Add to the work counts that throughput is divided by."""
        self._metrics.sessions += sessions
        self._metrics.claims += claims

    @property
    def metrics(self) -> RunMetrics:
        """The record so far. Complete once the context manager has exited."""
        return self._metrics


def save(metrics: RunMetrics, path: Path | str, **extra: object) -> Path:
    """Write one run's metrics to a JSON file and return where it went."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    document = {**metrics.as_dict(), **extra}
    destination.write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return destination
