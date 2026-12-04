# Fixture Store tests (M2): label isolation must be enforced by code, not by convention.
"""Fixture Store tests (M2), guarding NFR-06."""

import pytest

from fixture_store import LabelAccessDenied


def test_pipeline_cannot_read_labels(store):
    """The pipeline identity must fail when it reaches for the label store.

    The label file is asserted to exist first. Without that assertion the test
    would also pass if the labels were simply absent, which would prove nothing
    about access separation.
    """
    label_file = store.labels_dir / "sample-001.labels.json"
    assert label_file.exists(), "the pilot label set must be present"

    with pytest.raises(LabelAccessDenied):
        store.open_json(label_file)

    with pytest.raises(LabelAccessDenied):
        store.guard(store.labels_dir)


def test_transcript_fixture_is_readable(store):
    fixture = store.load_transcript_fixture("sample-001")
    assert fixture["fixture_id"] == "sample-001"
    assert fixture["caller_id"] == "caller-0007"
    assert len(fixture["sessions"]) == 3


def test_fixture_carries_no_label_field(store):
    """The transcript schema carries no class or stratum field (contract 3)."""
    fixture = store.load_transcript_fixture("sample-001")
    forbidden = {"class", "stratum", "expected", "planted"}
    assert not forbidden & set(fixture)
    for session in fixture["sessions"]:
        assert not forbidden & set(session)


def test_list_fixture_ids(store):
    assert store.list_fixture_ids() == ["sample-001"]
