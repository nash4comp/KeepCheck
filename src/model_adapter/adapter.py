# Model Adapter (B4): one interface for model classification, with a deterministic fake.
"""Model Adapter (B4).

Every model call in KeepCheck crosses this boundary, and nothing else in the
pipeline imports a model client. One interface has two implementations: a
deterministic fake used by the tests and a client that calls a provider.

The split exists for two reasons that point the same way.

Measurement. A model answers the same prompt differently on two runs, so a
pipeline that calls one cannot be re-run to the same result. Every test and
every scored run therefore uses the fake, and the suite needs no API key, no
network and no budget.

Safety. A model response is untrusted input that arrives from a transcript the
project did not author (B1). It is validated against a fixed schema here, at
the edge, and any key the model invented is dropped rather than carried
inward. A response that does not match the schema aborts the run instead of
reaching a durable write (B2).

The adapter classifies. It never decides. What survives consolidation is
settled by the pure functions in consolidator.rules, which take the labels
produced here and resolve them against session timestamps.

Three of the four keys carry that division. subject_key says what a claim is
about, value keeps the wording as stated, and canonical_value says what the
claim amounts to once phrasing is set aside. Two claims about the same subject
are duplicates when their canonical values agree and a contradiction when they
do not, so the rules can tell those cases apart by comparing strings. The
judgment of equivalence is the model's; the consequence of it is not.
"""

from __future__ import annotations

import os
from typing import Protocol, runtime_checkable

CLAIM_KEYS = ("subject_key", "value", "canonical_value", "reuse_value")
REUSE_VALUES = ("high", "low", "none")


class SchemaViolation(ValueError):
    """Raised when a model response does not match the claim schema."""


@runtime_checkable
class ModelAdapter(Protocol):
    """The one interface through which a transcript reaches a model."""

    def classify(self, transcript: dict) -> list[dict]:
        """Return candidate claims, each carrying every key in CLAIM_KEYS."""
        ...


def validate_claims(raw: object) -> list[dict]:
    """Check a model response against the claim schema and strip unknown keys.

    Returns a new list holding only CLAIM_KEYS, so a key the model invented
    cannot travel further into the pipeline. Raises SchemaViolation on the
    first problem, naming it, because a run that continues past a malformed
    response would write something nobody specified.
    """
    if not isinstance(raw, list):
        raise SchemaViolation(f"expected a list of claims, got {type(raw).__name__}")

    claims: list[dict] = []
    for index, item in enumerate(raw):
        where = f"claim {index}"
        if not isinstance(item, dict):
            raise SchemaViolation(f"{where}: expected an object, got {type(item).__name__}")

        missing = [key for key in CLAIM_KEYS if key not in item]
        if missing:
            raise SchemaViolation(f"{where}: missing {', '.join(missing)}")

        for key in ("subject_key", "value", "canonical_value"):
            value = item[key]
            if not isinstance(value, str) or not value.strip():
                raise SchemaViolation(f"{where}: {key} must be a non-empty string")

        reuse_value = item["reuse_value"]
        if reuse_value not in REUSE_VALUES:
            raise SchemaViolation(
                f"{where}: reuse_value {reuse_value!r} is not one of {REUSE_VALUES}"
            )

        claims.append({key: item[key] for key in CLAIM_KEYS})

    return claims


class FakeModelAdapter:
    """A deterministic stand-in for a model, keyed by fixture id.

    Holds one canned response per fixture. The same transcript produces the
    same claims on every call, which is what lets the consolidation path be
    unit tested and re-run to an identical result.
    """

    def __init__(self, canned: dict[str, list[dict]]) -> None:
        self._canned = canned

    def classify(self, transcript: dict) -> list[dict]:
        """Return the canned claims for this transcript, or an empty list.

        Keyed by session first. A transcript served by the stub carries both a
        session id and the id of the fixture it came from, and extraction runs
        once per session, so keying on the fixture would hand every session of
        a fixture the same claims.
        """
        key = transcript.get("session_id") or transcript.get("fixture_id")
        return validate_claims(self._canned.get(key, []))


class ApiModelAdapter:
    """Calls a provider for classification. Not exercised in Unit 5.

    The interface is fixed here so the extractor can be written against it, but
    the call itself is deferred to the measurement work in Unit 6. Nothing in
    the test suite instantiates this class, which is why the suite runs without
    a key.

    The key is read from the environment at call time and never accepted as an
    argument, stored in a field, or loaded from a file in the repository
    (NFR-05).
    """

    def __init__(self, model: str, api_key_env: str = "ANTHROPIC_API_KEY") -> None:
        self.model = model
        self.api_key_env = api_key_env

    def classify(self, transcript: dict) -> list[dict]:
        """Classify one transcript by calling the provider."""
        api_key = os.environ.get(self.api_key_env)
        if not api_key:
            raise RuntimeError(
                f"{self.api_key_env} is not set; the model adapter reads its key from "
                f"the environment and never from the repository (NFR-05)"
            )
        raise NotImplementedError(
            "the provider call is deferred to Unit 6; Unit 5 runs on FakeModelAdapter"
        )
