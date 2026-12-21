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

import json
import os
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

CLAIM_KEYS = ("subject_key", "value", "canonical_value", "reuse_value")
REUSE_VALUES = ("high", "low", "none")

# Characters per token, used to size a prompt or a response without calling a
# provider. Four is the ratio commonly quoted for English prose and it is an
# approximation, not a measurement: a real tokenizer splits on subwords and
# would differ, most of all on the unconventional transcriptions this project
# deliberately includes. Every figure derived from it is therefore reported as
# a rate-card estimate from an approximate token count, never as billed cost.
# Validating the approximation against a provider response is a separate step
# and is recorded as a limitation until it happens.
CHARS_PER_TOKEN = 4


class SchemaViolation(ValueError):
    """Raised when a model response does not match the claim schema."""


def count_tokens(text: str) -> int:
    """Approximate the token count of a string. See CHARS_PER_TOKEN."""
    return -(-len(text) // CHARS_PER_TOKEN)  # ceiling division


@dataclass(frozen=True)
class UsageReport:
    """What one or more classification calls consumed.

    Counted from the text that actually crossed the boundary, so the token
    figures scale with real prompts and real responses even when the response
    came from the fake. The unit price applied to them is published, not
    observed, which is why cost is called an estimate wherever it is reported.
    """

    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        """Input and output together, which is what a ceiling is set against."""
        return self.input_tokens + self.output_tokens

    def __add__(self, other: "UsageReport") -> "UsageReport":
        """Accumulate usage across calls."""
        return UsageReport(
            calls=self.calls + other.calls,
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
        )

    def __sub__(self, other: "UsageReport") -> "UsageReport":
        """What was spent between two readings of the same meter.

        A caller that wants to attribute spend to a stage has to measure it as
        a difference, because no module below the orchestrator knows that it is
        being metered.
        """
        return UsageReport(
            calls=self.calls - other.calls,
            input_tokens=self.input_tokens - other.input_tokens,
            output_tokens=self.output_tokens - other.output_tokens,
        )


@runtime_checkable
class ModelAdapter(Protocol):
    """The one interface through which a transcript reaches a model."""

    def classify(self, transcript: dict) -> list[dict]:
        """Return candidate claims, each carrying every key in CLAIM_KEYS."""
        ...

    def usage(self) -> UsageReport:
        """Return everything this adapter has consumed so far."""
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
        self._usage = UsageReport()

    def classify(self, transcript: dict) -> list[dict]:
        """Return the canned claims for this transcript, or an empty list.

        Keyed by session first. A transcript served by the stub carries both a
        session id and the id of the fixture it came from, and extraction runs
        once per session, so keying on the fixture would hand every session of
        a fixture the same claims.

        Usage is counted from the text on both sides of the call: the prompt
        is the transcript a provider would have been sent, and the response is
        the claim list a provider would have returned. The claims are canned,
        but their size is representative, so a ceiling set here constrains the
        same quantity it would constrain against a live provider.
        """
        key = transcript.get("session_id") or transcript.get("fixture_id")
        claims = validate_claims(self._canned.get(key, []))
        self._usage += UsageReport(
            calls=1,
            input_tokens=count_tokens(json.dumps(transcript, sort_keys=True)),
            output_tokens=count_tokens(json.dumps(claims, sort_keys=True)),
        )
        return claims

    def usage(self) -> UsageReport:
        """Return everything this adapter has consumed so far."""
        return self._usage


class ApiModelAdapter:
    """Holds the provider interface. The call itself is not implemented.

    The interface is fixed here so the extractor could be written against it
    and so the fake can be substituted for it, which is what the injection at
    B4 buys. The provider call is deliberately absent rather than pending; see
    section 6 of docs/architecture.md.

    A live call would put a network round trip inside the measurement. Figures
    would stop being reproducible from the README (NFR-07), continuous
    integration would need a credential it currently does without (NFR-05), and
    the test suite would bill a provider on every run. Those are properties
    this project reports on, not inconveniences to route around.

    What the measurement ran on instead is in fixtures/model_responses, and
    results/classification.md reports how far those classifications diverge
    from the planted labels. Every accuracy figure in this project is
    conditional on them.

    The key is read from the environment at call time and never accepted as an
    argument, stored in a field, or loaded from a file in the repository
    (NFR-05). That check runs before the refusal below, so the stronger
    guarantee is the unconditional one: this class never proceeds on a
    credential that did not come from the environment, implemented or not.
    """

    def __init__(self, model: str, api_key_env: str = "ANTHROPIC_API_KEY") -> None:
        self.model = model
        self.api_key_env = api_key_env
        self._usage = UsageReport()

    def classify(self, transcript: dict) -> list[dict]:
        """Classify one transcript by calling the provider."""
        api_key = os.environ.get(self.api_key_env)
        if not api_key:
            raise RuntimeError(
                f"{self.api_key_env} is not set; the model adapter reads its key from "
                f"the environment and never from the repository (NFR-05)"
            )
        raise NotImplementedError(
            "the provider call is not implemented; this project's measurement "
            "runs on FakeModelAdapter over fixtures/model_responses, and "
            "results/classification.md reports how far those classifications "
            "diverge from the planted labels"
        )

    def usage(self) -> UsageReport:
        """Return everything this adapter has consumed so far: nothing.

        No call is made, so nothing is consumed. The cost figures this project
        reports come from the fake's count_tokens approximation, and the
        results table labels them an estimate everywhere they appear for that
        reason.
        """
        return self._usage
