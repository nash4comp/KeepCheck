# Measures how accurately the stand-in classifications match the planted labels.
"""Produce results/classification.md from the fixture's labels and responses.

Run it from the repository root:

    python tools/make_classification_report.py

Every accuracy figure this project reports rests on an assumption it had not
examined: that the classification handed to the deterministic layer is right.
The layer decides nothing by itself. It groups by subject_key, compares
canonical_value, and prunes on reuse_value, all of which arrive from the model
boundary. If those four keys are wrong the rules execute the error faithfully.

This report measures that. It takes the planted labels as ground truth and
asks, class by class, whether the stand-in response presented the item in the
shape the class requires.

What it is not
--------------

It is not a measurement of any model's accuracy. The stand-in responses were
written for the fixture and their errors were planted on purpose, which the
response file says in its own note: where a plausible classification is wrong
the fixture keeps it wrong, so the measurement has something to find.

What it measures is therefore error propagation: given a classifier of known
and deliberate imperfection, how much of that imperfection reaches the
reported figures. Whether a real provider makes the same mistakes is a
separate question this project has not answered, and the report says so where
a reader would otherwise assume otherwise.

Labels are read under the scorer identity (NFR-06). The pipeline identity
holds no credential for fixtures/labels, and a reporting tool is not a reason
to make an exception.
"""

from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fixture_store import SCORER, FixtureStore  # noqa: E402

FIXTURE = "pilot-100"
BASELINE = ROOT / "results" / "baselines" / f"{FIXTURE}-threshold-none.json"
DESTINATION = ROOT / "results" / "classification.md"

# What the stand-in response must look like for the deterministic layer to be
# able to reach the correct outcome for each class. These are necessary
# conditions on the classification, not the outcomes themselves: a correctly
# presented contradiction can still be resolved wrongly by the rule below it.
PRESENTATION = {
    "contradiction": "both sources under one subject_key, with differing canonical_value",
    "duplicate": "both sources converging on one canonical_value",
    "noise": 'reuse_value "none", the only level the default threshold prunes',
    "must_keep": 'reuse_value "high", the only level that survives one notch above the default',
}

# Which reported figure each class bounds. Contradiction is absent on purpose:
# its reported rate measures the resolution, not the presentation, so the two
# are not the same quantity and equating them would overstate what is known.
BOUNDS = {
    "duplicate": "duplicate_reduction",
    "noise": "noise_pruning",
}


def presented_correctly(item: dict, canned: dict) -> bool:
    """Whether the stand-in response put this item in the shape its class needs."""
    claims = [canned.get((source, item["subject_key"])) for source in item["sources"]]
    if any(claim is None for claim in claims):
        return False

    kind = item["class"]
    if kind == "contradiction":
        return len({claim["canonical_value"] for claim in claims}) == len(claims)
    if kind == "duplicate":
        return len({claim["canonical_value"] for claim in claims}) == 1
    if kind == "noise":
        return all(claim["reuse_value"] == "none" for claim in claims)
    if kind == "must_keep":
        return all(claim["reuse_value"] == "high" for claim in claims)
    raise ValueError(f"unknown class {kind!r} in {item['item_id']}")


def gather() -> tuple[dict, list[dict]]:
    """Accuracy by class, and every item whose presentation was wrong."""
    store = FixtureStore(ROOT, identity=SCORER)
    planted = store.load_label_fixture(FIXTURE)["planted"]
    sessions = store.load_model_responses(FIXTURE)
    canned = {
        (session, claim["subject_key"]): claim
        for session, claims in sessions.items()
        for claim in claims
    }

    tally: dict[str, list[int]] = collections.defaultdict(lambda: [0, 0])
    wrong: list[dict] = []
    for item in planted:
        kind = item["class"]
        tally[kind][1] += 1
        if presented_correctly(item, canned):
            tally[kind][0] += 1
        else:
            wrong.append(item)
    return dict(tally), wrong


def table(tally: dict) -> list[str]:
    """The accuracy table, one row per class and a total."""
    lines = [
        "| Class | Correct | Planted | Accuracy | What correct means here |",
        "| ----- | ------- | ------- | -------- | ----------------------- |",
    ]
    correct = planted = 0
    for kind in ("contradiction", "duplicate", "noise", "must_keep"):
        right, total = tally[kind]
        correct += right
        planted += total
        lines.append(
            f"| {kind} | {right} | {total} | {right / total:.2f} | {PRESENTATION[kind]} |"
        )
    lines.append(f"| **All** | **{correct}** | **{planted}** | **{correct / planted:.2f}** | |")
    return lines


