# 테스트 공용 픽스처. 저장소 루트와 픽스처 저장소 인스턴스를 제공한다.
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
