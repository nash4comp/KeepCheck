# Fixture Store tests (M2): label isolation must be enforced by code, not by convention.
"""Fixture Store tests (M2), guarding NFR-06."""

import pytest

from fixture_store import LabelAccessDenied

# Test level: the subject is one module's identity gate and path resolution (FR-14).
pytestmark = pytest.mark.unit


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
    """Discovery finds every transcript fixture and returns ids in sorted order.

    Sorted order is the contract rather than an accident: the stub serves
    sessions in timestamp order and a run has to be repeatable. The set is
    asserted by membership, not by equality, because the fixture set grows as
    the measurement fixture is authored and a literal list would have to be
    edited every time without testing anything more.
    """
    fixture_ids = store.list_fixture_ids()
    assert fixture_ids == sorted(fixture_ids)
    assert {"sample-001", "sample-002"}.issubset(fixture_ids)
