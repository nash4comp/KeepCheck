# Builds the test summary report from what pytest actually collected and ran.
"""Produce results/test-summary.md from live pytest runs.

Run it from the repository root:

    python tools/make_test_summary.py

Part A of the Unit 7 brief asks for a test summary report: objectives, scope,
test cases, procedures, results. Writing those counts by hand is how a test
report comes to describe a suite that no longer exists. Every number here is
read from pytest, and the script refuses to write a report whose level counts
do not account for the whole suite, in the same way tools/make_summary.py
refuses to write a results table whose repetitions disagreed.

The coverage run takes about a minute. That is the price of a report that
cannot be wrong about its own figures.
"""

from __future__ import annotations

import collections
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from acceptance import criteria  # noqa: E402

DESTINATION = ROOT / "results" / "test-summary.md"
BASELINE = ROOT / "results" / "baselines" / "pilot-100-threshold-none.json"
FIXTURE = "pilot-100"

LEVELS = ("unit", "integration", "system", "acceptance")

OBJECTIVE = {
    "unit": "One module's own logic, with collaborators supplied as doubles or"
            " plain values. A failure condemns that module and nothing else.",
    "integration": "A contract between two or more real modules. A failure means"
                   " the parts disagree about what they owe each other.",
    "system": "The delivered run, or an artifact shipped beside it: the entry"
              " point, the container definition, the specification, the fixture,"
              " the committed results. A failure condemns the whole.",
    "acceptance": "Whether the hypotheses registered in section 10 of the"
                  " architecture document hold. A failure means the system is"
                  " working and the project's claim about it is not.",
}

COLLECTED = re.compile(r"^(\d+)/(\d+) tests collected", re.MULTILINE)
TOTAL_ONLY = re.compile(r"^(\d+) tests collected", re.MULTILINE)
COVERAGE = re.compile(r"^TOTAL\s+\d+\s+\d+\s+(\d+)%", re.MULTILINE)
OUTCOME = re.compile(r"^(\d+) (passed|failed)(?:, (\d+) (passed|failed))?", re.MULTILINE)


