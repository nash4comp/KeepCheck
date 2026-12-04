# Stub Transcript Service: Interface Contract

Version 1.0.0. Status: frozen (MS3 complete).

This contract is the earliest milestone in the project schedule. The scorer and
the pipeline are both built against it, so changing it late would force rework at
two integration points. It was therefore frozen before implementation started.
Any change from here on requires a major version increment and a re-run of every
measurement taken under the previous version.

## 1. Purpose

The Stub Transcript Service (M3) stands in for internal production systems. It
serves synthetic transcripts from the Fixture Store (M2) over a fixed interface.
Because the interface is fixed and the stub is deterministic, the whole pipeline
can run end to end without access to any company system and without any external
approval becoming a schedule precondition.

## 2. Operations

### `get_transcript(session_id) -> Transcript`

Returns the transcript for one session. Raises `SessionNotFound` if the id is not
present in the fixture.

### `list_sessions(caller_id) -> [session_id]`

Returns the session ids belonging to one caller, in ascending timestamp order.
Order is part of the contract: contradiction resolution depends on knowing which
statement came later.

## 3. Transcript schema

```json
{
  "fixture_id": "string",
  "schema_version": "1.0.0",
  "caller_id": "string",
  "session_id": "string",
  "timestamp": "ISO 8601 UTC",
  "turns": [
    { "speaker": "caller | agent", "text": "string" }
  ]
}
```

Constraints:

- `timestamp` is the session start, and is the only ordering signal the pipeline
  may use. Transcript text must not be mined for dates.
- `turns` preserves spoken order.
- The schema carries no label, class, or stratum field. Those live only in the
  label set, behind boundary B3.

## 4. Determinism

The same `session_id` always yields a byte-identical transcript. Without this,
two runs of the pipeline could not be compared, and the before-and-after
measurement would not be attributable to consolidation.

## 5. Error behavior

| Condition | Result |
| --- | --- |
| Unknown `session_id` | `SessionNotFound` |
| Unknown `caller_id` | Empty list, not an error |
| Malformed fixture file | Fail the run; never return a partial transcript |

Failing the run is deliberate. A silently truncated transcript would change the
measurement without any signal that it had done so.

## 6. What this contract deliberately excludes

- No write path. The stub is read-only, so no component can modify fixtures.
- No label access. Label retrieval belongs to the scorer identity alone (NFR-06).
- No network call. The stub reads local files, so B4 is crossed only by the
  consolidation modules.

## 7. Points resolved at the freeze

The three points left open in version 0.1 are settled as follows. Each decision
keeps an existing property of the design rather than adding capability, because
the contract sits at the head of the critical path and every addition here would
have to be honored by both the pipeline and the scorer.

**No per-turn timestamp.** Section 3 states that the session timestamp is the
only ordering signal the pipeline may use. A per-turn timestamp would offer a
second ordering signal, and contradiction resolution would then depend on which
of the two a given module happened to read. One signal is kept.

**`caller_id` stays opaque.** Fixture callers are identified in the form
`caller-0007`. An opaque identifier carries no personal data, which keeps data
minimization (GDPR Article 5(1)(c)) a property of the fixture format itself
rather than a rule someone has to remember when authoring the remaining items.

**The schema version stays in the file.** Every transcript and label file
declares its own `schema_version`. A separate manifest would make a single file
unreadable on its own, and reproducing a measurement from one archived file is
exactly what NFR-07 requires.

Version 1.0.0 is in force from this point. The schema version carried by fixture
files is `1.0.0`, and a file declaring any other version is rejected by the stub
rather than read on a best-effort basis.
