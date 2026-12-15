# Run reporting: renders a RunLog as text, separately from the control logic.
"""Renders a RunLog.

Kept apart from the orchestrator for one reason. A stage that prints as it goes
cannot be unit tested without capturing stdout, and a control module that both
sequences stages and formats them has two reasons to change. The orchestrator
returns a record; this turns the record into text.

The layout is the one the Unit 5 report photographed, deliberately. Those
figures are in a submitted document, and a reader comparing the document with
the current repository should find the same shape of output rather than wonder
which of the two moved.
"""

from __future__ import annotations

from fixture_store import PIPELINE, SCORER
from scorer import Scorer

from .orchestrator import FixtureOutcome, RunLog


def heading(text: str) -> None:
    """Print one stage title."""
    print()
    print(f"=== {text} ===")


def _show_transcripts(transcripts: list[dict]) -> None:
    """FR-01: the sessions this run read, in ascending timestamp order."""
    for transcript in transcripts:
        turns = len(transcript["turns"])
        print(
            f"  {transcript['session_id']:<18}"
            f"{transcript['timestamp']:<28}{turns} turns"
        )


def _show_claims(claims: list[dict]) -> None:
    """FR-02: what crossed the B1 boundary, and the trust level it carries."""
    print(f"  {'claim_id':<22}{'subject_key':<20}{'reuse':<7}trust")
    for claim in claims:
        print(
            f"  {claim['claim_id']:<22}{claim['subject_key']:<20}"
            f"{claim['reuse_value']:<7}{claim['trust']}"
        )


def _show_rulings(decisions: list) -> None:
    """What a pure function decided, before anything durable happened."""
    if not decisions:
        print("  (no ruling: nothing in this fixture meets the rule)")
        return
    for decision in decisions:
        print(
            f"  {decision.action:<13}{decision.claim_id:<22}{decision.reason}"
        )


def _show_result(payload: dict) -> None:
    """FR-06, FR-07: the copy after one run, with provenance intact."""
    result = payload["result"]
    print(
        f"  written {result['written']}"
        f"   tombstoned {result['tombstoned']}"
        f"   left for review {len(result['needs_review'])}"
    )
    print("  live items")
    for item in payload["items"]:
        print(f"    {item['subject_key']:<18}{item['text']}")
        merged = item.get("merged_from") or (item["source_session"],)
        print(f"    {'':<18}from {', '.join(merged)}")
    if payload["tombstones"]:
        print("  tombstones, nothing physically removed (FR-06)")
        for stone in payload["tombstones"]:
            print(f"    {stone['item_id']:<22}{stone['reason']}")
    if result["needs_review"]:
        print("  left for review, no reading touched (FR-04)")
        for decision in result["needs_review"]:
            print(f"    {decision.claim_id:<22}{decision.reason}")


def _show_scores(scorer: Scorer, scores: dict) -> None:
    """FR-08, NFR-06: the measurement, and which identity could take it."""
    print(f"  pipeline identity {PIPELINE:<10}labels unreadable")
    print(f"  scorer identity   {SCORER:<10}labels readable")
    print(scorer.report(scores))


_RENDER = {
    "M3": lambda p, _: _show_transcripts(p["transcripts"]),
    "M4": lambda p, _: _show_claims(p["claims"]),
    "M5": lambda p, _: _show_rulings(p["rulings"]),
    "M6": lambda p, _: _show_rulings(p["rulings"]),
    "M7": lambda p, _: _show_result(p),
    "M8": lambda p, s: _show_scores(s, p["scores"]),
}


def render_outcome(outcome: FixtureOutcome, scorer: Scorer) -> None:
    """Print one fixture's stages in the order they ran."""
    print()
    print(
        f"### {outcome.fixture_id}  "
        f"({outcome.caller_id}, {len(outcome.sessions)} sessions)"
    )
    for record in outcome.stages:
        heading(f"{record.module}: {record.title} ({record.requirement})")
        _RENDER[record.module](record.payload, scorer)
    if not outcome.reached_end:
        print()
        print("  (this fixture stopped before M7; nothing durable was written)")


def render(log: RunLog, scorer: Scorer) -> None:
    """Print a whole run, including the reason it stopped if it stopped."""
    for outcome in log.outcomes:
        render_outcome(outcome, scorer)

    print()
    print("=== M1: run summary (FR-12) ===")
    completed = sum(1 for outcome in log.outcomes if outcome.reached_end)
    print(f"  fixtures requested {len(log.config.fixture_ids)}")
    print(f"  fixtures completed {completed}")
    if len(log.outcomes) > completed:
        print(f"  fixtures stopped   {len(log.outcomes) - completed}")
    print(f"  model calls        {log.usage.calls}")
    print(
        f"  tokens             {log.usage.total_tokens}"
        f"  (in {log.usage.input_tokens}, out {log.usage.output_tokens})"
    )
    print(f"  token ceiling      {_ceiling(log.config.token_ceiling)}")
    print(f"  iteration ceiling  {_ceiling(log.config.iteration_ceiling)}")
    if log.aborted:
        print(f"  ABORTED            {log.abort_reason}")
    print(f"  exit code          {log.exit_code}")
    print()


def _ceiling(value: int | None) -> str:
    """How an unset ceiling prints, distinct from a ceiling of zero."""
    return "not set" if value is None else str(value)
