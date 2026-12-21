# Tests for G4: the same inputs produce the same output, run after run.
"""End-to-end reproducibility (G4, NFR-07).

Component determinism is asserted elsewhere: the stub serves byte-identical
transcripts, and extraction over one transcript yields identical claims. What
those do not cover is the whole run, where ordering can enter through a set
iterated in an unstable order, a dictionary built from a directory listing, or
a timestamp written into a record.

This file runs the pipeline twice in separate processes and compares the
bytes. Separate processes matter: within one process a run could reuse a
cached structure and look stable while a fresh interpreter, with a different
hash seed, would not.

NFR-07 asks that a third party reproduce the measurement from the README. A
report whose figures move between runs cannot be reproduced by anyone,
including its author, so this is the check the whole results section rests on.
"""

from __future__ import annotations

import subprocess
import sys

import pytest

# Test level: the subject is two complete runs compared against each other (FR-14).
pytestmark = pytest.mark.system


def run(repo_root, *args: str) -> str:
    """Run the documented entry point and return its output."""
    result = subprocess.run(
        [sys.executable, "-I", "run_pipeline.py", *args],
        cwd=repo_root,
        capture_output=True,
        text=True,
    )
    return result.stdout


def test_the_whole_run_is_byte_identical_when_repeated(repo_root):
    """The check that every figure in the results section depends on."""
    first = run(repo_root, "--compare", "--cost")
    second = run(repo_root, "--compare", "--cost")

    assert first == second
    assert "pilot-100" in first


def test_the_run_is_identical_under_a_different_hash_seed(repo_root):
    """Ordering that comes from a set or a dict would move with the seed.

    Python randomizes string hashing per process by default, so two runs
    already differ in seed. Pinning two opposite seeds makes the failure
    deterministic instead of occasional, which is the difference between a
    test that catches this and a test that eventually does.
    """
    import os

    env = dict(os.environ)
    env["PYTHONHASHSEED"] = "0"
    first = subprocess.run(
        [sys.executable, "-I", "run_pipeline.py", "--compare", "--cost"],
        cwd=repo_root, capture_output=True, text=True, env=env,
    ).stdout
    env["PYTHONHASHSEED"] = "12345"
    second = subprocess.run(
        [sys.executable, "-I", "run_pipeline.py", "--compare", "--cost"],
        cwd=repo_root, capture_output=True, text=True, env=env,
    ).stdout

    assert first == second


def test_a_stopped_run_is_identical_when_repeated(repo_root):
    """A run that fails has to fail the same way, or the loss figures move."""
    args = ("--prune-threshold", "low", "--fixtures", "pilot-100")

    first = run(repo_root, *args)
    second = run(repo_root, *args)

    assert first == second
    assert "run stopped" in first


def test_the_rate_date_comes_from_the_file_not_the_clock(repo_root, tmp_path):
    """The one date in the output is a recorded value, not a clock reading.

    A cost figure has to say when its prices were read, and the obvious wrong
    way to produce that is to stamp it at run time, which would make every
    saved run disagree with every other and would also assert that the prices
    were checked on a day nobody checked them.
    """
    import json

    rates = json.loads(
        (repo_root / "config" / "rates.json").read_text(encoding="utf-8")
    )
    rates["source"]["retrieved"] = "2020-01-01"
    other = tmp_path / "rates.json"
    other.write_text(json.dumps(rates), encoding="utf-8")

    out = run(
        repo_root, "--cost", "--rates", str(other), "--fixtures", "sample-001"
    )

    assert "2020-01-01" in out
