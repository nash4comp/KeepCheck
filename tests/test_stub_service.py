# Stub Transcript Service tests (M3): determinism, ordering and failure behavior of contract 1.0.0.
"""Stub Transcript Service tests (M3), guarding FR-01."""

import json
import shutil

import pytest

from fixture_store import FixtureStore
from stub_service import (
    MalformedFixture,
    SCHEMA_VERSION,
    SessionNotFound,
    StubTranscriptService,
)

# Test level: the subject is M3's transcript delivery (FR-14).
pytestmark = pytest.mark.unit

CONTRACT_KEYS = {
    "fixture_id",
    "schema_version",
    "caller_id",
    "session_id",
    "timestamp",
    "turns",
}


@pytest.fixture
def service(store):
    return StubTranscriptService(store)


@pytest.fixture
def isolated_fixture_root(tmp_path, repo_root):
    """A writable copy of the fixture tree, for the malformed-input cases."""
    transcripts = tmp_path / "fixtures" / "transcripts"
    transcripts.mkdir(parents=True)
    shutil.copy(
        repo_root / "fixtures" / "transcripts" / "sample-001.json",
        transcripts / "sample-001.json",
    )
    return tmp_path


def test_get_transcript_matches_the_contract_shape(service):
    transcript = service.get_transcript("s-2026-09-02-01")
    assert set(transcript) == CONTRACT_KEYS
    assert transcript["schema_version"] == SCHEMA_VERSION
    assert transcript["caller_id"] == "caller-0007"
    assert transcript["turns"][0]["speaker"] in ("caller", "agent")


def test_unknown_session_raises(service):
    with pytest.raises(SessionNotFound):
        service.get_transcript("s-does-not-exist")


def test_sessions_are_listed_in_ascending_timestamp_order(service):
    assert service.list_sessions("caller-0007") == [
        "s-2026-09-02-01",
        "s-2026-09-15-01",
        "s-2026-10-14-01",
    ]


def test_unknown_caller_is_an_empty_list_not_an_error(service):
    assert service.list_sessions("caller-9999") == []


def test_same_session_id_is_byte_identical(store):
    """Determinism across instances, not merely within one (contract 4)."""
    first = StubTranscriptService(store).get_transcript("s-2026-10-14-01")
    second = StubTranscriptService(store).get_transcript("s-2026-10-14-01")
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


def test_mutating_a_returned_transcript_does_not_affect_the_next_caller(service):
    transcript = service.get_transcript("s-2026-09-02-01")
    transcript["turns"].clear()
    assert service.get_transcript("s-2026-09-02-01")["turns"]


def test_wrong_schema_version_fails_the_run(isolated_fixture_root):
    path = isolated_fixture_root / "fixtures" / "transcripts" / "sample-001.json"
    fixture = json.loads(path.read_text(encoding="utf-8"))
    fixture["schema_version"] = "0.1.0"
    path.write_text(json.dumps(fixture), encoding="utf-8")

    with pytest.raises(MalformedFixture):
        StubTranscriptService(FixtureStore(isolated_fixture_root))


def test_unknown_speaker_fails_the_run(isolated_fixture_root):
    path = isolated_fixture_root / "fixtures" / "transcripts" / "sample-001.json"
    fixture = json.loads(path.read_text(encoding="utf-8"))
    fixture["sessions"][0]["turns"][0]["speaker"] = "system"
    path.write_text(json.dumps(fixture), encoding="utf-8")

    with pytest.raises(MalformedFixture):
        StubTranscriptService(FixtureStore(isolated_fixture_root))


def test_naive_timestamp_fails_the_run(isolated_fixture_root):
    """A timestamp with no zone would make the ordering signal ambiguous."""
    path = isolated_fixture_root / "fixtures" / "transcripts" / "sample-001.json"
    fixture = json.loads(path.read_text(encoding="utf-8"))
    fixture["sessions"][0]["timestamp"] = "2026-09-02T10:14:00"
    path.write_text(json.dumps(fixture), encoding="utf-8")

    with pytest.raises(MalformedFixture):
        StubTranscriptService(FixtureStore(isolated_fixture_root))
