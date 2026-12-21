# Builds the results table the report cites, from repeated measured runs.
"""Produce results/summary.csv and results/summary.md from live runs.

Run it from the repository root:

    python tools/make_summary.py

What it does, and why each part is there.

It runs the pipeline several times at each of two prune thresholds. Timing
and memory vary between runs on a shared machine, so those are reported as
the median rather than as whichever run happened to be taken. The accuracy
figures must not vary at all, so they are compared across the repetitions and
a disagreement stops the script. That check is the point of repeating: a
figure that moves between identical runs is not a measurement of anything.

Two thresholds are needed because the headline comparison is a difference.
At the default no must-keep item is lost, so a single run reports zero loss in
both strata and says nothing about whether loss would fall evenly. One notch
above the default it does fall, and unevenly, which is what NFR-09 exists to
show. The second run stops with a non-zero exit, which is the correct outcome
and not a failure of the script.

The committed summary is canonical. This file exists so a reader can
reproduce it, not so the numbers can be edited after the fact.
"""

from __future__ import annotations

import json
import statistics
import subprocess
import sys
from pathlib import Path

from acceptance import criteria

ROOT = Path(__file__).resolve().parents[1]
BASELINES = ROOT / "results" / "baselines"
FIXTURE = "pilot-100"
REPEATS = 3

# Figures that must be identical across repetitions. Anything here that moves
# means the run is not deterministic and no figure from it can be reported.
INVARIANT = (
    "scores", "query_comparison", "loss_by_stratum", "claims", "sessions",
    "model_calls", "input_tokens", "output_tokens", "exit_code",
)


def one_run(threshold: str, destination: Path) -> dict:
    """Run the pipeline once and return the record it saved."""
    subprocess.run(
        [
            sys.executable, "-I", "run_pipeline.py",
            "--fixtures", FIXTURE,
            "--prune-threshold", threshold,
            "--metrics", "--cost", "--compare",
            "--save", str(destination),
        ],
        cwd=ROOT, capture_output=True, text=True,
    )
    return json.loads(destination.read_text(encoding="utf-8"))


def repeat(threshold: str, work: Path) -> dict:
    """Run several times, check the invariants, and return the median run."""
    runs = [
        one_run(threshold, work / f"{threshold}-{index}.json")
        for index in range(REPEATS)
    ]

    first = runs[0]
    for index, run in enumerate(runs[1:], start=1):
        for key in INVARIANT:
            if run.get(key) != first.get(key):
                raise SystemExit(
                    f"{threshold}: run {index} disagrees with run 0 on {key}\n"
                    f"  run 0: {first.get(key)}\n"
                    f"  run {index}: {run.get(key)}"
                )

    median = statistics.median([run["wall_seconds"] for run in runs])
    chosen = min(runs, key=lambda run: abs(run["wall_seconds"] - median))
    chosen["repetitions"] = REPEATS
    chosen["wall_seconds_each"] = [run["wall_seconds"] for run in runs]
    chosen["peak_python_bytes_each"] = [
        run["peak_python_bytes"] for run in runs
    ]
    chosen["wall_seconds_median"] = median
    chosen["peak_python_bytes_median"] = statistics.median(
        [run["peak_python_bytes"] for run in runs]
    )
    return chosen


