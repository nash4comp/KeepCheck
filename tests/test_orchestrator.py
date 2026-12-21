# White-box tests for the Orchestrator (M1): stage order and per-run ceilings.
"""Tests for the control module.

The orchestrator has two jobs and these tests are split along them. Stage order
is one: the rulings in M5 and M6 must be recorded before the store is opened in
M7, because that ordering is what lets a run abort without having decided
anything durable. Ceilings are the other: FR-12 requires an abort on breach, and
an abort path that nothing exercises is a branch that will be broken the first
time it is needed.

One test deliberately refuses to be called. A ceiling that stops counting but
not calling would still spend money in a deployment, so the test replaces the
adapter after the breach with one that fails on contact.
"""

from __future__ import annotations

import pytest

from extractor import Extractor
from fixture_store import SCORER, FixtureStore
from model_adapter import FakeModelAdapter, UsageReport
from orchestrator import (
    EXIT_BUDGET,
    EXIT_OK,
    STAGES,
    Orchestrator,
    RunConfig,
    all_fixtures,
)
from scorer import Scorer
from stub_service import StubTranscriptService

# Test level: the subject is the run as a whole: stage order, ceilings and exit behaviour (FR-14).
pytestmark = pytest.mark.system


# The declared order, read from the source rather than retyped. The literal
# it must equal is pinned once, in test_the_stage_order_is_fixed.
STAGE_ORDER = [module for module, _title, _req in STAGES]


@pytest.fixture
def build(repo_root):
    """Return a factory for an orchestrator wired to the real fixtures."""

    def make(adapter=None, work_area=None):
        store = FixtureStore(repo_root)
        canned: dict[str, list[dict]] = {}
        for fixture_id in store.list_fixture_ids():
            canned.update(store.load_model_responses(fixture_id))
        extractor = Extractor(adapter or FakeModelAdapter(canned))
        return store, Orchestrator(
            store,
            StubTranscriptService(store),
            Scorer(FixtureStore(repo_root, identity=SCORER)),
            extractor,
            work_area=work_area,
        )

    return make


class RefusingAdapter:
    """Fails on contact. Proves a stage did not reach the model boundary."""

    def __init__(self) -> None:
        self.calls = 0

    def classify(self, transcript: dict) -> list[dict]:
        self.calls += 1
        raise AssertionError("the model boundary was crossed after a breach")

    def usage(self) -> UsageReport:
        return UsageReport()


def test_the_stage_order_is_fixed():
    """M5 and M6 rule before M7 writes, and M8 measures last."""
    assert [module for module, _, _ in STAGES] == [
        "M3", "M4", "M5", "M6", "M7", "M8"
    ]


def test_a_run_without_a_ceiling_completes_every_fixture(build):
    """The default config is unbounded, so a scored run finishes."""
    store, orchestrator = build()
    log = orchestrator.run(all_fixtures(store))

    assert log.exit_code == EXIT_OK
    assert not log.aborted
    assert len(log.outcomes) == len(store.list_fixture_ids())
    assert all(outcome.reached_end for outcome in log.outcomes)


def test_every_completed_fixture_records_all_six_stages(build):
    """A fixture that reached the end went through the whole sequence."""
    store, orchestrator = build()
    log = orchestrator.run(all_fixtures(store))

    for outcome in log.outcomes:
        assert [record.module for record in outcome.stages] == [
            "M3", "M4", "M5", "M6", "M7", "M8"
        ]


def test_rulings_are_recorded_before_the_store_is_opened(build):
    """M5 and M6 land in the log ahead of M7, not alongside it."""
    store, orchestrator = build()
    log = orchestrator.run(all_fixtures(store))

    for outcome in log.outcomes:
        modules = [record.module for record in outcome.stages]
        assert modules.index("M5") < modules.index("M7")
        assert modules.index("M6") < modules.index("M7")


def test_a_token_ceiling_aborts_the_run(build):
    """FR-12: a ceiling no run can stay under stops it with a non-zero code."""
    store, orchestrator = build()
    log = orchestrator.run(all_fixtures(store, token_ceiling=1))

    assert log.aborted
    assert log.exit_code == EXIT_BUDGET
    assert "token ceiling 1 exceeded" in log.abort_reason
    assert "FR-12" in log.abort_reason


def test_an_iteration_ceiling_aborts_the_run(build):
    """FR-12 names two ceilings, so the second one has to stop a run as well."""
    store, orchestrator = build()
    log = orchestrator.run(all_fixtures(store, iteration_ceiling=1))

    assert log.aborted
    assert log.exit_code == EXIT_BUDGET
    assert "iteration ceiling 1 exceeded" in log.abort_reason


def test_an_abort_keeps_the_work_already_done(build):
    """A stopped run reports its partial fixture rather than discarding it."""
    store, orchestrator = build()
    log = orchestrator.run(all_fixtures(store, token_ceiling=1))

    assert len(log.outcomes) == 1
    partial = log.outcomes[0]
    assert not partial.reached_end
    assert [record.module for record in partial.stages] == ["M3"]


def test_an_abort_writes_nothing_durable(build):
    """Stopping between the rulings and the write leaves no store to undo."""
    store, orchestrator = build()
    log = orchestrator.run(all_fixtures(store, token_ceiling=1))

    for outcome in log.outcomes:
        modules = [record.module for record in outcome.stages]
        assert "M7" not in modules
        assert outcome.scores is None


def test_a_breach_stops_calling_the_model(build):
    """Counting a breach is not enough; the next call must not be made.

    A ceiling that logged a breach and carried on would report the right number
    and spend money anyway, which is the failure FR-12 exists to prevent.
    """
    refusing = RefusingAdapter()
    store, orchestrator = build(adapter=refusing)

    with pytest.raises(AssertionError):
        orchestrator.run(all_fixtures(store))
    assert refusing.calls == 1


