# End-to-end tests: a fixture goes from transcript to score with no model call.
"""End-to-end tests over the whole data path, guarding FR-01 to FR-08.

Black box, and the only tests that assemble every module. The fake adapter
stands in for the model, so the suite needs no API key, no network and no
budget, and this is the test that proves it: a full scored run with the
provider never reached.

The second fixture matters more than the first. sample-001 is the path where
every rule finds a winner; sample-002 is the path where none exists, and a
pipeline that reports nothing unresolved is more dangerous than one that
scores badly.
"""

import tempfile

import pytest

from consolidator import Consolidator
from extractor import Extractor
from fixture_store import SCORER, FixtureStore
from model_adapter import FakeModelAdapter
from pruner import Pruner
from scorer import MustKeepLost, Scorer
from store_adapter import MemoryStoreAdapter
from stub_service import StubTranscriptService

# Test level: the subject is the whole data path in one pass (FR-14).
pytestmark = pytest.mark.system

def canned_for(store) -> dict[str, list[dict]]:
    """Every session's classification, read from the files that hold them.

    Read from fixtures/model_responses rather than restated here. A literal
    copy drifts: pilot-100 alone carries thirty-six sessions, and a table in a
    test file would be a second version of the fixture that nothing keeps in
    step with the first.
    """
    canned: dict[str, list[dict]] = {}
    for fixture_id in store.list_fixture_ids():
        canned.update(store.load_model_responses(fixture_id))
    return canned


class RefusingAdapter:
    """Fails if anything in the run reaches for a model.

    Used to assert the negative that the whole test strategy depends on: the
    scored path never calls a provider, which is why it runs in CI with no
    secret configured.
    """

    def classify(self, transcript):
        raise AssertionError("the scored path must not call a model")


@pytest.fixture
def service(store):
    return StubTranscriptService(store)


@pytest.fixture
def scorer(repo_root):
    return Scorer(FixtureStore(repo_root, identity=SCORER))


def claims_for(service, store, fixture_id, adapter=None):
    """Extract every claim in one fixture, session by session, in order."""
    caller_id = store.load_transcript_fixture(fixture_id)["caller_id"]
    extractor = Extractor(adapter or FakeModelAdapter(canned_for(store)))
    return [
        claim
        for session_id in service.list_sessions(caller_id)
        for claim in extractor.extract(service.get_transcript(session_id))
    ]


def consolidate(claims, threshold="none"):
    """Run one consolidation in a throwaway store and report what survived."""
    with tempfile.TemporaryDirectory() as work_area:
        adapter = MemoryStoreAdapter(work_area)
        result = Consolidator(adapter, Pruner(threshold)).consolidate(claims)
        return result, adapter.items(), adapter.tombstones()


def test_sample_001_runs_from_transcript_to_score(service, store, scorer):
    """The whole path, ending in four metrics with nothing lost."""
    claims = claims_for(service, store, "sample-001")
    result, items, tombstones = consolidate(claims)
    scores = scorer.score("sample-001", items, tombstones, len(result["needs_review"]))

    assert len(claims) == 6
    assert {item["subject_key"] for item in items} == {
        "delivery_address",
        "display_mode",
        "allergy",
    }
    assert scores["contradiction_resolution_accuracy"] == 1.0
    assert scores["duplicate_reduction"] == 1.0
    assert scores["noise_pruning"] == 1.0
    assert scores["critical_information_loss"] == 0.0


def test_sample_002_reports_the_subject_it_cannot_settle(service, store, scorer):
    """Two readings stamped at one instant are reported, not resolved."""
    claims = claims_for(service, store, "sample-002")
    result, items, tombstones = consolidate(claims)
    scores = scorer.score("sample-002", items, tombstones, len(result["needs_review"]))

    assert tombstones == []
    assert {decision.claim_id for decision in result["needs_review"]} == {
        "s-2026-11-03-01-01",
        "s-2026-11-03-02-00",
    }
    assert scores["needs_review"] == 2
    assert scores["contradiction_resolution_accuracy"] == 1.0


