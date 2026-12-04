# Shared test fixtures: the repository root and a Fixture Store instance.
"""Shared pytest fixtures."""

from pathlib import Path

import pytest

from fixture_store import FixtureStore

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture
def store() -> FixtureStore:
    return FixtureStore(REPO_ROOT)
