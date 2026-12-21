# Black-box tests for metrics collection: timing, throughput, and allocation.
"""Tests for the metrics collector.

Timing cannot be asserted against a number. What can be asserted is everything
around the number: that a stage which raised was still timed, that tracemalloc
is always stopped afterwards, that an unmeasurable rate reads as unmeasurable
rather than as zero, and that the figures stay out of the default run output so
the determinism check on that output keeps its meaning.

That last one matters most. A run whose printed figures changed between two
identical runs could not be used as evidence that the pipeline is
deterministic, and that claim is the basis of the whole measurement design.
"""

from __future__ import annotations

import json
import tracemalloc

import pytest

from metrics import MEMORY_BASIS, MetricsCollector, RunMetrics, StageTiming, save
from orchestrator.__main__ import main

# Test level: the subject reaches the delivered entry point, so a failure condemns the run (FR-14).
pytestmark = pytest.mark.system


def test_a_stage_that_raises_is_still_timed():
    """An aborted run has to be able to report where its time went."""
    with MetricsCollector(track_memory=False) as collector:
        with pytest.raises(RuntimeError):
            with collector.stage("M4", "FR-02"):
                raise RuntimeError("ceiling")

    assert [timing.module for timing in collector.metrics.stages] == ["M4"]
    assert collector.metrics.stages[0].seconds >= 0.0


def test_tracemalloc_is_stopped_even_when_a_stage_raises():
    """Leaving tracing on would corrupt every later measurement in the process."""
    assert not tracemalloc.is_tracing()
    with pytest.raises(RuntimeError):
        with MetricsCollector() as collector:
            with collector.stage("M4", "FR-02"):
                raise RuntimeError("ceiling")
    assert not tracemalloc.is_tracing()


def test_stage_seconds_accumulate_per_module_across_fixtures():
    """Two fixtures produce two M4 entries that sum under one key."""
    metrics = RunMetrics(stages=[
        StageTiming("M4", "FR-02", 1.0),
        StageTiming("M7", "FR-06", 2.0),
        StageTiming("M4", "FR-02", 3.0),
    ])
    assert metrics.stage_seconds == {"M4": 4.0, "M7": 2.0}
    assert metrics.stage_total_seconds == 6.0


def test_measured_seconds_counts_overhead_as_well_as_stages():
    """Overhead is real work, and omitting it understates the cost of a run."""
    metrics = RunMetrics(
        stages=[StageTiming("M7", "FR-06", 1.0)], overhead_seconds=2.0
    )
    assert metrics.measured_seconds == 3.0


def test_a_run_too_fast_to_divide_reports_no_rate():
    """Zero elapsed time means no throughput figure, not a throughput of zero."""
    metrics = RunMetrics(sessions=5, claims=9, wall_seconds=0.0)
    assert metrics.sessions_per_second is None
    assert metrics.claims_per_second is None
    assert metrics.as_dict()["sessions_per_second"] is None


def test_the_memory_basis_travels_with_the_number():
    """A figure from tracemalloc must not be read as resident set size."""
    document = RunMetrics(peak_python_bytes=1024).as_dict()
    assert document["memory_basis"] == MEMORY_BASIS
    assert "tracemalloc" in document["memory_basis"]
    assert "resident set size" in document["memory_basis"]


def test_saving_writes_a_readable_record(tmp_path):
    """results/ holds JSON a later run can be compared against."""
    metrics = RunMetrics(
        stages=[StageTiming("M4", "FR-02", 0.5)], wall_seconds=1.0, sessions=2
    )
    written = save(metrics, tmp_path / "nested" / "metrics.json", fixtures=["a"])

    document = json.loads(written.read_text(encoding="utf-8"))
    assert document["fixtures"] == ["a"]
    assert document["stage_seconds"]["M4"] == 0.5
    assert document["schema_version"] == "1.0.0"


def test_the_default_run_output_carries_no_timing_figure(capsys):
    """Timing differs between runs, so it stays out unless it is asked for.

    Without this the run output could not be used as evidence of determinism,
    and that evidence is what the measurement design rests on.
    """
    main(["--root", "."])
    plain = capsys.readouterr().out

    main(["--root", ".", "--metrics"])
    with_metrics = capsys.readouterr().out

    assert "timing and memory" not in plain
    assert "peak allocation" not in plain
    assert "timing and memory" in with_metrics
    assert "peak allocation" in with_metrics


