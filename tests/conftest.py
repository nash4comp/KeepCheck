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


@pytest.fixture
def claim():
    """Return a factory for one candidate claim, shaped as the extractor emits.

    Every field carries a default so that a test states only the premise it is
    about. A test that has to spell out eight keys to say "two claims, one
    timestamp apart" hides its own premise.
    """

    def build(
        claim_id: str,
        subject_key: str = "delivery_address",
        canonical_value: str = "delivery address is the home",
        session_timestamp: str = "2026-09-02T10:14:00Z",
        value: str | None = None,
        reuse_value: str = "high",
        source_session: str | None = None,
        confirmed: bool = False,
    ) -> dict:
        return {
            "claim_id": claim_id,
            "subject_key": subject_key,
            "value": canonical_value if value is None else value,
            "canonical_value": canonical_value,
            # The extractor derives the id as "<session id>-<position>", so
            # dropping the position recovers the session a claim came from.
            "source_session": source_session or claim_id[:-3],
            "session_timestamp": session_timestamp,
            "reuse_value": reuse_value,
            "trust": "untrusted_transcript",
            "confirmed": confirmed,
        }

    return build
