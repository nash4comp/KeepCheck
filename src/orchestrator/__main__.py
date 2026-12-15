# Orchestrator CLI (M1): one run from the command line, with ceilings.
"""Command-line entry point for a run.

    python run_pipeline.py --fixtures all
    python run_pipeline.py --fixtures sample-002 --token-ceiling 1

The second form is the one worth trying. It sets a ceiling no run can stay
under, so the abort path that FR-12 specifies actually executes and reports a
non-zero exit code, rather than being a branch nobody has ever taken.

The model is FakeModelAdapter, so a run needs no API key, no network, and no
budget, and it prints the same figures every time.
"""

from __future__ import annotations

import argparse
import sys

from cost_meter import DEFAULT_RATES_PATH, CostReport, Rates
from fixture_store import SCORER, FixtureStore
from extractor import Extractor
from model_adapter import FakeModelAdapter
from query import summarize
from scorer import MustKeepLost, Scorer
from stub_service import StubTranscriptService

from metrics import save as save_metrics

from .orchestrator import EXIT_LOST, Orchestrator, RunConfig
from .report import render, render_comparison, render_cost


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Read the run configuration off the command line."""
    parser = argparse.ArgumentParser(
        prog="run_pipeline.py",
        description="Run the consolidation pipeline over the fixtures (M1).",
    )
    parser.add_argument(
        "--fixtures", default="all",
        help="'all', or a comma-separated list of fixture ids",
    )
    parser.add_argument(
        "--prune-threshold", default=None,
        help="reuse level at or below which an item is pruned (FR-05, NFR-08)",
    )
    parser.add_argument(
        "--token-ceiling", type=int, default=None,
        help="abort the run once this many tokens have crossed B4 (FR-12)",
    )
    parser.add_argument(
        "--iteration-ceiling", type=int, default=None,
        help="abort the run once this many model calls have been made (FR-12)",
    )
    parser.add_argument(
        "--metrics", action="store_true",
        help="also print stage timing, throughput, and peak allocation",
    )
    parser.add_argument(
        "--compare", action="store_true",
        help="also print what the same question returns before and after"
             " consolidation (FR-10)",
    )
    parser.add_argument(
        "--cost", action="store_true",
        help="also print the rate-card cost estimate and break-even (FR-09)",
    )
    parser.add_argument(
        "--rates", default=DEFAULT_RATES_PATH, metavar="PATH",
        help="published rate card to price this run against",
    )
    parser.add_argument(
        "--save", default=None, metavar="PATH",
        help="write this run's metrics to PATH as JSON",
    )
    parser.add_argument(
        "--root", default=".", help="repository root holding fixtures/",
    )
    return parser.parse_args(argv)


def build(root: str) -> tuple[FixtureStore, Orchestrator, Scorer]:
    """Wire the modules together. The adapter is shared across the run.

    One adapter for the whole run, because FR-12 sets its ceilings per run
    rather than per fixture. A fresh adapter for each fixture would reset the
    meter and a ceiling would never be reached.
    """
    store = FixtureStore(root)
    canned: dict[str, list[dict]] = {}
    for fixture_id in store.list_fixture_ids():
        canned.update(store.load_model_responses(fixture_id))

    service = StubTranscriptService(store)
    scorer = Scorer(FixtureStore(root, identity=SCORER))
    extractor = Extractor(FakeModelAdapter(canned))
    return store, Orchestrator(store, service, scorer, extractor), scorer


def main(argv: list[str] | None = None) -> int:
    """Run the pipeline and return the process exit code."""
    args = parse_args(argv)
    store, orchestrator, scorer = build(args.root)

    if args.fixtures == "all":
        fixture_ids = tuple(store.list_fixture_ids())
    else:
        fixture_ids = tuple(
            part.strip() for part in args.fixtures.split(",") if part.strip()
        )

    overrides = {}
    if args.prune_threshold is not None:
        overrides["prune_threshold"] = args.prune_threshold
    config = RunConfig(
        fixture_ids=fixture_ids,
        token_ceiling=args.token_ceiling,
        iteration_ceiling=args.iteration_ceiling,
        **overrides,
    )

    try:
        log = orchestrator.run(config)
    except MustKeepLost as lost:
        # Reported, not re-raised as a traceback. This is the outcome NFR-08
        # is measured by: a threshold one notch above the default destroys
        # caller records, and the run has to say so legibly rather than
        # print a stack. Nothing was physically removed either way (FR-06).
        print()
        print("=== M1: run stopped (FR-08, NFR-08) ===")
        print(f"  prune threshold    {config.prune_threshold}")
        print(f"  LOST               {lost}")
        print("  nothing was physically removed; the tombstones in the")
        print("  consolidated copy record every deletion (FR-06, NFR-04)")
        print(f"  exit code          {EXIT_LOST}")
        print()
        return EXIT_LOST

    render(log, scorer, show_metrics=args.metrics)

    if args.compare:
        for outcome in log.outcomes:
            if outcome.comparison:
                print()
                print(f"### {outcome.fixture_id}")
                render_comparison(outcome.comparison)

    cost = None
    if args.cost:
        # Built after the run, from what the run counted. Rates.load raises if
        # the card is missing or unpriced, so the run cannot end by printing a
        # cost with no source behind it.
        cost = CostReport(
            rates=Rates.load(args.rates),
            usage=log.usage,
            sessions=log.metrics.sessions,
            baseline_tokens_per_session=log.baseline_tokens,
            memory_tokens_per_session=log.memory_tokens,
        )
        render_cost(cost, log.stage_usage)

    if args.save is not None:
        written = save_metrics(
            log.metrics,
            args.save,
            fixtures=list(fixture_ids),
            prune_threshold=config.prune_threshold,
            model_calls=log.usage.calls,
            input_tokens=log.usage.input_tokens,
            output_tokens=log.usage.output_tokens,
            aborted=log.aborted,
            exit_code=log.exit_code,
            cost=cost.as_dict() if cost is not None else None,
            query_comparison={
                outcome.fixture_id: summarize(outcome.comparison)
                for outcome in log.outcomes
                if outcome.comparison
            },
        )
        print(f"  metrics written to {written}")
        print()

    return log.exit_code


if __name__ == "__main__":
    sys.exit(main())
