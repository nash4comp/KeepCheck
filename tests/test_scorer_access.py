# Scorer access tests (M2, white box): the label store opens for one identity only.
"""Label access separation tests (M2 and M8), guarding NFR-06.

White box, because the thing under test is not an outcome but a credential.
A pipeline able to read which items are marked must_keep would protect
exactly those and void the loss measurement, so the separation has to be
enforced by code rather than by anyone's care.

Both directions are asserted. A test that only checks the refusal would pass
on a store that refused everyone, which would prove the measurement
impossible rather than protected.
"""

import pytest

from fixture_store import PIPELINE, SCORER, FixtureStore, LabelAccessDenied

# Test level: the subject is one module's refusal to serve the wrong identity (FR-14).
pytestmark = pytest.mark.unit


def label_file(store):
    """The pilot label file, asserted present so a refusal cannot be absence."""
    path = store.labels_dir / "sample-001.labels.json"
    assert path.exists(), "the pilot label set must be present"
    return path


def test_the_pipeline_identity_is_refused_the_label_store(store):
    """The default identity cannot open a label path, by file or by directory."""
    with pytest.raises(LabelAccessDenied):
        store.open_json(label_file(store))

    with pytest.raises(LabelAccessDenied):
        store.guard(store.labels_dir)


def test_the_scorer_identity_may_read_the_label_store(repo_root):
    """The scorer identity opens the same path the pipeline was refused."""
    scoring_store = FixtureStore(repo_root, identity=SCORER)
    labels = scoring_store.load_label_fixture("sample-001")

    assert labels["fixture_id"] == "sample-001"
    assert [entry["class"] for entry in labels["planted"]] == [
        "contradiction",
        "duplicate",
        "noise",
        "must_keep",
    ]


def test_the_default_identity_is_the_pipeline(repo_root):
    """Omitting the identity gives the restricted one, not the privileged one.

    The default decides what an unreviewed line of code gets. If it were the
    scorer, forgetting the argument would quietly grant label access, and
    nothing in a passing test run would say so.
    """
    assert FixtureStore(repo_root).identity == PIPELINE
    assert PIPELINE != SCORER


def test_an_unknown_identity_is_refused(repo_root):
    """A misspelled identity fails at construction rather than at a read.

    Failing late would mean a store built with identity="scoring" behaving as
    some third thing. The name is checked where it is given.
    """
    with pytest.raises(ValueError) as refusal:
        FixtureStore(repo_root, identity="scoring")

    assert "scoring" in str(refusal.value)


def test_the_scorer_identity_still_reads_transcripts(repo_root):
    """Granting label access does not take transcript access away."""
    scoring_store = FixtureStore(repo_root, identity=SCORER)

    assert scoring_store.load_transcript_fixture("sample-001")["caller_id"] == (
        "caller-0007"
    )
