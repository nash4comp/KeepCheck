# Pipeline runner (M3 to M8): one consolidation run, start to finish.
"""Runs the whole pipeline over every fixture with a deterministic fake model.

Where demo.py shows the three modules that were already frozen in Unit 4, this
script shows the path the Unit 5 work completed: a transcript becomes
candidate
claims (FR-02), pure rules decide what happens to them (FR-03, FR-04,
FR-05), one copy-on-write run applies those decisions (FR-06, FR-07), and
the scorer measures the result against labels the pipeline cannot read
(FR-08, NFR-06).

The model is replaced by FakeModelAdapter, so the run needs no API key, no
network, and no budget, and it prints the same thing every time. demo.py is
left untouched because it appears in the submitted Unit 4 demonstration.

    python run_pipeline.py
"""

from __future__ import annotations

import sys
import tempfile

sys.path.insert(0, "src")

from consolidator import Consolidator, merge_duplicates, resolve_contradictions
from extractor import Extractor
from fixture_store import PIPELINE, SCORER, FixtureStore
from model_adapter import CLAIM_KEYS, FakeModelAdapter
from pruner import Pruner
from scorer import Scorer
from store_adapter import MemoryStoreAdapter
from stub_service import StubTranscriptService

# What the model is expected to return for each session, as four columns in
# CLAIM_KEYS order. Standing in for the model here is the point: every number
# this script prints comes from the deterministic rules, not from a sampled
# reply, so a reviewer can rerun it and get the same output.
CANNED_ROWS = {
    "s-2026-09-02-01": (
        ("delivery_address", "Delivery address is the home.",
         "delivery address is the home", "high"),
        ("small_talk", "Remarked that the weather was warm.",
         "weather small talk", "none"),
    ),
    "s-2026-09-15-01": (
        ("allergy", "Allergic to peanuts.",
         "allergic to peanuts", "high"),
        ("display_mode", "Prefers dark display mode.",
         "prefers dark display mode", "low"),
    ),
    "s-2026-10-14-01": (
        ("delivery_address", "Delivery address is the office.",
         "delivery address is the office", "high"),
        ("display_mode", "Prefers a darker screen setting.",
         "Prefers Dark Display Mode", "low"),
    ),
    "s-2026-11-03-01": (
        ("caller_name", "Caller's name is Siobhan O Cathain.",
         "caller name is siobhan o cathain", "high"),
        ("callback_number", "Callback number ends 4417.",
         "callback number ends 4417", "high"),
    ),
    "s-2026-11-03-02": (
        ("callback_number", "Callback number ends 4471.",
         "callback number ends 4471", "high"),
    ),
}

CANNED = {
    session: [dict(zip(CLAIM_KEYS, row)) for row in rows]
    for session, rows in CANNED_ROWS.items()
}


def heading(text: str) -> None:
    """Print one stage title."""
    print()
    print(f"=== {text} ===")


def show_transcripts(
    service: StubTranscriptService, sessions: list[str]
) -> None:
    """FR-01: the sessions this run will read, in ascending timestamp order."""
    for session_id in sessions:
        transcript = service.get_transcript(session_id)
        turns = len(transcript["turns"])
        print(f"  {session_id:<18}{transcript['timestamp']:<28}{turns} turns")


def show_claims(claims: list[dict]) -> None:
    """FR-02: what crossed the B1 boundary, and the trust level it carries."""
    print(f"  {'claim_id':<22}{'subject_key':<20}{'reuse':<7}trust")
    for claim in claims:
        print(
            f"  {claim['claim_id']:<22}{claim['subject_key']:<20}"
            f"{claim['reuse_value']:<7}{claim['trust']}"
        )


def show_rulings(decisions: list) -> None:
    """What a pure function decided, before anything durable happened."""
    if not decisions:
        print("  (no ruling: nothing in this fixture meets the rule)")
        return
    for decision in decisions:
        print(
            f"  {decision.action:<13}{decision.claim_id:<22}"
            f"{decision.reason}"
        )


def show_result(adapter: MemoryStoreAdapter, result: dict) -> None:
    """FR-06, FR-07: the copy after one run, with provenance intact."""
    print(
        f"  written {result['written']}"
        f"   tombstoned {result['tombstoned']}"
        f"   left for review {len(result['needs_review'])}"
    )
    print("  live items")
    for item in adapter.items():
        print(f"    {item['subject_key']:<18}{item['text']}")
        merged = item.get("merged_from") or (item["source_session"],)
        print(f"    {'':<18}from {', '.join(merged)}")
    if adapter.tombstones():
        print("  tombstones, nothing physically removed (FR-06)")
        for stone in adapter.tombstones():
            print(f"    {stone['item_id']:<22}{stone['reason']}")
    if result["needs_review"]:
        print("  left for review, no reading touched (FR-04)")
        for decision in result["needs_review"]:
            print(f"    {decision.claim_id:<22}{decision.reason}")


def run(
    fixture_id: str,
    store: FixtureStore,
    service: StubTranscriptService,
    scorer: Scorer,
) -> None:
    """Take one fixture from transcript to score."""
    caller_id = store.load_transcript_fixture(fixture_id)["caller_id"]
    sessions = service.list_sessions(caller_id)
    print()
    print(f"### {fixture_id}  ({caller_id}, {len(sessions)} sessions)")

    heading("M3: transcripts over the frozen contract (FR-01)")
    show_transcripts(service, sessions)

    heading("M4: extraction across the B1 boundary (FR-02)")
    extractor = Extractor(FakeModelAdapter(CANNED))
    claims = [
        claim
        for session_id in sessions
        for claim in extractor.extract(service.get_transcript(session_id))
    ]
    show_claims(claims)

    heading("M5: consolidation rulings, no model and no store (FR-03, FR-04)")
    show_rulings(merge_duplicates(claims) + resolve_contradictions(claims))

    heading("M6: pruning rulings, no model and no store (FR-05)")
    pruner = Pruner()
    show_rulings(pruner.prune(claims))

    heading("M7: one copy-on-write run applies them (FR-06, FR-07)")
    with tempfile.TemporaryDirectory() as work_area:
        adapter = MemoryStoreAdapter(work_area)
        result = Consolidator(adapter, pruner).consolidate(claims)
        show_result(adapter, result)

        heading("M8: measurement from a separate identity (FR-08, NFR-06)")
        print(f"  pipeline identity {PIPELINE:<10}labels unreadable")
        print(f"  scorer identity   {SCORER:<10}labels readable")
        scores = scorer.score(
            fixture_id, adapter.items(), adapter.tombstones(),
            len(result["needs_review"]),
        )
        print(scorer.report(scores))


def main() -> None:
    """Run every fixture in turn."""
    store = FixtureStore(".")
    service = StubTranscriptService(store)
    scorer = Scorer(FixtureStore(".", identity=SCORER))
    for fixture_id in store.list_fixture_ids():
        run(fixture_id, store, service, scorer)
    print()


if __name__ == "__main__":
    main()
