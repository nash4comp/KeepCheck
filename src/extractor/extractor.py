# Extractor (M4): turns one transcript into candidate claims (FR-02).
"""Extractor (M4).

Implements FR-02. Takes one transcript and returns the candidate claims it
contains, each carrying the provenance the store will later require (FR-07).

Two decisions here are worth stating, because both are load-bearing rather
than incidental.

The adapter is injected. This module never constructs a model client, so a
test supplies a deterministic fake and the real client is swapped in without
touching extraction. It is also what keeps the test suite free of an API key.

Trust is assigned here, not by the model. Whatever a response claims about
its own standing is overwritten: everything extracted from a transcript is
untrusted, because a transcript is input the project did not author (B1).
A model that could label its output as trusted would decide its own
trustworthiness, which is the failure that makes memory poisoning persistent
rather than momentary. Promotion to a higher standing requires a separate
verification pass, which Unit 6 adds.

Claim ids are derived from the session id and the position in the response,
so re-running extraction over the same transcript yields byte-identical ids.
Nothing here reads the clock or a random source.
"""

from __future__ import annotations

from model_adapter import ModelAdapter

TRANSCRIPT_TRUST = "untrusted_transcript"


class Extractor:
    """Turns one transcript into candidate claims, over an injected adapter."""

    def __init__(self, adapter: ModelAdapter) -> None:
        self._adapter = adapter

    @property
    def adapter(self) -> ModelAdapter:
        """The boundary this extractor calls through, for the orchestrator.

        Exposed read-only because the control module (M1) has to read the
        adapter's usage meter to hold a run to its token ceiling (FR-12), and
        the adapter is where that meter lives. Extraction itself still goes
        through the private reference, so nothing can swap the boundary out
        mid-run.
        """
        return self._adapter

    def extract(self, transcript: dict) -> list[dict]:
        """Return the candidate claims in one transcript, with provenance."""
        session_id = transcript["session_id"]
        session_timestamp = transcript["timestamp"]

        claims = []
        for position, claim in enumerate(self._adapter.classify(transcript)):
            claims.append(
                {
                    **claim,
                    "claim_id": f"{session_id}-{position:02d}",
                    "source_session": session_id,
                    "session_timestamp": session_timestamp,
                    "trust": TRANSCRIPT_TRUST,
                }
            )
        return claims