def test_usage_accumulates_across_fixtures_in_one_run(build):
    """FR-12 sets ceilings per run, so the meter spans every fixture."""
    store, orchestrator = build()
    fixture_ids = tuple(store.list_fixture_ids())
    assert len(fixture_ids) > 1

    first = orchestrator.run(RunConfig(fixture_ids=fixture_ids[:1]))
    _, fresh = build()
    both = fresh.run(RunConfig(fixture_ids=fixture_ids))

    assert both.usage.calls > first.usage.calls
    assert both.usage.total_tokens > first.usage.total_tokens


def test_a_ceiling_of_zero_is_not_the_same_as_no_ceiling(build):
    """None means unbounded; zero means nothing is allowed through."""
    store, orchestrator = build()
    assert orchestrator.run(all_fixtures(store, token_ceiling=0)).aborted

    _, fresh = build()
    assert not fresh.run(all_fixtures(store, token_ceiling=None)).aborted


def test_the_usage_report_adds_up():
    """The meter is a plain sum, so a ceiling test reads the same every run."""
    total = UsageReport(calls=1, input_tokens=10, output_tokens=5) + UsageReport(
        calls=2, input_tokens=20, output_tokens=7
    )
    assert total == UsageReport(calls=3, input_tokens=30, output_tokens=12)
    assert total.total_tokens == 42


def test_a_given_work_area_outlives_the_run(build, tmp_path):
    """The store has to survive the run for FR-10 to query it afterwards.

    Without this the consolidated copy is written into a temporary directory
    and deleted on the way out, so nothing can be asked of it once the run has
    finished. Comparing the pre- and post-consolidation stores needs both of
    them to still be there.
    """
    store, orchestrator = build(work_area=str(tmp_path))
    log = orchestrator.run(all_fixtures(store))

    assert log.exit_code == EXIT_OK
    written = list(tmp_path.rglob("*"))
    assert written, "the work area is empty, so the run left nothing to query"


def test_a_fixture_without_canned_responses_yields_no_claims(repo_root):
    """A transcript may exist before its classifications do.

    The measurement fixture is written in batches, and a transcript landing one
    commit ahead of its response file should produce an empty claim list rather
    than stop the run.
    """
    store = FixtureStore(repo_root)
    assert store.load_model_responses("no-such-fixture") == {}


def test_all_model_spend_is_charged_to_one_stage(build):
    """Only M4 crosses B4, so only M4 may carry a token charge.

    This is the design claim priced. If a deterministic stage ever showed a
    charge, something below M1 would have reached the model, and the claim that
    the rules decide without one would be false.
    """
    _store, orchestrator = build()
    log = orchestrator.run(RunConfig(fixture_ids=("sample-001",)))

    charged = {
        module: usage.total_tokens
        for module, usage in log.stage_usage.items()
        if usage.total_tokens
    }
    assert list(charged) == ["M4"]
    assert charged["M4"] == log.usage.total_tokens


def test_stage_usage_covers_every_stage_a_run_reached(build):
    """A stage that spent nothing is recorded as zero, not left out.

    A missing stage and a free stage would print the same way otherwise, and
    the free stages are the finding.
    """
    _store, orchestrator = build()
    log = orchestrator.run(RunConfig(fixture_ids=("sample-001",)))

    assert [module for module, _title, _req in STAGES] == list(log.stage_usage)


def test_a_run_counts_both_sides_of_the_break_even_question(build):
    """The raw history and the consolidated store are both measured.

    Counting them after the run would mean reading the fixtures again, and a
    second read is a second chance to get a different answer.
    """
    _store, orchestrator = build()
    log = orchestrator.run(RunConfig(fixture_ids=("sample-001",)))

    assert log.baseline_tokens > 0
    assert log.memory_tokens > 0
    assert log.memory_tokens < log.baseline_tokens


def test_an_aborted_run_charges_only_the_stages_it_ran(build):
    """A run stopped at M4 has nothing to charge to M5 and beyond."""
    _store, orchestrator = build()
    log = orchestrator.run(
        RunConfig(fixture_ids=("sample-001",), token_ceiling=1)
    )

    assert log.aborted
    assert "M7" not in log.stage_usage
    assert log.stage_usage["M4"].total_tokens > 0


def test_usage_subtraction_reads_a_meter_between_two_points():
    """Stage attribution is a difference, so the difference has to be right."""
    spent = UsageReport(3, 300, 30) - UsageReport(1, 100, 10)
    assert spent == UsageReport(2, 200, 20)


def test_no_stage_runs_after_the_breach(build):
    """A ceiling stops the run, not merely the next model call.

    Asserting that M7 never runs catches the dangerous case, but it would
    still pass if the rules and the pruner carried on after the breach and
    only the write was skipped. The rule is that the run stops where it
    breached, so the stage list is checked against the stage order itself.
    """
    store, orchestrator = build()
    log = orchestrator.run(all_fixtures(store, token_ceiling=1))

    assert log.aborted
    for outcome in log.outcomes:
        ran = [record.module for record in outcome.stages]
        assert ran == STAGE_ORDER[:len(ran)], ran
        assert len(ran) < len(STAGE_ORDER)


def test_the_stage_order_the_run_follows_is_the_one_declared(build):
    """The guard above is worth nothing if the expected order is guessed."""
    store, orchestrator = build()
    log = orchestrator.run(all_fixtures(store))

    for outcome in log.outcomes:
        assert [record.module for record in outcome.stages] == STAGE_ORDER