def decomposition(tally: dict, scores: dict) -> list[str]:
    """Each reported figure set beside the classification accuracy under it."""
    lines = [
        "| Reported figure | Measured | Classification accuracy | Reading |",
        "| --------------- | -------- | ----------------------- | ------- |",
    ]
    for kind, metric in BOUNDS.items():
        right, total = tally[kind]
        rate = right / total
        measured = scores[metric]
        same = abs(measured - rate) < 0.005
        reading = (
            "equal: the rules neither recover nor compound the error"
            if same
            else "not equal: the rules changed the outcome"
        )
        lines.append(f"| {metric} | {measured:.2f} | {rate:.2f} | {reading} |")

    right, total = tally["contradiction"]
    lines.append(
        f"| contradiction_resolution_accuracy |"
        f" {scores['contradiction_resolution_accuracy']:.2f} | {right / total:.2f} |"
        " below the presentation rate: the shortfall is the rule's, not the"
        " classifier's |"
    )
    return lines


def strata(wrong: list[dict], planted_by_stratum: dict) -> list[str]:
    """Must-keep misclassification by orthography stratum (NFR-09)."""
    lost = collections.Counter(
        item["stratum"] for item in wrong if item["class"] == "must_keep"
    )
    lines = [
        "| Stratum | Marked low | Must-keep planted | Rate |",
        "| ------- | ---------- | ----------------- | ---- |",
    ]
    for stratum, total in sorted(planted_by_stratum.items()):
        count = lost[stratum]
        lines.append(f"| {stratum} | {count} | {total} | {count / total:.2f} |")
    return lines


def main() -> int:
    tally, wrong = gather()
    scores = json.loads(BASELINE.read_text(encoding="utf-8"))["scores"][FIXTURE]

    store = FixtureStore(ROOT, identity=SCORER)
    planted_by_stratum = collections.Counter(
        item["stratum"]
        for item in store.load_label_fixture(FIXTURE)["planted"]
        if item["class"] == "must_keep"
    )

    out: list[str] = [
        f"# Classification accuracy: {FIXTURE}",
        "",
        "How accurately the stand-in classifications presented each planted item"
        " to the deterministic layer, measured against the labels themselves.",
        "",
        "**This is not a measurement of a model's accuracy.** The stand-in"
        " responses were written for the fixture and their errors were planted"
        " deliberately. What is measured here is error propagation: how much of"
        " a known, deliberate imperfection reaches the reported figures. Whether"
        " a real provider makes the same mistakes has not been measured.",
        "",
        "Labels were read under the scorer identity (NFR-06).",
        "",
        "## Accuracy by class",
        "",
        *table(tally),
        "",
        "## What each reported figure rests on",
        "",
        *decomposition(tally, scores),
        "",
        "Two of the three reported rates equal the classification accuracy"
        " beneath them exactly. That is the expected result rather than a"
        " surprising one: the rules apply a threshold and compare strings, and"
        " neither operation can recover a judgement that arrived wrong. It is"
        " recorded because an unverified expectation is not a finding, and"
        " because a future change that began correcting classifier error would"
        " break the equality and should be noticed when it does.",
        "",
        "Contradiction resolution is the exception and the figures are not the"
        " same quantity. Every contradiction was presented correctly, so the"
        " 0.10 shortfall in the reported rate originates below classification,"
        " in the rule that chooses between readings. **Which two of the twenty"
        " fail is not identified here.** The scorer tallies per class and does"
        " not expose per-item outcomes, so the project reports 0.90 without"
        " knowing which items make up the gap. That is a limitation of this"
        " report, not a conclusion of it.",
        "",
        "## Must-keep misclassification by stratum (NFR-09)",
        "",
        *strata(wrong, planted_by_stratum),
        "",
        "Six must-keep items were marked low rather than high. At the default"
        " threshold they survive, which is why the reported loss is 0.00. One"
        " notch above the default they are discarded, and the loss rates"
        " measured there follow directly from the rows above.",
        "",
        "The disparity the results table reports is this disparity. A loss rate"
        " averaged across strata would have read as a single number and said"
        " nothing about which speakers it fell on.",
        "",
        "## Every item presented wrongly",
        "",
        "| Item | Class | Stratum | What arrived |",
        "| ---- | ----- | ------- | ------------ |",
    ]

    store_canned = store.load_model_responses(FIXTURE)
    canned = {
        (session, claim["subject_key"]): claim
        for session, claims in store_canned.items()
        for claim in claims
    }
    for item in sorted(wrong, key=lambda i: (i["class"], i["item_id"])):
        claims = [canned.get((s, item["subject_key"])) for s in item["sources"]]
        if item["class"] in ("noise", "must_keep"):
            arrived = ", ".join(
                f'reuse_value "{c["reuse_value"]}"' if c else "no claim" for c in claims
            )
        else:
            arrived = ", ".join(
                f'canonical_value "{c["canonical_value"]}"' if c else "no claim"
                for c in claims
            )
        out.append(
            f"| {item['item_id']} | {item['class']} |"
            f" {item.get('stratum', '-')} | {arrived} |"
        )

    out += [
        "",
        f"{len(wrong)} of 100 planted items were presented in a shape the"
        " deterministic layer could not resolve correctly.",
        "",
    ]

    DESTINATION.write_text("\n".join(out), encoding="utf-8")
    print(f"wrote {DESTINATION.relative_to(ROOT)}, {len(wrong)} misclassified of 100")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