def test_the_instrumentation_accounts_for_most_of_the_run(capsys):
    """A large unattributed gap means a stage boundary was missed.

    The check is loose on purpose. Interpreter startup is real and cannot be
    attributed to a stage, so the bar is that the collector explains the bulk
    of the run rather than all of it.
    """
    main(["--root", ".", "--metrics"])
    out = capsys.readouterr().out

    percentage = float(out.split("% of wall clock")[0].split("(")[-1])
    assert percentage > 90.0, f"only {percentage}% of the run was accounted for"


def test_the_cli_saves_a_run_with_its_configuration(capsys, tmp_path):
    """The saved record has to say what produced it, not just what it measured.

    A metrics file holding timings and nothing else cannot be compared with a
    later one, because a reader cannot tell whether the two runs covered the
    same fixtures at the same prune threshold.
    """
    destination = tmp_path / "metrics.json"
    # Named rather than taken from the inventory, so this stays a test of what
    # the record says and not of how many fixtures the repository holds.
    code = main([
        "--root", ".",
        "--fixtures", "sample-001,sample-002",
        "--save", str(destination),
    ])
    out = capsys.readouterr().out

    assert code == 0
    assert "metrics written to" in out

    document = json.loads(destination.read_text(encoding="utf-8"))
    assert document["fixtures"] == ["sample-001", "sample-002"]
    assert document["prune_threshold"] == "none"
    assert document["model_calls"] == 5
    assert document["exit_code"] == 0
    assert document["aborted"] is False


def test_an_aborted_run_is_saved_as_aborted(capsys, tmp_path):
    """A partial measurement must not be mistaken for a complete one."""
    destination = tmp_path / "aborted.json"
    code = main(["--root", ".", "--token-ceiling", "1", "--save", str(destination)])
    capsys.readouterr()

    assert code == 1
    document = json.loads(destination.read_text(encoding="utf-8"))
    assert document["aborted"] is True
    assert document["exit_code"] == 1


def test_a_stopped_run_is_saved_with_the_loss_that_stopped_it(capsys, tmp_path):
    """A failed run is a measurement, and the only one with loss to compare.

    Raising the prune threshold one notch is the setting NFR-09 exists to
    examine, and it is the only setting at which loss is non-zero. The run
    stops, so discarding its record would leave the stratum comparison with
    nothing but zeros on both sides and no disparity to see.
    """
    destination = tmp_path / "stopped.json"
    code = main([
        "--root", ".",
        "--fixtures", "pilot-100",
        "--prune-threshold", "low",
        "--save", str(destination),
    ])
    capsys.readouterr()

    assert code == 2
    document = json.loads(destination.read_text(encoding="utf-8"))
    assert document["stopped_by"] == "must-keep item lost"
    assert document["exit_code"] == 2
    assert document["prune_threshold"] == "low"

    strata = document["loss_by_stratum"]
    assert set(strata) == {
        "conventional_transcription", "unconventional_transcription"
    }
    assert strata["unconventional_transcription"] > 0


def test_a_stopped_record_carries_no_score(capsys, tmp_path):
    """A run that failed has no scores, and must not read as having scored 0.

    The dashboard shows a dash for these. A zero would say the run measured
    the metrics and every one of them came out at the floor, which is a
    different and much worse claim than the one the record actually makes.
    """
    destination = tmp_path / "stopped.json"
    main([
        "--root", ".",
        "--fixtures", "pilot-100",
        "--prune-threshold", "low",
        "--save", str(destination),
    ])
    capsys.readouterr()

    document = json.loads(destination.read_text(encoding="utf-8"))

    assert document.get("scores") in (None, {})
    assert "0" not in str(document.get("scores") or "")


def test_the_two_thresholds_differ_only_in_what_was_lost(capsys, tmp_path):
    """The pair the stratum chart is drawn from, asserted as a pair.

    Each record alone says little. What NFR-09 reports is the difference
    between them, so the test that protects the figure has to hold both.
    """
    kept, lost = tmp_path / "none.json", tmp_path / "low.json"
    main([
        "--root", ".", "--fixtures", "pilot-100",
        "--prune-threshold", "none", "--save", str(kept),
    ])
    main([
        "--root", ".", "--fixtures", "pilot-100",
        "--prune-threshold", "low", "--save", str(lost),
    ])
    capsys.readouterr()

    at_none = json.loads(kept.read_text(encoding="utf-8"))
    at_low = json.loads(lost.read_text(encoding="utf-8"))

    assert at_none["exit_code"] == 0
    assert at_low["exit_code"] == 2
    assert at_none["loss_by_stratum"] == {
        "conventional_transcription": 0.0,
        "unconventional_transcription": 0.0,
    }
    unconventional = at_low["loss_by_stratum"]["unconventional_transcription"]
    conventional = at_low["loss_by_stratum"]["conventional_transcription"]
    assert unconventional > conventional
