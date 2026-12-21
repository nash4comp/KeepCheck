# Checks that the suite's own test-level claim is true: one level per test, no gaps.
"""Test levels (FR-14), checked against the suite rather than asserted about it.

Part A of the Unit 7 brief asks for integration, system and acceptance testing.
Naming levels in a report is free; what makes the naming evidence is that every
test declares one and that nothing escapes the count. These tests fail if a new
test file is added without a level, if a file carries two, or if the names in
pytest.ini drift from the names the collector recognises.

Nothing here hard-codes a total. A written-down count is wrong the moment a test
is added, and would turn a live invariant into a number someone has to remember
to edit.
"""

from __future__ import annotations

import configparser

import pytest

from conftest import LEVELS, declared_levels

# Test level: the subject is agreement between the suite and its own level table (FR-14).
pytestmark = pytest.mark.system


def test_every_test_declares_exactly_one_level():
    wrong = {node: levels for node, levels in declared_levels.items() if len(levels) != 1}
    assert not wrong, f"tests without exactly one level marker: {wrong}"


def test_the_levels_account_for_the_whole_suite():
    """The four counts sum to the collected total, with nothing left over."""
    counts = {level: 0 for level in LEVELS}
    for levels in declared_levels.values():
        for level in levels:
            counts[level] += 1
    assert sum(counts.values()) == len(declared_levels)


def test_every_level_name_is_registered_in_the_configuration(repo_root):
    """pytest.ini and the collector must agree on what the levels are called.

    --strict-markers already rejects an unregistered marker. This catches the
    other direction: a level renamed in the ini and left stale in conftest.
    """
    parser = configparser.ConfigParser()
    parser.read(repo_root / "pytest.ini", encoding="utf-8")
    registered = {
        line.split(":", 1)[0].strip()
        for line in parser["pytest"]["markers"].strip().splitlines()
        if line.strip()
    }
    assert registered == set(LEVELS)


def test_the_suite_reaches_more_than_one_level():
    """A suite marked entirely as one level would satisfy the invariant and say nothing."""
    reached = {level for levels in declared_levels.values() for level in levels}
    assert len(reached) > 1
