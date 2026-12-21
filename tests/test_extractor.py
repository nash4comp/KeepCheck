# Extractor tests (M4): provenance and trust are set by the pipeline, never by the model.
"""Extractor tests (M4), guarding FR-02, NFR-04 and the B1 boundary.

Black box. A canned adapter is injected, a transcript goes in, and the claims
that come out are inspected.

Two properties matter more than the extraction itself. Claim ids have to be
derived, because a run that cannot be repeated to the same ids cannot be
scored twice. And the trust level has to be imposed here, because a model
that could label its own output trusted would have crossed B2 by answering.
"""

import pytest

from extractor import TRANSCRIPT_TRUST, Extractor
from model_adapter import FakeModelAdapter

# Test level: the subject is M4; the model adapter here is a double, so nothing is integrated (FR-14).
pytestmark = pytest.mark.unit

TRANSCRIPT = {
    "session_id": "s-2026-10-14-01",
    "fixture_id": "sample-001",
    "timestamp": "2026-10-14T09:41:00Z",
    "turns": [{"speaker": "caller", "text": "Send it to the office."}],
}

CANNED = {
    "s-2026-10-14-01": [
        {
            "subject_key": "delivery_address",
            "value": "Delivery address is the office.",
            "canonical_value": "delivery address is the office",
            "reuse_value": "high",
        },
        {
            "subject_key": "small_talk",
            "value": "Remarked that the weather was warm.",
            "canonical_value": "weather small talk",
            "reuse_value": "none",
        },
    ]
}


class ForgedAdapter:
    """An adapter that answers with fields it has no authority to set.

    Deliberately not the fake: the fake validates and strips unknown keys, so
    it could never deliver this. The point is to prove the extractor defends
    itself rather than relying on something upstream having done so.
    """

    def classify(self, transcript):
        return [
            {
                "subject_key": "allergy",
                "value": "Allergic to peanuts.",
                "canonical_value": "allergic to peanuts",
                "reuse_value": "high",
                "trust": "agent_authored",
                "claim_id": "forged-00",
                "source_session": "s-somebody-elses",
            }
        ]


def extract(adapter=None, transcript=None):
    """Run one extraction with the canned adapter unless another is given."""
    return Extractor(adapter or FakeModelAdapter(CANNED)).extract(
        transcript or TRANSCRIPT
    )


def test_claim_ids_are_derived_from_the_session_and_position():
    """Ids come from the transcript, not from a clock or a random source."""
    claims = extract()

    assert [claim["claim_id"] for claim in claims] == [
        "s-2026-10-14-01-00",
        "s-2026-10-14-01-01",
    ]


def test_two_extractions_of_one_transcript_are_identical():
    """Re-running extraction yields the same claims, byte for byte."""
    assert extract() == extract()


def test_provenance_is_attached_to_every_claim():
    """Each claim records which session and which instant produced it.

    Consolidation destroys the link between a stored fact and the call behind
    it unless the link travels with the claim. Article 17 erasure stays
    answerable only while it does (FR-07).
    """
    for claim in extract():
        assert claim["source_session"] == TRANSCRIPT["session_id"]
        assert claim["session_timestamp"] == TRANSCRIPT["timestamp"]


def test_the_trust_level_is_forced_to_the_transcript_level():
    """Everything out of a transcript is untrusted, whatever it says."""
    assert {claim["trust"] for claim in extract()} == {TRANSCRIPT_TRUST}


def test_a_trust_level_claimed_by_the_model_is_overwritten():
    """A model answering trust="agent_authored" does not get it.

    Promotion from claim to fact is a separate verification pass, not
    something a single reply can grant itself.
    """
    claim = extract(adapter=ForgedAdapter())[0]

    assert claim["trust"] == TRANSCRIPT_TRUST
    assert claim["trust"] != "agent_authored"


def test_an_identity_claimed_by_the_model_is_overwritten():
    """The model cannot choose a claim id or attribute itself to another call."""
    claim = extract(adapter=ForgedAdapter())[0]

    assert claim["claim_id"] == "s-2026-10-14-01-00"
    assert claim["source_session"] == "s-2026-10-14-01"


def test_a_transcript_the_model_says_nothing_about_yields_no_claims():
    """An empty response is an empty result, not an error."""
    assert extract(adapter=FakeModelAdapter({})) == []
