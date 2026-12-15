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

from consolidator import FACT
from cost_meter import CostReport
from fixture_store import PIPELINE, SCORER
from model_adapter import UsageReport
from metrics import RunMetrics
from query import (
    DEGRADED,
    IMPROVED,
    UNCHANGED,
    DEFERRED,
    VERDICTS,
    SubjectComparison,
    summarize,
)
from scorer import Scorer

from .orchestrator import STAGES, FixtureOutcome, RunLog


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
    print(f"  {'claim_id':<22}{'subject_key':<24}{'reuse':<7}trust")
    for claim in claims:
        print(
            f"  {claim['claim_id']:<22}{claim['subject_key']:<24}"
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
        print(f"    {item['subject_key']:<24}{item['text']}")
        merged = item.get("merged_from") or (item["source_session"],)
        print(f"    {'':<24}from {', '.join(merged)}")
    if payload["tombstones"]:
        print("  tombstones, nothing physically removed (FR-06)")
        for stone in payload["tombstones"]:
            print(f"    {stone['item_id']:<22}{stone['reason']}")
    if result["needs_review"]:
        print("  left for review, no reading touched (FR-04)")
        for decision in result["needs_review"]:
            print(f"    {decision.claim_id:<22}{decision.reason}")

    promoted = result.get("promoted") or []
    stayed = sorted(
        {
            item["subject_key"] for item in payload["items"]
            if item["trust"] != FACT
        }
    )
    print(
        f"  standing: {len(promoted)} promoted to fact,"
        f" {len(stayed)} subjects still claims (FR-13)"
    )
    for promotion in promoted:
        print(f"    {promotion.subject_key:<24}{promotion.reason}")
    for subject in stayed:
        print(f"    {subject:<24}claim: not corroborated, not confirmed")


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
        print("  (stopped before M7; nothing durable was written)")


def render_metrics(metrics: RunMetrics) -> None:
    """Print time and memory, with the basis of each figure stated.

    Printed only when asked for. These figures differ between two runs of the
    same input, so including them by default would make the run output
    non-reproducible and the determinism check on it meaningless.
    """
    print()
    print("=== timing and memory (one run, not a median) ===")
    print(f"  wall clock         {metrics.wall_seconds * 1000:.1f} ms")
    print(
        f"  accounted for      {metrics.measured_seconds * 1000:.1f} ms"
        f"  ({_covered(metrics):.1f}% of wall clock)"
    )
    for module, seconds in metrics.stage_seconds.items():
        print(f"    {module:<16}{seconds * 1000:8.1f} ms")
    print(f"    {'overhead':<16}{metrics.overhead_seconds * 1000:8.1f} ms")
    print(
        f"  unattributed       "
        f"{(metrics.wall_seconds - metrics.measured_seconds) * 1000:.1f} ms"
        f"  (imports and interpreter startup)"
    )
    print(f"  sessions           {metrics.sessions}")
    print(f"  claims             {metrics.claims}")
    print(f"  sessions / second  {_rate(metrics.sessions_per_second)}")
    print(f"  claims / second    {_rate(metrics.claims_per_second)}")
    print(f"  peak allocation    {metrics.peak_python_bytes / 1024:.1f} KiB")
    print(f"    basis            {metrics.memory_basis}")
    print(
        "  note               the first run of a process pays for imports and "
        "a cold file cache"
    )


def _covered(metrics: RunMetrics) -> float:
    """What share of the wall clock the stage timings account for."""
    if not metrics.wall_seconds:
        return 0.0
    return 100.0 * metrics.measured_seconds / metrics.wall_seconds


def _rate(value: float | None) -> str:
    """How a rate prints when the run was too fast to divide."""
    return "too fast to measure" if value is None else f"{value:.1f}"


def render_cost(report: CostReport, stage_usage: dict) -> None:
    """Print the cost estimate, with the source of its prices on screen.

    The rate card and the date it was read are printed beside the figures
    rather than left in a config file, because a cost without a citable price
    cannot be checked by whoever reads the report.
    """
    rates = report.rates
    print()
    print("=== M9: cost estimate (FR-09) ===")
    print(f"  model              {rates.model}")
    print(
        f"  published rate     {rates.currency} {rates.input_per_million}"
        f" / M in, {rates.output_per_million} / M out"
    )
    print(f"    source           {rates.source_url}")
    print(f"    retrieved        {rates.retrieved}")
    print(f"  model calls        {report.usage.calls}")
    print(
        f"  tokens            {report.usage.total_tokens:>8}"
        f"  (in {report.usage.input_tokens}, out {report.usage.output_tokens})"
    )
    print()
    print("  what each stage spent")
    for module, _title, requirement in STAGES:
        spent = stage_usage.get(module, UsageReport())
        print(
            f"    {module:<4}{requirement:<18}{spent.total_tokens:>8} tokens"
            f"   {_money(rates.cost(spent), rates.currency)}"
        )
    print(
        "    only M4 crosses the model boundary; the stages that decide what "
        "is"
    )
    print("    kept and what is buried cost nothing to run")
    print()
    print(f"  consolidation     {_money(report.total_cost, rates.currency)}")
    per_session = _money(report.cost_per_session, rates.currency)
    print(f"  per session       {per_session}")
    print()
    print("  what a session reads, with and without consolidated memory")
    print(f"    raw history   {report.baseline_tokens_per_session:>8} tokens")
    print(f"    memory store  {report.memory_tokens_per_session:>8} tokens")
    print(f"    saved         {report.tokens_saved_per_session:>8} tokens")
    print(
        f"    worth           "
        f"{_money(report.saving_per_session, rates.currency)} per session"
    )
    print(f"  break even        {_break_even(report)}")
    print()
    print(
        "  basis              rate-card estimate over approximate token "
        "counts;"
    )
    print("                     no provider call has ever been billed here")


def _money(value: float | None, currency: str) -> str:
    """Prices below a cent still have to be legible."""
    if value is None:
        return "not applicable"
    return f"{currency} {value:.6f}"


def _break_even(report: CostReport) -> str:
    """How break-even prints when consolidation never pays for itself."""
    sessions = report.break_even_sessions
    if sessions is None:
        return (
            "never at this size; consolidated memory is not smaller than "
            "the history it replaces"
        )
    return f"{sessions} sessions"


def render_comparison(comparisons: list[SubjectComparison]) -> None:
    """Print what the same question returns before and after (FR-10).

    Degraded subjects are listed individually with the reading that is gone
    and the reason the store recorded for it. A count on its own would say
    that consolidation cost the store some answers without saying whether
    anything was written down about why, which is the only part a reader can
    act on.
    """
    counts = summarize(comparisons)
    print()
    print("=== FR-10: the same question, before and after ===")
    print(f"  subjects queried   {counts['queries']}")
    print("  taken from the original store, so no label was read to choose")
    print("  which questions to ask")
    print()
    for verdict in VERDICTS:
        print(f"  {verdict:<18} {counts['counts'][verdict]:>3}"
              f"   {_MEANING[verdict]}")

    degraded = [c for c in comparisons if c.verdict == DEGRADED]
    if degraded:
        print()
        print("  no longer answerable, with what the store recorded")
        for reason, count in counts["degraded_by_reason"].items():
            print(f"    {reason:<32}{count:>4}")
        print()
        for comparison in degraded:
            print(f"    {comparison.subject_key}")
            for text, reason in zip(comparison.lost, comparison.reasons):
                print(f"      was: {text}")
                print(f"      why: {reason}")

    print()
    print(
        f"  unaccounted for    {counts['unaccounted']:>3}"
        f"   readings gone with no tombstone behind them"
    )
    print(
        "  anything above zero would break the claim that copy-on-write with"
    )
    print("  tombstone deletion leaves every disappearance auditable (NFR-04)")


_MEANING = {
    IMPROVED: "several readings became one",
    UNCHANGED: "both stores say the same thing",
    DEFERRED: "left unsettled on purpose, and reported (FR-04)",
    DEGRADED: "the store can no longer answer",
}


def render(log: RunLog, scorer: Scorer, show_metrics: bool = False) -> None:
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

    if show_metrics:
        render_metrics(log.metrics)
    print()


def _ceiling(value: int | None) -> str:
    """How an unset ceiling prints, distinct from a ceiling of zero."""
    return "not set" if value is None else str(value)
