# Tests for FR-13: which claims earn the standing of fact, and which do not.
"""Promotion from claim to fact (FR-13).

The rule under test is a negative one as much as a positive one. Promotion is
not the default, and the tests that matter most here are the ones that assert
nothing happened: a claim repeated twice inside one call, a claim mentioned
once and never read back, a subject two sessions disagree about. A rule that
promoted everything would pass every positive test in this file.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from consolidator import FACT, Consolidator, promote_to_fact
from consolidator.rules import CORROBORATED
from extractor import Extractor
from fixture_store import FixtureStore
from model_adapter import FakeModelAdapter
from pruner import Pruner
from store_adapter import TRUST_LEVELS, MemoryStoreAdapter

# Test level: the subject is FR-13 crossing six real modules (FR-14).
pytestmark = pytest.mark.integration

TRANSCRIPT_TRUST = "untrusted_transcript"


# --- corroboration: two independent sessions ---------------------------


def test_two_sessions_saying_the_same_thing_promote(claim):
    claims = [
        claim("s-2026-03-02-01-00"),
        claim("s-2026-03-19-01-00"),
    ]

    promotions = promote_to_fact(claims)

    assert len(promotions) == 2
    assert {p.trust for p in promotions.values()} == {FACT}


def test_one_session_saying_it_twice_does_not_promote(claim):
    """Repetition inside one call is emphasis, not corroboration.

    This is the trap the rule exists to fail. A caller who says the same
    thing twice in one breath has not been checked against anything, and a
    rule that counted mentions rather than sessions would certify them.
    """
    claims = [
        claim("s-2026-03-02-01-00"),
        claim("s-2026-03-02-01-07"),
    ]

    assert promote_to_fact(claims) == {}


def test_two_sessions_disagreeing_do_not_promote(claim):
    """Two readings of one subject are a contradiction, not a confirmation."""
    claims = [
        claim("s-2026-03-02-01-00", canonical_value="the home"),
        claim("s-2026-03-19-01-00", canonical_value="the office"),
    ]

    assert promote_to_fact(claims) == {}


def test_three_sessions_are_counted_in_the_reason(claim):
    claims = [
        claim("s-2026-03-02-01-00"),
        claim("s-2026-03-19-01-00"),
        claim("s-2026-04-07-01-00"),
    ]

    reasons = {p.reason for p in promote_to_fact(claims).values()}

    assert reasons == {"corroborated by 3 independent sessions"}


def test_every_member_of_a_corroborated_reading_is_promoted(claim):
    """Standing must not depend on which copy survives a merge.

    Which of two identical readings keeps its id is an internal choice about
    ids. If only the survivor were promoted, the same transcript would yield
    a fact or a claim depending on an ordering the caller never saw.
    """
    claims = [
        claim("s-2026-03-02-01-00"),
        claim("s-2026-03-19-01-00"),
    ]

    promotions = promote_to_fact(claims)

    assert set(promotions) == {"s-2026-03-02-01-00", "s-2026-03-19-01-00"}


def test_different_subjects_are_never_corroborated_by_each_other(claim):
    claims = [
        claim("s-2026-03-02-01-00", subject_key="delivery_address"),
        claim("s-2026-03-19-01-00", subject_key="billing_address"),
    ]

    assert promote_to_fact(claims) == {}


# --- confirmation: read back and affirmed ------------------------------


def test_a_single_confirmed_statement_promotes(claim):
    claims = [claim("s-2026-03-02-01-00", confirmed=True)]

    promotions = promote_to_fact(claims)

    assert promotions["s-2026-03-02-01-00"].reason == (
        "read back and confirmed in s-2026-03-02-01"
    )


def test_a_single_unconfirmed_mention_stays_a_claim(claim):
    """The default. Most of what a caller says is neither repeated nor read
    back, and the distinction is worth nothing if it promotes anyway."""
    claims = [claim("s-2026-03-02-01-00")]

    assert promote_to_fact(claims) == {}


def test_corroboration_is_reported_over_confirmation(claim):
    """A claim with both routes open reports the stronger evidence.

    Corroboration is two sessions the project did not author agreeing.
    Confirmation is one readback. Where both hold, naming the readback would
    understate what the store can show.
    """
    claims = [
        claim("s-2026-03-02-01-00", confirmed=True),
        claim("s-2026-03-19-01-00"),
    ]

    reason = promote_to_fact(claims)["s-2026-03-02-01-00"].reason

    assert reason == "corroborated by 2 independent sessions"


def test_promotion_carries_the_subject_it_belongs_to(claim):
    claims = [claim("s-2026-03-02-01-00", confirmed=True)]

    promotion = promote_to_fact(claims)["s-2026-03-02-01-00"]

    assert promotion.subject_key == "delivery_address"
    assert promotion.claim_id == "s-2026-03-02-01-00"


def test_nothing_is_promoted_from_an_empty_run():
    assert promote_to_fact([]) == {}


# --- the model cannot promote anything ---------------------------------


SESSION = "s-2026-03-02-01"


def forged_response() -> dict[str, list[dict]]:
    """One canned response that tries to certify itself."""
    return {
        SESSION: [
            {
                "subject_key": "gate_code",
                "value": "the gate code is 4417",
                "canonical_value": "the gate code is 4417",
                "reuse_value": "high",
                "trust": FACT,
                "confirmed": True,
            }
        ]
    }


def test_the_boundary_strips_a_standing_the_model_invented():
    """B4. A key the model made up does not travel past the adapter.

    The schema names four keys. Anything else in the response is dropped
    there, so a forged standing never reaches the code that would have to
    overwrite it.
    """
    adapter = FakeModelAdapter(forged_response())

    returned = adapter.classify({"session_id": SESSION})

    assert set(returned[0]) == {
        "subject_key", "value", "canonical_value", "reuse_value"
    }


def test_a_model_cannot_label_its_own_output_a_fact():
    """B2. Standing is imposed downstream, whatever the response claimed.

    A model that could set this field would decide its own
    trustworthiness, and a poisoned response would arrive already
    certified.
    """
    adapter = FakeModelAdapter(forged_response())
    transcript = {"session_id": SESSION, "timestamp": "2026-03-02T09:00:00Z"}

    claims = Extractor(adapter).extract(transcript)

    assert claims[0]["trust"] == TRANSCRIPT_TRUST
    assert claims[0]["confirmed"] is False
    assert promote_to_fact(claims) == {}


def test_confirmation_comes_from_the_record_not_the_response(store):
    """The confirmation channel decides, and the model never sees it."""
    adapter = FakeModelAdapter(forged_response())
    transcript = {"session_id": SESSION, "timestamp": "2026-03-02T09:00:00Z"}
    extractor = Extractor(adapter, store.load_confirmations("promotion-08"))

    claims = extractor.extract(transcript)

    assert claims[0]["confirmed"] is True
    assert promote_to_fact(claims)[claims[0]["claim_id"]].trust == FACT


def test_a_confirmation_applies_only_to_its_own_session(store):
    """The record is keyed by session, so a readback in one call does not
    certify the same subject said in another."""
    confirmations = store.load_confirmations("promotion-08")

    assert confirmations["s-2026-03-02-01"] == ["gate_code"]
    assert "gate_code" not in confirmations.get("s-2026-03-19-01", [])


def test_a_fixture_without_the_record_confirms_nothing(store):
    """Every fixture written before FR-13 keeps working, and promotes
    nothing by the confirmation route."""
    assert store.load_confirmations("sample-001") == {}


def test_the_frozen_transcript_contract_carries_no_confirmation(store):
    """NFR-03. The 1.0.0 transcript contract was not reopened for FR-13.

    A transcript records what was said. Whether an agent read a statement
    back and checked it against a form is a fact held by another system, so
    it arrives in its own channel and every measurement taken under the
    frozen contract stands.
    """
    transcript = store.load_transcript_fixture("promotion-08")

    for session in transcript["sessions"]:
        assert "confirmed" not in session
        for turn in session["turns"]:
            assert set(turn) == {"speaker", "text"}


# --- what the store does with a promotion ------------------------------


def test_the_store_accepts_the_fact_standing():
    assert FACT in TRUST_LEVELS


def test_a_promoted_item_is_written_with_fact_standing(tmp_path, claim):
    adapter = MemoryStoreAdapter(tmp_path)
    claims = [
        claim("s-2026-03-02-01-00"),
        claim("s-2026-03-19-01-00"),
    ]

    Consolidator(adapter).consolidate(claims)

    kept = adapter.items()
    assert kept
    assert {item["trust"] for item in kept} == {FACT}


def test_a_buried_claim_is_not_promoted(tmp_path, claim):
    """An item being tombstoned has nothing to be promoted to."""
    adapter = MemoryStoreAdapter(tmp_path)
    claims = [
        claim("s-2026-03-02-01-00"),
        claim("s-2026-03-19-01-00"),
    ]

    result = Consolidator(adapter).consolidate(claims)

    assert result["tombstoned"] == 1
    assert len(result["promoted"]) == 1


def test_a_subject_left_for_review_is_not_promoted(tmp_path, claim):
    """A disputed subject is the opposite of settled enough to call a fact.

    Both readings here were confirmed in their own session, so the
    confirmation route is open to each, and the only thing holding the
    promotion back is that the run declined to settle the subject (FR-04).
    """
    adapter = MemoryStoreAdapter(tmp_path)
    stamp = "2026-11-03T09:00:00Z"
    claims = [
        claim(
            "s-2026-11-03-01-00",
            canonical_value="the home",
            session_timestamp=stamp,
            confirmed=True,
        ),
        claim(
            "s-2026-11-03-02-00",
            canonical_value="the office",
            session_timestamp=stamp,
            confirmed=True,
        ),
    ]

    result = Consolidator(adapter).consolidate(claims)

    assert len(result["needs_review"]) == 2
    assert result["promoted"] == []
    assert all(item["trust"] != FACT for item in adapter.items())


def test_an_unpromoted_claim_keeps_the_transcript_standing(tmp_path, claim):
    adapter = MemoryStoreAdapter(tmp_path)

    Consolidator(adapter).consolidate([claim("s-2026-03-02-01-00")])

    assert {item["trust"] for item in adapter.items()} == {TRANSCRIPT_TRUST}


# --- the planted fixture -----------------------------------------------


REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def promotion_run() -> dict:
    """Run promotion-08 end to end and report the standing of each subject."""
    store = FixtureStore(REPO_ROOT)
    adapter = FakeModelAdapter(store.load_model_responses("promotion-08"))
    extractor = Extractor(adapter, store.load_confirmations("promotion-08"))
    with tempfile.TemporaryDirectory() as work:
        memory = MemoryStoreAdapter(work)
        claims: list[dict] = []
        fixture = store.load_transcript_fixture("promotion-08")
        for session in fixture["sessions"]:
            claims += extractor.extract(session)
        result = Consolidator(memory, Pruner()).consolidate(claims)
        return {
            "standing": {
                item["subject_key"]: item["trust"] for item in memory.items()
            },
            "promoted": {p.subject_key for p in result["promoted"]},
        }


@pytest.fixture(scope="module")
def expected() -> list[dict]:
    path = REPO_ROOT / "fixtures" / "labels" / "promotion-08.labels.json"
    return json.loads(path.read_text(encoding="utf-8"))["promotion_expected"]


def test_the_fixture_plants_five_promotions_and_three_traps(expected):
    """Without the traps a rule that promoted everything would score full
    marks, so the fixture is only worth running if it holds both."""
    promote = {e["subject_key"] for e in expected if e["promoted"]}
    traps = {e["subject_key"] for e in expected if not e["promoted"]}

    assert len(promote) == 5
    assert len(traps) == 3
    assert promote & traps == set()


def test_the_run_promotes_exactly_what_was_planted(promotion_run, expected):
    promote = {e["subject_key"] for e in expected if e["promoted"]}

    assert promotion_run["promoted"] == promote


def test_every_planted_trap_stays_a_claim(promotion_run, expected):
    standing = promotion_run["standing"]

    for entry in expected:
        want = FACT if entry["promoted"] else TRANSCRIPT_TRUST
        assert standing[entry["subject_key"]] == want, entry["subject_key"]


def test_the_reason_matches_the_route_the_fixture_planted(expected):
    """Right answer for the right reason.

    A rule could promote the five correct subjects while crediting the wrong
    evidence, and the store would look identical. The route is recorded in
    the label file, so the reason the run gives is checked against it.
    """
    store = FixtureStore(REPO_ROOT)
    adapter = FakeModelAdapter(store.load_model_responses("promotion-08"))
    extractor = Extractor(adapter, store.load_confirmations("promotion-08"))
    claims: list[dict] = []
    fixture = store.load_transcript_fixture("promotion-08")
    for session in fixture["sessions"]:
        claims += extractor.extract(session)

    reasons = {
        promotion.subject_key: promotion.reason
        for promotion in promote_to_fact(claims).values()
    }

    for entry in expected:
        if not entry["promoted"]:
            assert entry["subject_key"] not in reasons
            continue
        reason = reasons[entry["subject_key"]]
        if entry["route"] == "corroboration":
            assert reason == CORROBORATED.format(count=entry["sessions"])
        else:
            assert reason.startswith("read back and confirmed in")


def test_the_run_reports_the_standing_of_every_subject():
    """FR-13 on screen: what was promoted and what deliberately was not."""
    out = subprocess.run(
        [sys.executable, "-I", "run_pipeline.py",
         "--fixtures", "promotion-08"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout

    assert "standing: 5 promoted to fact, 3 subjects still claims" in out
    assert "corroborated by 3 independent sessions" in out
    assert "read back and confirmed in s-2026-03-02-01" in out
    assert out.count("claim: not corroborated, not confirmed") == 3