def pytest(*args: str) -> str:
    """Run pytest in the repository root and return its output."""
    result = subprocess.run(
        [sys.executable, "-m", "pytest", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    return result.stdout + result.stderr


def collect(level: str | None) -> tuple[int, dict[str, int]]:
    """How many tests a level holds, and how they fall across files."""
    args = ["--collect-only", "-q"]
    if level:
        args += ["-m", level]
    out = pytest(*args)

    match = COLLECTED.search(out) if level else TOTAL_ONLY.search(out)
    if not match:
        raise ValueError(f"could not read a count from pytest for level {level!r}")
    count = int(match.group(1))

    per_file = collections.Counter(
        line.split("::", 1)[0]
        for line in out.splitlines()
        if line.startswith("tests/") and "::" in line
    )
    if sum(per_file.values()) != count:
        raise ValueError(
            f"level {level!r}: pytest reported {count} but the node ids list"
            f" {sum(per_file.values())}"
        )
    return count, dict(per_file)


def verdicts() -> list[tuple[str, str, str, str]]:
    """Each hypothesis, its threshold, the measured figure, and whether it held."""
    record = json.loads(BASELINE.read_text(encoding="utf-8"))
    scores = record["scores"][FIXTURE]
    cost = record["cost"]
    rows = []
    for hypothesis_id, criterion in sorted(criteria().items()):
        source = cost if criterion.metric in cost else scores
        measured = source[criterion.metric]
        shown = f"{measured:.2f}" if isinstance(measured, float) else str(measured)
        rows.append((
            hypothesis_id,
            f"{criterion.metric} {criterion.operator} {criterion.as_written}",
            shown,
            "met" if criterion.holds(float(measured)) else "NOT MET",
        ))
    return rows


def main() -> int:
    total, _ = collect(None)
    by_level: dict[str, tuple[int, dict[str, int]]] = {
        level: collect(level) for level in LEVELS
    }

    accounted = sum(count for count, _ in by_level.values())
    if accounted != total:
        print(
            f"refusing to write: the four levels hold {accounted} tests but the"
            f" suite collected {total}. A test carrying no level, or two, makes"
            f" the table below a claim rather than a count.",
            file=sys.stderr,
        )
        return 1

    run = pytest("-q", "--cov=src", "--cov-report=term")
    coverage = COVERAGE.search(run)
    outcome = OUTCOME.search(run)
    if not coverage or not outcome:
        print("refusing to write: could not read the run's outcome", file=sys.stderr)
        return 1
    tally = dict(
        zip(outcome.group(2, 4), outcome.group(1, 3))
    )
    failed = int(tally.get("failed") or 0)
    if failed:
        print(
            f"refusing to write: {failed} test(s) failed. This file is kept"
            " under results/, which holds the measurement that backs a"
            " release, and a report of a broken run is not that. Fix what is"
            " failing and run this again; the copy already committed stays"
            " where it is until then.",
            file=sys.stderr,
        )
        return 1

    files = sorted({name for _, per_file in by_level.values() for name in per_file})
    level_of = {
        name: level
        for level, (_, per_file) in by_level.items()
        for name in per_file
    }

    out: list[str] = [
        "# Test summary report",
        "",
        "Generated by `tools/make_test_summary.py`. Every count comes from"
        " pytest; none is written by hand. The generator refuses to write"
        " this file if the four level counts do not account for the whole"
        " suite, or if any test failed: a committed report describes a"
        " baseline, and a run with failures is not one.",
        "",
        "## 1. Objectives",
        "",
        "The suite is organized by module. Each test additionally declares one"
        " of four levels (FR-14), so that the levels can be counted rather than"
        " asserted. A file's level is the level of its subject: the thing the"
        " file exists to test. Collaborators serve that subject whether they"
        " are real or doubled.",
        "",
        "| Level | Count | What a failure at this level means |",
        "| ----- | ----- | ---------------------------------- |",
    ]
    for level in LEVELS:
        out.append(f"| {level} | {by_level[level][0]} | {OBJECTIVE[level]} |")
    out += [
        f"| **Total** | **{total}** | |",
        "",
        "## 2. Scope",
        "",
        "### Tested",
        "",
        "Every module in `src/`, the pipeline end to end, the container"
        " definition, agreement between the code and the architecture"
        " document, the committed results table, the classification report,"
        " the fixture the measurement rests on, reproducibility across"
        " processes and hash seeds, and the three registered hypotheses.",
        "",
        "### Not tested",
        "",
        "**No provider call is made.** The measurement runs on"
        " `FakeModelAdapter` over `fixtures/model_responses`, and no test"
        " reaches a network. This is a decision, recorded in section 6 of the"
        " architecture document: a live call would put a round trip inside the"
        " measurement, so figures would stop being reproducible from the README"
        " (NFR-07), continuous integration would need a credential it does"
        " without (NFR-05), and the suite would bill a provider on every run."
        " What it costs is that no classification accuracy against a real"
        " provider has been measured;"
        " `results/classification.md` reports instead how far the stand-in"
        " classifications diverge from the planted labels.",
        "",
        "**Timing and memory are measured on the host, not in the container.**"
        " The container job proves the image builds and the suite passes inside"
        " it; it is not a performance baseline.",
        "",
        "**Per-item contradiction outcomes are not exposed.** The scorer tallies"
        " by class, so the two contradictions behind the 0.90 rate are not"
        " identified. See `results/classification.md`.",
        "",
        "## 3. Test cases",
        "",
        "| File | Level | Cases |",
        "| ---- | ----- | ----- |",
    ]
    for name in files:
        level = level_of[name]
        out.append(f"| `{name}` | {level} | {by_level[level][1][name]} |")
    out += [
        f"| **{len(files)} files** | | **{total}** |",
        "",
        "## 4. Procedures",
        "",
        "| Command | What it runs |",
        "| ------- | ------------ |",
        "| `pytest` | the whole suite |",
        "| `pytest -m unit` | one level; likewise `integration`, `system`,"
        " `acceptance` |",
        '| `pytest -m "not acceptance"` | everything except the hypotheses, for'
        " work in which one is legitimately in question |",
        "| `pytest --cov=src --cov-report=term-missing` | the suite with"
        " coverage |",
        "",
        "`pytest.ini` registers the four markers and sets `--strict-markers`,"
        " so an unregistered marker is an error rather than a silent typo."
        " Continuous integration runs the whole suite, acceptance included,"
        " with a coverage floor; the `not acceptance` selection is an escape"
        " hatch for local work and never for the pipeline. A second job builds"
        " the container image and runs the suite inside it.",
        "",
        "## 5. Results",
        "",
        "| Measure | Value |",
        "| ------- | ----- |",
        f"| Tests run | {total} |",
        f"| Outcome | {tally['passed']} passed, {failed} failed |",
        f"| Statement coverage of `src/` | {coverage.group(1)}% |",
        "",
        "### Hypotheses",
        "",
        "| Id | Threshold | Measured | Verdict |",
        "| -- | --------- | -------- | ------- |",
    ]
    for hypothesis_id, threshold, measured, verdict in verdicts():
        out.append(f"| {hypothesis_id} | {threshold} | {measured} | {verdict} |")
    out += [
        "",
        "Thresholds are read from section 10 of the architecture document and"
        " the figures from the committed baseline, so neither is restated here."
        " The verdicts are derived, which is why a shortfall would print as NOT"
        " MET rather than disappearing.",
        "",
        "### Failed cases",
        "",
        "Three defects were injected deliberately to produce failing output, and"
        " each was reverted immediately. They are not in the suite and the"
        " counts above do not include them. The captured output is submitted as"
        " an appendix.",
        "",
        "| Injected defect | Caught by | What it showed |",
        "| --------------- | --------- | -------------- |",
        "| contradiction resolution reversed | unit and acceptance | two levels"
        " catch one defect independently; H1 fell to 0.30 |",
        "| prune threshold raised one notch | system and acceptance | the run"
        " stops rather than scoring, and the loss is uneven between strata |",
        "| a citation to an undeclared requirement | traceability only | a defect"
        " no behavioural test can see; everything else still passed |",
        "",
    ]

    DESTINATION.write_text("\n".join(out), encoding="utf-8")
    print(f"wrote {DESTINATION.relative_to(ROOT)}, {total} tests, {coverage.group(1)}% coverage")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
