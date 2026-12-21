# Shared test fixtures, and the record of which level every test declared.
"""Shared pytest fixtures, and level collection for FR-14.

Every test carries exactly one level marker. The hook below records what each
one declared so that a test can assert the invariant rather than a hand-counted
total: a count written down here would be wrong the first time a test is added,
and a level table nobody can check is a claim rather than evidence.
"""

from pathlib import Path

import pytest

from fixture_store import FixtureStore

REPO_ROOT = Path(__file__).resolve().parents[1]

LEVELS = ("unit", "integration", "system", "acceptance")

# node id -> the level markers it carries. Filled during collection.
declared_levels: dict[str, tuple[str, ...]] = {}


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items):
    """Record each test's level before -m deselection removes any of them.

    tryfirst, because the marker plugin drops deselected items in this same
    hook. Running after it would make the record depend on how pytest was
    invoked, and the invariant is a property of the suite, not of one command.
    """
    declared_levels.clear()
    for item in items:
        declared_levels[item.nodeid] = tuple(
            m.name for m in item.iter_markers() if m.name in LEVELS
        )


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