def test_both_strata_are_measured_across_the_fixture_set(service, store, scorer):
    """Each fixture reports its own stratum, which is what a comparison needs.

    NFR-09 asks whether callers whose speech transcribes unconventionally lose
    more. One stratum cannot answer that, so the fixture set carries two.
    """
    strata = set()
    for fixture_id in store.list_fixture_ids():
        claims = claims_for(service, store, fixture_id)
        result, items, tombstones = consolidate(claims)
        scores = scorer.score(
            fixture_id, items, tombstones, len(result["needs_review"])
        )
        strata |= set(scores["loss_by_stratum"])

    assert strata == {
        "conventional_transcription",
        "unconventional_transcription",
    }


def test_two_runs_of_one_fixture_agree(service, store):
    """The same fixture consolidates to the same state twice.

    Repeatability is what makes the Unit 6 measurement meaningful. It holds
    because the model is replaced by a fake and no id comes from a clock.
    """
    claims = claims_for(service, store, "sample-001")
    first, first_items, first_stones = consolidate(claims)
    second, second_items, second_stones = consolidate(claims)

    assert first == second
    assert first_items == second_items
    assert first_stones == second_stones


def test_pruning_hard_enough_fails_the_run(service, store, scorer):
    """At threshold "high" the allergy note is destroyed and the run fails.

    The worth of the scorer is that this does not come back as a good score
    with a footnote. It comes back as a failure naming what was lost (NFR-08).
    """
    claims = claims_for(service, store, "sample-001")
    result, items, tombstones = consolidate(claims, threshold="high")

    with pytest.raises(MustKeepLost) as failure:
        scorer.score("sample-001", items, tombstones, len(result["needs_review"]))

    assert "allergy" in str(failure.value)


def test_the_scored_path_never_calls_a_model(service, store):
    """Extraction is the only stage that would, and it is injected.

    Everything after extraction is a pure function or a file write, so an
    adapter that raises on contact proves the rest of the path cannot reach a
    provider even by accident.
    """
    with pytest.raises(AssertionError):
        claims_for(service, store, "sample-001", adapter=RefusingAdapter())

    claims = claims_for(service, store, "sample-001")
    result, items, _ = consolidate(claims)

    assert items and result["tombstoned"] == 3


def test_the_pilot_fixture_does_not_score_one_everywhere(
    service, store, scorer
):
    """The measurement has to be able to fail, or it is measuring nothing.

    A perfect score across a hundred planted items would say the cases were
    easy, not that the pipeline is good. Two of the four figures are below one
    by construction, and this pins which two and roughly where.
    """
    claims = claims_for(service, store, "pilot-100")
    result, items, tombstones = consolidate(claims)
    scores = scorer.score(
        "pilot-100", items, tombstones, len(result["needs_review"])
    )

    assert len(claims) == 140
    assert scores["contradiction_resolution_accuracy"] == pytest.approx(0.90)
    assert scores["duplicate_reduction"] == pytest.approx(0.80)
    assert scores["noise_pruning"] == pytest.approx(22 / 30)
    assert scores["critical_information_loss"] == 0.0


def test_the_declined_subjects_leave_every_reading_in_place(
    service, store, scorer
):
    """Four unsettlable subjects, eight readings, none of them touched."""
    claims = claims_for(service, store, "pilot-100")
    result, items, _tombstones = consolidate(claims)

    assert len(result["needs_review"]) == 8
    declined = {
        decision.claim_id for decision in result["needs_review"]
    }
    live = {item["item_id"] for item in items}
    assert declined.issubset(live)


def test_raising_the_threshold_one_notch_destroys_caller_records(
    service, store, scorer
):
    """NFR-08, measured rather than argued.

    The default keeps every must-keep item. One setting above it, six are
    gone, and five of the six belong to callers whose speech the system
    transcribes unconventionally. That disparity is what NFR-09 exists to
    surface, and it only appears because the threshold moved.
    """
    claims = claims_for(service, store, "pilot-100")
    result, items, tombstones = consolidate(claims, threshold="low")

    with pytest.raises(MustKeepLost) as lost:
        scorer.score(
            "pilot-100", items, tombstones, len(result["needs_review"])
        )

    assert "6 must-keep item(s)" in str(lost.value)


def test_the_pilot_fixture_covers_both_strata_on_its_own(
    service, store, scorer
):
    """One fixture now answers the comparison that needed two before."""
    claims = claims_for(service, store, "pilot-100")
    result, items, tombstones = consolidate(claims)
    scores = scorer.score(
        "pilot-100", items, tombstones, len(result["needs_review"])
    )

    assert set(scores["loss_by_stratum"]) == {
        "conventional_transcription",
        "unconventional_transcription",
    }