def rows(kept: dict, lost: dict) -> list[tuple[str, str, str, str]]:
    """The table, as the report prints it."""
    scores = kept["scores"][FIXTURE]
    comparison = kept["query_comparison"][FIXTURE]
    counts = comparison["counts"]
    cost = kept["cost"]
    at_low = lost["loss_by_stratum"]
    accept = criteria()
    # From the unrounded rates. Dividing the two figures as printed gives
    # 4.7, because 0.0667 and 0.3333 round to 0.07 and 0.33 and the rounding
    # does not cancel. The displayed rates are right and their quotient is
    # not, which is the sort of thing a reader has no way to check.
    disparity = (
        at_low["unconventional_transcription"]
        / at_low["conventional_transcription"]
    )

    def rate(value: float) -> str:
        return f"{value:.2f}"

    def verdict(held: bool) -> str:
        """Whether a hypothesis held, decided by the figure and not by hand.

        Writing "met" into the basis column is how a results table comes to
        disagree with its own numbers. The threshold is stated here and the
        comparison is made against the measurement, so a run that falls short
        says so in the table it generates.
        """
        return "met" if held else "NOT MET"

    return [
        ("Contradiction resolution accuracy", "Quantitative",
         rate(scores[accept["H1"].metric]),
         f'H1 sets {accept["H1"].as_written} or above; '
         + verdict(accept["H1"].holds(scores[accept["H1"].metric]))),
        ("Critical information loss, overall", "Quantitative",
         rate(scores[accept["H2"].metric]),
         f'H2 sets {accept["H2"].as_written} or below; '
         + verdict(accept["H2"].holds(scores[accept["H2"].metric]))),
        ("Loss, conventional, default threshold", "Quantitative",
         rate(scores["loss_by_stratum"]["conventional_transcription"]),
         "NFR-09"),
        ("Loss, unconventional, default threshold", "Quantitative",
         rate(scores["loss_by_stratum"]["unconventional_transcription"]),
         "NFR-09"),
        ("Loss, conventional, one notch above", "Quantitative",
         rate(at_low["conventional_transcription"]),
         "NFR-08, NFR-09; the run stops at this setting"),
        ("Loss, unconventional, one notch above", "Quantitative",
         rate(at_low["unconventional_transcription"]),
         f"NFR-08, NFR-09; {disparity:.1f} times the conventional rate"),
        ("Duplicate reduction", "Quantitative",
         rate(scores["duplicate_reduction"]), "FR-03"),
        ("Noise pruning", "Quantitative",
         rate(scores["noise_pruning"]), "FR-05"),
        ("Claims left for review", "Quantitative",
         str(scores["needs_review"]),
         "FR-04; declining is the correct outcome, not a failure"),
        ("End-to-end latency, median of 3", "Quantitative",
         f"{kept['wall_seconds_median'] * 1000:.1f} ms",
         f"{kept['sessions']} sessions, {kept['claims']} claims"),
        ("Throughput", "Quantitative",
         f"{kept['sessions'] / kept['wall_seconds_median']:.0f} sessions/s",
         "derived from the median run"),
        ("Peak heap, median of 3", "Quantitative",
         f"{kept['peak_python_bytes_median'] / 1024:.0f} KiB",
         "tracemalloc; excludes the interpreter baseline"),
        ("Cost per session", "Quantitative (estimate)",
         f"{cost['currency']} {cost['cost_per_session']:.6f}",
         f"{cost['currency']} {cost['total_cost']:.4f} for"
         f" {cost['sessions']} sessions, rate card read"
         f" {cost['rate_retrieved']}"),
        ("Break-even", "Quantitative (estimate)",
         f"{cost[accept['H3'].metric]} sessions",
         f'H3 sets {accept["H3"].as_written} or fewer; '
         + verdict(accept["H3"].holds(cost[accept["H3"].metric]))),
        ("Queries improved", "Quantitative",
         f"{counts['improved']} of {comparison['queries']}",
         "FR-10, G1"),
        ("Queries unchanged", "Quantitative",
         str(counts["unchanged"]), "FR-10"),
        ("Queries deferred", "Quantitative",
         str(counts["deferred"]), "FR-10, FR-04"),
        ("Queries degraded", "Quantitative",
         str(counts["degraded"]),
         "FR-10; every one a pruned item, with a tombstone"),
        ("Deletions without a record", "Quantitative",
         str(comparison["unaccounted"]),
         "FR-06, NFR-04; must be zero"),
        ("Output legibility", "Qualitative",
         "3 of 4 met, 1 partly",
         "self-assessment against four criteria; see below"),
    ]


LEGIBILITY = """## Output legibility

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
"""


def main() -> int:
    BASELINES.mkdir(parents=True, exist_ok=True)
    work = BASELINES / "_runs"
    work.mkdir(exist_ok=True)

    kept = repeat("none", work)
    lost = repeat("low", work)

    (BASELINES / f"{FIXTURE}-threshold-none.json").write_text(
        json.dumps(kept, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (BASELINES / f"{FIXTURE}-threshold-low.json").write_text(
        json.dumps(lost, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    for stale in work.glob("*.json"):
        stale.unlink()
    work.rmdir()

    table = rows(kept, lost)

    csv = ["metric,kind,value,basis"]
    csv += [
        ",".join(f'"{cell}"' for cell in row) for row in table
    ]
    (ROOT / "results" / "summary.csv").write_text(
        "\n".join(csv) + "\n", encoding="utf-8"
    )

    widths = [max(len(row[i]) for row in table) for i in range(4)]
    header = ("Metric", "Kind", "Value", "Basis")
    widths = [max(widths[i], len(header[i])) for i in range(4)]
    lines = [
        f"# Results: {FIXTURE}",
        "",
        f"One hundred planted items across {kept['sessions']} sessions, which"
        f" yield {kept['claims']} candidate claims.",
        "",
        f"Timing and memory are the median of {REPEATS} runs. Every other"
        f" figure was identical across all {REPEATS}; the generator compares"
        " them and refuses to write a table if any of them moved, because a"
        " figure that changes between identical runs measures nothing.",
        "",
        "Cost is an estimate, not a billing. Token counts come from a"
        " four-characters-per-token approximation, prices from the published"
        f" rate card read on {kept['cost']['rate_retrieved']}, and no provider"
        " call has been made.",
        "",
        "| " + " | ".join(
            name.ljust(widths[i]) for i, name in enumerate(header)
        ) + " |",
        "| " + " | ".join("-" * widths[i] for i in range(4)) + " |",
    ]
    lines += [
        "| " + " | ".join(
            cell.ljust(widths[i]) for i, cell in enumerate(row)
        ) + " |"
        for row in table
    ]
    lines += ["", LEGIBILITY]
    (ROOT / "results" / "summary.md").write_text(
        "\n".join(lines), encoding="utf-8"
    )

    print(f"wrote summary.csv and summary.md, {len(table)} rows")
    print(f"baselines in {BASELINES.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
