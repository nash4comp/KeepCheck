# Orchestrator (M1): runs the stages in order and enforces per-run ceilings.
"""Orchestrator (M1).

The control module. It sits outside the data path, which is the whole point of
it: it decides when a stage runs and when a run stops, and it decides nothing
about what the run remembers. Ask it what the delivery address is and it has no
opinion. That belongs to the pure functions in consolidator.rules, and moving
any of it up here would blur the boundary the project is built on.

Two things are therefore its own.

Order. The stages run M3, M4, M5, M6, M7, M8 and in no other sequence. The
rulings in M5 and M6 are produced before the store is opened in M7, so a run
that aborts between them has decided nothing durable.

Ceilings. FR-12 requires per-run token and iteration ceilings and an abort on
breach. The ceiling is checked after each charge and before the next stage
starts, so a breach stops the run with its partial result intact rather than
unwinding work already applied. A run that aborts reports a non-zero exit code,
because a measurement that stopped early is not a measurement that passed.

The ledger counts what crossed the model boundary, which in a scored run is the
fake rather than a provider. The quantity is the same either way, and a ceiling
that only worked against a live provider would be untested in every run that
matters.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Callable

from consolidator import Consolidator, merge_duplicates, resolve_contradictions
from cost_meter import memory_tokens, transcript_tokens
from metrics import MetricsCollector, RunMetrics
from model_adapter import UsageReport
from pruner import DEFAULT_THRESHOLD, Pruner
from query import SubjectComparison, compare
from store_adapter import MemoryStoreAdapter

if TYPE_CHECKING:  # pragma: no cover - import cycle only matters to a checker
    from extractor import Extractor
    from fixture_store import FixtureStore
    from scorer import Scorer
    from stub_service import StubTranscriptService

# The stage sequence, with the requirement each one carries. Held as data so a
# test can assert the order rather than read it out of the call site.
STAGES = (
    ("M3", "transcripts over the frozen contract", "FR-01"),
    ("M4", "extraction across the B1 boundary", "FR-02"),
    ("M5", "consolidation rulings, no model and no store", "FR-03, FR-04"),
    ("M6", "pruning rulings, no model and no store", "FR-05"),
    ("M7", "one copy-on-write run applies them", "FR-06, FR-07"),
    ("M8", "measurement from a separate identity", "FR-08, NFR-06"),
)

EXIT_OK = 0
EXIT_BUDGET = 1
# A lost must-keep item is a stated outcome, not a crash. The scorer raises so
# that no score can be reported over a destroyed caller record, and M1 turns
# that into an exit code because the threshold sweep that NFR-08 is measured
# with expects to reach it.
EXIT_LOST = 2


@dataclass(frozen=True)
class RunConfig:
    """What a run is allowed to do.

    A ceiling of None means unbounded, which is the default because a scored
    run over the fixtures costs nothing. The ceilings exist to be set, in a
    deployment where the extractor calls a provider and a runaway loop would
    spend real money.
    """

    fixture_ids: tuple[str, ...]
    prune_threshold: str = DEFAULT_THRESHOLD
    token_ceiling: int | None = None
    iteration_ceiling: int | None = None


@dataclass
class StageRecord:
    """One stage that ran, and what it produced for the report to render."""

    module: str
    title: str
    requirement: str
    payload: dict = field(default_factory=dict)


@dataclass
class FixtureOutcome:
    """Everything one fixture produced, in stage order."""

    fixture_id: str
    caller_id: str
    sessions: list[str]
    stages: list[StageRecord] = field(default_factory=list)
    scores: dict | None = None
    # The same question put to both stores (FR-10). Held beside the scores
    # rather than inside them because it reads no labels: the subjects come
    # from the original store and the reasons from the tombstones.
    comparison: list[SubjectComparison] = field(default_factory=list)
    reached_end: bool = False


@dataclass
class RunLog:
    """The record of one run, whether it finished or was stopped."""

    config: RunConfig
    outcomes: list[FixtureOutcome] = field(default_factory=list)
    usage: UsageReport = field(default_factory=UsageReport)
    metrics: RunMetrics = field(default_factory=RunMetrics)
    iterations: int = 0
    abort_reason: str | None = None
    # The two sides of FR-09's break-even question, counted while the run has
    # the text in hand. Counting them afterwards would mean reading the
    # fixtures a second time and risking a different answer.
    baseline_tokens: int = 0
    memory_tokens: int = 0
    # Usage charged to each stage, so the report can say where the money went
    # rather than only how much there was. Expected to be zero everywhere but
    # M4: a stage that touches no model has nothing to charge, and showing
    # that on screen is the point of measuring it per stage.
    stage_usage: dict[str, UsageReport] = field(default_factory=dict)

    @property
    def aborted(self) -> bool:
        """Whether a ceiling stopped this run."""
        return self.abort_reason is not None

    @property
    def exit_code(self) -> int:
        """EXIT_BUDGET when a ceiling stopped the run, EXIT_OK otherwise."""
        return EXIT_BUDGET if self.aborted else EXIT_OK


class _CeilingBreached(Exception):
    """Internal signal that a ceiling was reached. Never leaves run().

    Carries the partially completed fixture so the run log can keep it. A run
    stopped by a ceiling has still done work, and a report that showed none of
    it would make an abort indistinguishable from a run that never started.
    """

    def __init__(self, reason: str, partial: "FixtureOutcome") -> None:
        super().__init__(reason)
        self.reason = reason
        self.partial = partial


class Orchestrator:
    """Sequences the pipeline and holds it to its ceilings.

    The collaborators are injected rather than constructed here, so a test can
    run the whole sequence against an adapter that refuses to be called and
    prove that a stage which should not reach a model does not reach one.
    """

    def __init__(
        self,
        store: "FixtureStore",
        service: "StubTranscriptService",
        scorer: "Scorer",
        extractor: "Extractor",
        work_area: str | None = None,
    ) -> None:
        self._store = store
        self._service = service
        self._scorer = scorer
        self._extractor = extractor
        self._work_area = work_area
        # Replaced at the start of every run. Held as a field rather than
        # threaded through each stage because every stage is timed and passing
        # a collector down six call sites would say nothing the field does not.
        self._collector = MetricsCollector(track_memory=False)

    def run(self, config: RunConfig) -> RunLog:
        """Run every fixture in config, stopping if a ceiling is reached."""
        log = RunLog(config=config)
        with MetricsCollector() as collector:
            self._collector = collector
            for fixture_id in config.fixture_ids:
                try:
                    log.outcomes.append(
                        self._run_fixture(fixture_id, config, log)
                    )
                except _CeilingBreached as breach:
                    log.outcomes.append(breach.partial)
                    log.abort_reason = breach.reason
                    break
        log.metrics = collector.metrics
        return log

    def _charge(
        self, log: RunLog, config: RunConfig, partial: "FixtureOutcome"
    ) -> None:
        """Record what the adapter has consumed and test it against the ceilings.

        Called after a stage that reaches the model and before the next stage
        begins. Raises rather than returning a flag so that no caller can carry
        on past a breach by forgetting to check.
        """
        log.usage = self._extractor.adapter.usage()
        log.iterations = log.usage.calls

        ceiling = config.token_ceiling
        if ceiling is not None and log.usage.total_tokens > ceiling:
            raise _CeilingBreached(
                f"token ceiling {ceiling} exceeded at {log.usage.total_tokens} "
                f"tokens after {log.usage.calls} calls (FR-12)",
                partial,
            )

        ceiling = config.iteration_ceiling
        if ceiling is not None and log.iterations > ceiling:
            raise _CeilingBreached(
                f"iteration ceiling {ceiling} exceeded at {log.iterations} "
                f"model calls (FR-12)",
                partial,
            )

    def _run_fixture(
        self, fixture_id: str, config: RunConfig, log: RunLog
    ) -> FixtureOutcome:
        """Take one fixture from transcript to score, in stage order."""
        with self._collector.overhead():
            caller_id = self._store.load_transcript_fixture(fixture_id)[
                "caller_id"
            ]
            sessions = self._service.list_sessions(caller_id)
        outcome = FixtureOutcome(
            fixture_id=fixture_id, caller_id=caller_id, sessions=sessions
        )

        self._collector.count(sessions=len(sessions))
        transcripts = self._stage(outcome, 0, lambda: {"transcripts": [
            self._service.get_transcript(session_id) for session_id in sessions
        ]}, log)["transcripts"]
        log.baseline_tokens += transcript_tokens(transcripts)

        claims: list[dict] = []

        def extract() -> dict:
            for session_id in sessions:
                claims.extend(
                    self._extractor.extract(
                        self._service.get_transcript(session_id)
                    )
                )
                self._charge(log, config, outcome)
            return {"claims": claims}

        self._stage(outcome, 1, extract, log)
        self._collector.count(claims=len(claims))

        self._stage(outcome, 2, lambda: {"rulings":
            merge_duplicates(claims) + resolve_contradictions(claims)}, log)

        pruner = Pruner(threshold=config.prune_threshold)
        self._stage(outcome, 3, lambda: {"rulings": pruner.prune(claims)}, log)

        if self._work_area is not None:
            outcome.reached_end = self._apply_and_score(
                outcome, fixture_id, claims, pruner, self._work_area, log
            )
        else:
            # Creating and removing the work area is charged as overhead, not
            # to M7. On Windows the removal is the larger half of it, and
            # attributing that to the consolidation stage would overstate what
            # the rules cost.
            with self._collector.overhead():
                work_area_context = tempfile.TemporaryDirectory()
                work_area = work_area_context.name
            try:
                outcome.reached_end = self._apply_and_score(
                    outcome, fixture_id, claims, pruner, work_area, log
                )
            finally:
                with self._collector.overhead():
                    work_area_context.cleanup()
        return outcome

    def _apply_and_score(
        self,
        outcome: FixtureOutcome,
        fixture_id: str,
        claims: list[dict],
        pruner: Pruner,
        work_area: str,
        log: RunLog,
    ) -> bool:
        """M7 and M8. Separated so the work area can be real or temporary."""
        def apply() -> dict:
            adapter = MemoryStoreAdapter(work_area)
            result = Consolidator(adapter, pruner).consolidate(claims)
            return {
                "result": result,
                "items": adapter.items(),
                "tombstones": adapter.tombstones(),
                "original": adapter.original_items(),
            }

        applied = self._stage(outcome, 4, apply, log)
        log.memory_tokens += memory_tokens(applied["items"])

        def measure() -> dict:
            scores = self._scorer.score(
                fixture_id, applied["items"], applied["tombstones"],
                len(applied["result"]["needs_review"]),
            )
            # FR-10. Computed here because this is where both stores and the
            # run's own rulings are in hand at once, and reading them again
            # later would be a second chance to get a different answer.
            comparison = compare(
                applied["original"],
                applied["items"],
                applied["tombstones"],
                {
                    decision.claim_id
                    for decision in applied["result"]["needs_review"]
                },
            )
            return {"scores": scores, "comparison": comparison}

        measured = self._stage(outcome, 5, measure, log)
        outcome.scores = measured["scores"]
        outcome.comparison = measured["comparison"]
        return True

    def _stage(
        self,
        outcome: FixtureOutcome,
        index: int,
        work: Callable[[], dict],
        log: RunLog,
    ) -> dict:
        """Run one stage, time it, charge its usage, and record it in order.

        The work is passed in rather than performed by the caller so that the
        clock starts and stops around the stage itself and not around the
        bookkeeping. A stage that raises is still timed and still recorded,
        which is what lets an aborted run report where its time went.

        Usage is taken as a difference across the stage rather than reported by
        the stage, because no stage below M1 knows it is being metered.
        """
        module, title, requirement = STAGES[index]
        before = self._extractor.adapter.usage()
        try:
            with self._collector.stage(module, requirement):
                payload = work()
        finally:
            spent = self._extractor.adapter.usage() - before
            log.stage_usage[module] = log.stage_usage.get(
                module, UsageReport()
            ) + spent
        outcome.stages.append(StageRecord(
            module=module, title=title, requirement=requirement, payload=payload
        ))
        return payload


def all_fixtures(store: "FixtureStore", **overrides) -> RunConfig:
    """A config covering every fixture the store holds, in its own order."""
    return replace(
        RunConfig(fixture_ids=tuple(store.list_fixture_ids())), **overrides
    )
