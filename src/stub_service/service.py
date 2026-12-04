# Stub Transcript Service (M3): serves synthetic transcripts deterministically under contract 1.0.0.
"""Stub Transcript Service (M3).

Implements FR-01. The service stands in for internal production systems, so the
whole pipeline runs end to end without access to any company system and without
an external approval becoming a schedule precondition.

Two properties of docs/interface-contract.md are load-bearing and are enforced
here rather than documented and hoped for.

Determinism (contract section 4). The same session id always yields the same
transcript. Without it, two runs could not be compared and the before-and-after
measurement would not be attributable to consolidation.

Fail the run on a malformed fixture (contract section 5). Every fixture is
validated while the service is constructed, so a bad file prevents the service
from existing at all. A silently truncated transcript would change the
measurement with no signal that it had done so.
"""

from __future__ import annotations

import copy
from datetime import datetime

from fixture_store import FixtureStore

SCHEMA_VERSION = "1.0.0"
SPEAKERS = ("caller", "agent")

_FIXTURE_KEYS = ("fixture_id", "schema_version", "caller_id", "sessions")
_SESSION_KEYS = ("session_id", "timestamp", "turns")


class SessionNotFound(KeyError):
    """Raised when a session id is not present in any fixture."""


class MalformedFixture(ValueError):
    """Raised when a fixture violates the contract. The run must stop."""


class StubTranscriptService:
    """Serves transcripts from the Fixture Store over the frozen contract."""

    def __init__(self, store: FixtureStore) -> None:
        self._transcripts: dict[str, dict] = {}
        self._sessions_by_caller: dict[str, list[tuple[str, str]]] = {}
        for fixture_id in store.list_fixture_ids():
            self._ingest(store.load_transcript_fixture(fixture_id), fixture_id)

    def get_transcript(self, session_id: str) -> dict:
        """Return the transcript for one session."""
        if session_id not in self._transcripts:
            raise SessionNotFound(session_id)
        # A copy, so a caller holding the result cannot alter what the next
        # caller receives. Determinism has to survive careless downstream code.
        return copy.deepcopy(self._transcripts[session_id])

    def list_sessions(self, caller_id: str) -> list[str]:
        """Return one caller's session ids in ascending timestamp order.

        Order is part of the contract: contradiction resolution depends on
        knowing which statement came later. An unknown caller yields an empty
        list rather than an error, as the contract states.
        """
        entries = self._sessions_by_caller.get(caller_id, [])
        return [session_id for _, session_id in sorted(entries)]

    def _ingest(self, fixture: dict, fixture_id: str) -> None:
        self._require_keys(fixture, _FIXTURE_KEYS, f"fixture {fixture_id}")

        declared = fixture["schema_version"]
        if declared != SCHEMA_VERSION:
            raise MalformedFixture(
                f"fixture {fixture_id} declares schema_version {declared!r}; "
                f"the frozen contract is {SCHEMA_VERSION!r}"
            )

        caller_id = fixture["caller_id"]
        for session in fixture["sessions"]:
            self._require_keys(session, _SESSION_KEYS, f"fixture {fixture_id}")
            session_id = session["session_id"]
            if session_id in self._transcripts:
                raise MalformedFixture(f"duplicate session id {session_id!r}")

            timestamp = self._parse_timestamp(session["timestamp"], session_id)
            self._validate_turns(session["turns"], session_id)

            self._transcripts[session_id] = {
                "fixture_id": fixture["fixture_id"],
                "schema_version": declared,
                "caller_id": caller_id,
                "session_id": session_id,
                "timestamp": session["timestamp"],
                "turns": copy.deepcopy(session["turns"]),
            }
            self._sessions_by_caller.setdefault(caller_id, []).append(
                (timestamp, session_id)
            )

    @staticmethod
    def _require_keys(obj: dict, keys: tuple[str, ...], where: str) -> None:
        missing = [key for key in keys if key not in obj]
        if missing:
            raise MalformedFixture(f"{where} is missing {', '.join(missing)}")

    @staticmethod
    def _parse_timestamp(value: str, session_id: str) -> str:
        """Validate an ISO 8601 UTC timestamp and return a sortable form."""
        try:
            parsed = datetime.fromisoformat(value)
        except (TypeError, ValueError) as exc:
            raise MalformedFixture(
                f"session {session_id} has an unparseable timestamp {value!r}"
            ) from exc
        if parsed.tzinfo is None:
            raise MalformedFixture(
                f"session {session_id} timestamp {value!r} carries no time zone"
            )
        return parsed.isoformat()

    @staticmethod
    def _validate_turns(turns: object, session_id: str) -> None:
        if not isinstance(turns, list) or not turns:
            raise MalformedFixture(f"session {session_id} has no turns")
        for index, turn in enumerate(turns):
            speaker = turn.get("speaker") if isinstance(turn, dict) else None
            if speaker not in SPEAKERS:
                raise MalformedFixture(
                    f"session {session_id} turn {index} has speaker {speaker!r}; "
                    f"expected one of {SPEAKERS}"
                )
            if not isinstance(turn.get("text"), str):
                raise MalformedFixture(
                    f"session {session_id} turn {index} has no text"
                )
