# Model Adapter tests (B4): a model response is untrusted until it matches the schema.
"""Model Adapter tests (B4), guarding NFR-04 and NFR-05.

Black box. Each test hands the adapter a response and checks what comes back
or which refusal is raised, without reaching inside.

A model reply arrives from a transcript the project did not author, so it is
treated as input from the outside: validated at the edge, stripped to the
keys the pipeline knows, and refused loudly rather than carried toward a
durable write (B2).
"""

import pytest

from model_adapter import (
    CLAIM_KEYS,
    ApiModelAdapter,
    FakeModelAdapter,
    ModelAdapter,
    SchemaViolation,
    validate_claims,
)

# Test level: the subject is the B4 boundary object itself (FR-14).
pytestmark = pytest.mark.unit

WELL_FORMED = {
    "subject_key": "delivery_address",
    "value": "Delivery address is the office.",
    "canonical_value": "delivery address is the office",
    "reuse_value": "high",
}


def without(key):
    """The well-formed claim minus one key."""
    return {name: value for name, value in WELL_FORMED.items() if name != key}


def test_a_response_that_is_not_a_list_is_refused():
    """A single object where a list was specified aborts the run."""
    with pytest.raises(SchemaViolation) as refusal:
        validate_claims(WELL_FORMED)

    assert "dict" in str(refusal.value)


def test_a_claim_that_is_not_an_object_is_refused():
    """A string inside the list is named by its position."""
    with pytest.raises(SchemaViolation) as refusal:
        validate_claims([WELL_FORMED, "delivery address"])

    assert "claim 1" in str(refusal.value)


@pytest.mark.parametrize("missing", CLAIM_KEYS)
def test_a_missing_key_is_named_in_the_refusal(missing):
    """Every required key is required, and the message says which one is gone.

    Parameterized over CLAIM_KEYS so that adding a key to the schema without
    validating it fails here rather than silently.
    """
    with pytest.raises(SchemaViolation) as refusal:
        validate_claims([without(missing)])

    assert missing in str(refusal.value)


@pytest.mark.parametrize("blank", ["", "   "])
def test_a_blank_text_field_is_refused(blank):
    """An empty or whitespace subject key is not a subject key."""
    with pytest.raises(SchemaViolation):
        validate_claims([{**WELL_FORMED, "subject_key": blank}])


def test_a_text_field_of_the_wrong_type_is_refused():
    """A number where a reading was specified aborts rather than stringifies."""
    with pytest.raises(SchemaViolation):
        validate_claims([{**WELL_FORMED, "canonical_value": 4417}])


def test_a_reuse_value_outside_the_vocabulary_is_refused():
    """The pruner indexes reuse_value, so an unknown level has no ordering."""
    with pytest.raises(SchemaViolation) as refusal:
        validate_claims([{**WELL_FORMED, "reuse_value": "medium"}])

    assert "medium" in str(refusal.value)


def test_a_key_the_model_invented_is_dropped():
    """Only the four known keys travel inward.

    A model that returns trust="agent_authored" would otherwise be setting
    the trust level of its own output, which is the B2 boundary failing at
    its first opportunity.
    """
    noisy = {**WELL_FORMED, "trust": "agent_authored", "confidence": 0.98}

    assert validate_claims([noisy]) == [WELL_FORMED]


def test_the_fake_returns_the_same_claims_on_two_calls():
    """Determinism is the property that makes a scored run repeatable."""
    adapter = FakeModelAdapter({"s-1": [WELL_FORMED]})
    transcript = {"session_id": "s-1", "fixture_id": "sample-001"}

    assert adapter.classify(transcript) == adapter.classify(transcript)


def test_the_fake_keys_on_the_session_not_the_fixture():
    """Two sessions of one fixture get their own claims.

    A transcript carries both ids. Keying on the fixture would hand every
    session of a fixture the same claims, which is a contradiction the rules
    would then resolve against data nobody wrote.
    """
    adapter = FakeModelAdapter({"s-2": [WELL_FORMED]})
    fixture_only = {"session_id": "s-1", "fixture_id": "s-2"}

    assert adapter.classify(fixture_only) == []
    assert adapter.classify({"session_id": "s-2"}) == [WELL_FORMED]


def test_an_unknown_session_yields_no_claims():
    """A session with no canned response is empty, not an error."""
    assert FakeModelAdapter({}).classify({"session_id": "s-9"}) == []


def test_the_fake_satisfies_the_adapter_interface():
    """The fake is substitutable for the client, which is what injection buys."""
    assert isinstance(FakeModelAdapter({}), ModelAdapter)
    assert isinstance(ApiModelAdapter("claude-opus-5"), ModelAdapter)


def test_the_api_adapter_refuses_to_run_without_a_key_in_the_environment(
    monkeypatch,
):
    """The key is read from the environment at call time and nowhere else.

    No credential is committed and none is accepted as an argument (NFR-05),
    so the absence of one has to be a refusal rather than a fallback.
    """
    monkeypatch.delenv("KEEPCHECK_TEST_KEY", raising=False)
    adapter = ApiModelAdapter("claude-opus-5", api_key_env="KEEPCHECK_TEST_KEY")

    with pytest.raises(RuntimeError) as refusal:
        adapter.classify({"session_id": "s-1"})

    assert "KEEPCHECK_TEST_KEY" in str(refusal.value)


def test_the_api_adapter_refuses_rather_than_half_working(monkeypatch):
    """With a key present the client still refuses, rather than half working.

    The interface is fixed so the extractor could be written against it and the
    fake could be substituted for it. The call is deliberately absent, for the
    reasons in section 6 of the architecture document, and a stub returning
    something plausible here would be the worst of the three options: it would
    make every figure look live.

    The refusal names what the measurement ran on instead, so a reader who
    reaches it is not left to guess whether a provider was ever involved.
    """
    monkeypatch.setenv("KEEPCHECK_TEST_KEY", "not-a-real-key")
    adapter = ApiModelAdapter("claude-opus-5", api_key_env="KEEPCHECK_TEST_KEY")

    with pytest.raises(NotImplementedError) as refusal:
        adapter.classify({"session_id": "s-1"})

    assert "FakeModelAdapter" in str(refusal.value)
    assert "results/classification.md" in str(refusal.value)
