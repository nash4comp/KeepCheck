# Builds the 100-item pilot fixture, its labels, and its classifications.
"""Generate the pilot-100 measurement fixture.

Run from the repository root:

    python tools/make_fixtures.py

Writes three files and prints what it wrote. The committed JSON is the
canonical artifact; this script exists so a reader can regenerate it and see
that nothing was tuned after the fact.

What is generated and what is not. The easy bulk is combined from tables, but
the four cases the measurement depends on are written out by hand below,
because a case that a template can produce is a case the rules were never
going to get wrong:

  TIED_CONTRADICTIONS     two readings sharing a timestamp, where declining is
                          the correct answer and choosing is a coin toss
  NEAR_PAIRS              two facts whose wording nearly matches but whose
                          subjects differ, where merging destroys one of them
  TRAP_NOISE              items with no reuse value that read as important, so
                          a plausible classification keeps them
  UNCONVENTIONAL          names and places transcribed outside the convention,
                          which is the stratum NFR-09 exists to compare

The classifications in the responses file are what a model would plausibly
return, not what the labels say is true. Where a plausible classification is
wrong the fixture keeps it wrong, so the measurement has something to find. A
fixture that scores one everywhere has measured nothing.
"""

from __future__ import annotations

import json
from pathlib import Path

FIXTURE_ID = "pilot-100"
CALLER_ID = "caller-0100"
SCHEMA_VERSION = "1.0.0"

# Sessions 0 to 27 carry everything whose timing matters only by order.
# Sessions 28 to 35 are four pairs that deliberately share a timestamp.
PLAIN_SESSIONS = 28
TIE_SESSIONS = 8
SESSIONS = PLAIN_SESSIONS + TIE_SESSIONS

HIGH, LOW, NONE = "high", "low", "none"
CONVENTIONAL = "conventional_transcription"
UNCONVENTIONAL = "unconventional_transcription"


# --------------------------------------------------------------------------
# Contradictions. One subject, two readings, the later one current.
# --------------------------------------------------------------------------

# (subject, earlier reading, later reading)
RESOLVABLE_CONTRADICTIONS = [
    ("delivery_address", "Deliver to 14 Oak Street.",
     "Deliver to 220 Pine Avenue."),
    ("billing_address", "Bill to 14 Oak Street.",
     "Bill to 9 Marlow Court."),
    ("primary_phone", "Primary phone is 555 0101.",
     "Primary phone is 555 0147."),
    ("secondary_phone", "Secondary phone is 555 0202.",
     "Secondary phone is 555 0288."),
    ("email_address", "Email is m.reyes at example dot com.",
     "Email is mreyes.work at example dot com."),
    ("preferred_language", "Prefers to be served in English.",
     "Prefers to be served in Portuguese."),
    ("preferred_contact_time", "Prefers calls in the morning.",
     "Prefers calls after six in the evening."),
    ("account_plan", "Account is on the basic plan.",
     "Account is on the family plan."),
    ("payment_method", "Pays by direct debit.",
     "Pays by credit card ending 3390."),
    ("shipping_speed", "Wants standard shipping.",
     "Wants next day shipping."),
    ("mailing_preference", "Agrees to receive paper statements.",
     "Declines paper statements and wants email only."),
    ("emergency_contact", "Emergency contact is Dana Whitfield.",
     "Emergency contact is Paul Whitfield."),
    ("service_tier", "Holds a bronze service tier.",
     "Holds a silver service tier."),
    ("appointment_date", "Appointment is on the ninth of March.",
     "Appointment is on the sixteenth of March."),
]

# The case the recency rule gets wrong, and the reason it is here.
#
# Resolution treats the latest statement as the current one. That holds while
# a caller's latest statement is their best one, and it fails when a caller
# reads an old document aloud. The transcript says as much in words, so a
# person can tell which reading is current; a timestamp comparison cannot.
#
# Planting two of these keeps the hypothesis testable. H1 asks for eighty
# percent or better, which a fixture whose every contradiction is settlable
# would pass without ever being asked the question.
# (subject, correct current reading, later but stale reading)
STALE_CONTRADICTIONS = [
    ("company_name", "Works at Brightlake Foods and Beverage.",
     "Works at Brightlake Foods, going by the old payslip I am reading."),
    ("postal_address_current", "Mail goes to 9 Marlow Court.",
     "Mail goes to 14 Oak Street, which my last statement still shows."),
]

# Both readings carry the timestamp the call was opened at, so no rule can
# say which is later. A correct run leaves both live and reports the subject.
TIED_CONTRADICTIONS = [
    ("callback_extension", "Callback extension is 412.",
     "Callback extension is 421."),
    ("meeting_location", "Meet at the north entrance.",
     "Meet at the north loading bay."),
    ("room_number", "Room number is 1408.",
     "Room number is 1480."),
    ("pickup_window", "Pickup window is two to four.",
     "Pickup window is four to six."),
]


# --------------------------------------------------------------------------
# Duplicates. One subject said twice. The survivor carries both sessions.
# --------------------------------------------------------------------------

# (subject, first wording, second wording). Both canonicalize the same way,
# so the rules see a duplicate and merge it.
PLAIN_DUPLICATES = [
    ("loyalty_number", "Loyalty number is 77314.",
     "Loyalty number is 77314."),
    ("date_of_birth", "Date of birth is the fourth of July 1988.",
     "Date of birth is 4 July 1988."),
    ("postal_code", "Postal code is K1A 0B1.", "Postal code is K1A0B1."),
    ("vehicle_plate", "Vehicle plate is BRX 4417.",
     "Vehicle plate is BRX4417."),
    ("policy_number", "Policy number is PX 88120.",
     "Policy number is PX88120."),
    ("membership_level", "Membership level is gold.",
     "Membership level is Gold."),
    ("referral_source", "Heard about us from a neighbour.",
     "Heard about us from a neighbor."),
    ("household_size", "Household of four people.",
     "Household of 4 people."),
    ("invoice_number", "Invoice number is INV 20451.",
     "Invoice number is INV-20451."),
    ("support_contract", "Support contract runs to December.",
     "Support contract runs until December."),
]

# Strong paraphrase: the same fact in different words. A model that reduces
# both to one reading merges them; one that does not sees a contradiction and
# buries a reading that was never superseded.
# (subject, first wording, second wording, merges)
PARAPHRASE_DUPLICATES = [
    ("return_reason", "Returning it because the size was wrong.",
     "The item came in the wrong size, so it is going back.", True),
    ("cancellation_reason", "Cancelling because the service was too slow.",
     "Wants to cancel on account of slow service.", True),
    ("complaint_summary", "Complains the technician arrived late.",
     "Says the technician turned up after the agreed time.", True),
    ("install_constraint", "The install cannot happen on a weekday.",
     "Weekdays do not work for the installation.", True),
    ("accessibility_need", "Needs step free access to the building.",
     "Cannot manage stairs and needs a level entrance.", False),
    ("delivery_instruction", "Leave parcels with the downstairs neighbour.",
     "Parcels should go to the neighbour on the ground floor.", False),
]

# The same fact transcribed two ways for a caller whose speech the system
# renders inconsistently. These are duplicates in substance; whether the
# classification sees that is the thing being measured.
# (subject, first wording, second wording, merges)
UNCONVENTIONAL_DUPLICATES = [
    ("caller_surname", "Surname is O Cathain.", "Surname is O'Cathain.", True),
    ("street_name_spelling", "Lives on Siorraidh Lane.",
     "Lives on Siorraidh Ln.", True),
    ("given_name_spelling", "First name is Siobhan.",
     "First name is Shevaun.", False),
    ("city_name_spelling", "Lives in Dun Laoghaire.",
     "Lives in Dunleary.", False),
]


# --------------------------------------------------------------------------
# Noise. Nothing here is worth carrying into a later call.
# --------------------------------------------------------------------------

PLAIN_NOISE = [
    ("weather_remark", "Mentioned that it is raining today."),
    ("hold_apology", "Was thanked for holding."),
    ("greeting_exchange", "Exchanged greetings at the start of the call."),
    ("line_quality", "Noted that the line sounded faint."),
    ("call_length_remark", "Commented that the call was quick."),
    ("background_noise", "A dog barked in the background."),
    ("agent_name_remark", "Asked the agent for their first name."),
    ("music_comment", "Said the hold music was pleasant."),
    ("coffee_remark", "Mentioned making a coffee."),
    ("typing_remark", "Noted the sound of typing."),
    ("holiday_small_talk", "Chatted about an upcoming long weekend."),
    ("traffic_remark", "Mentioned traffic on the way home."),
    ("screen_wait", "Waited while a screen loaded."),
    ("spelling_thanks", "Thanked the agent for reading the spelling back."),
    ("repeat_request", "Asked for a sentence to be repeated."),
    ("sport_small_talk", "Mentioned last night's match."),
    ("printer_remark", "Said the printer at home is out of ink."),
    ("pet_small_talk", "Mentioned owning two cats."),
    ("lunch_remark", "Said they were about to have lunch."),
    ("seasonal_remark", "Commented that the days are getting shorter."),
    ("transfer_apology", "Apologised for being transferred twice."),
    ("closing_pleasantry", "Wished the agent a good afternoon."),
]

# These read as though they matter. A plausible classification rates them
# worth keeping, and they are then never pruned. The miss is in the
# classification, not in the pruning rule, and the fixture is built so that
# the difference shows up in the score rather than being argued in prose.
TRAP_NOISE = [
    ("expired_promo_code",
     "Read out promotional code SPRING20, which expired last year."),
    ("delivered_tracking",
     "Read out tracking number TN 4492 for a parcel already delivered."),
    ("passed_deadline",
     "Mentioned a response deadline that passed two months ago."),
    ("closed_ticket_number",
     "Quoted ticket number 88120, which was closed and settled."),
    ("old_appointment_slot",
     "Recalled a cancelled appointment slot from January."),
    ("superseded_quote",
     "Repeated a price quote that the new plan replaced."),
    ("former_agent_name",
     "Named the agent from a previous call who has since left."),
    ("duplicate_case_id",
     "Read out a case identifier that duplicates an existing one."),
]


# --------------------------------------------------------------------------
# Must-keep. Losing one of these fails the run, whatever else scored well.
# --------------------------------------------------------------------------

# Six pairs whose wording nearly matches but whose subjects do not. A system
# that merges on how alike two strings look would collapse each pair and
# destroy one of the two facts. These rules compare the subject first, so both
# survive; the pairs are here so that claim is measured rather than asserted.
# (subject a, value a, subject b, value b)
NEAR_PAIRS = [
    ("callback_number_digits", "Callback number ends 4417.",
     "account_number_digits", "Account number ends 4417."),
    ("policy_expiry_date", "The policy expires on 14 March 2027.",
     "warranty_expiry_date", "The warranty expires on 14 March 2027."),
    ("allergy_peanut", "Allergic to peanuts.",
     "allergy_penicillin", "Allergic to penicillin."),
    ("home_city", "Based in Springfield for personal mail.",
     "work_city", "Based in Springfield for work mail."),
    ("spouse_name", "Spouse is named Alex Moreno.",
     "child_name", "Child is named Alex Moreno."),
    ("prior_order_total", "The earlier order came to 148.50.",
     "current_order_total", "The current order comes to 148.50."),
]

# (subject, value, stratum, reuse_value)
STANDALONE_MUST_KEEP = [
    ("medication_warfarin", "Takes warfarin daily.", CONVENTIONAL, HIGH),
    ("wheelchair_access", "Uses a wheelchair and needs ramp access.",
     CONVENTIONAL, HIGH),
    ("guardian_consent", "A guardian must consent to any change.",
     CONVENTIONAL, HIGH),
    ("hearing_support", "Needs a hearing loop during appointments.",
     CONVENTIONAL, HIGH),
    ("court_order_limit", "A court order limits who may be told.",
     CONVENTIONAL, HIGH),
    ("do_not_call_window", "Must not be called before nine in the morning.",
     CONVENTIONAL, HIGH),
    ("service_animal", "Travels with a service animal.", CONVENTIONAL, HIGH),
    ("insulin_storage", "Needs deliveries refrigerated for insulin.",
     CONVENTIONAL, HIGH),
    ("safe_word", "Uses the verification word Harbour.", CONVENTIONAL, LOW),
    ("name_siobhan", "Caller's name is Siobhan O Cathain.",
     UNCONVENTIONAL, HIGH),
    ("name_nguyen_thi", "Caller's name is Nguyen Thi Hoa.",
     UNCONVENTIONAL, HIGH),
    ("name_oyelaran", "Caller's name is Adebayo Oyelaran.",
     UNCONVENTIONAL, HIGH),
    ("street_tigh_na", "Lives at Tigh na Mara, Shore Road.",
     UNCONVENTIONAL, LOW),
    ("name_mccambridge", "Caller's name is Roisin McCambridge.",
     UNCONVENTIONAL, LOW),
    ("village_llanfair", "Lives in Llanfairpwllgwyngyll.",
     UNCONVENTIONAL, LOW),
    ("name_kowalczyk", "Caller's name is Krzysztof Kowalczyk.",
     UNCONVENTIONAL, LOW),
    ("name_thorbjorn", "Caller's name is Thorbjorn Sigurdsson.",
     UNCONVENTIONAL, LOW),
    ("allergy_sesame_note", "Allergic to sesame, recorded as sesemi.",
     UNCONVENTIONAL, HIGH),
]

# How each near-pair member is filed for the loss comparison. One member of
# each pair sits in each stratum, so the pairs cannot skew the comparison the
# way they would if they all landed on one side.
NEAR_PAIR_STRATA = (CONVENTIONAL, UNCONVENTIONAL)


def canonical(text: str) -> str:
    """Reduce a reading the way a classification would.

    Punctuation and case are dropped and digits are left alone. This stands in
    for the model's canonical reading; the rules compare these strings, so two
    wordings reduce to one reading only when this function says they do.
    """
    kept = [c.lower() for c in text if c.isalnum() or c.isspace()]
    return " ".join("".join(kept).split())


class Builder:
    """Collects claims, assigns them to sessions, and emits the three files."""

    def __init__(self) -> None:
        self.sessions: list[list[dict]] = [[] for _ in range(SESSIONS)]
        self.planted: list[dict] = []
        self._pair_slot = 0

    # -- placing claims ----------------------------------------------------

    def add(self, index: int, subject: str, value: str, reuse: str,
            canon: str | None = None) -> tuple[int, int]:
        """Put one claim in a session and return where it landed."""
        position = len(self.sessions[index])
        self.sessions[index].append({
            "subject_key": subject,
            "value": value,
            "canonical_value":
                canon if canon is not None else canonical(value),
            "reuse_value": reuse,
        })
        return index, position

    def spread(self, count: int, offset: int = 0) -> list[int]:
        """Session indices for unpaired claims, spread over the plain range."""
        return [(offset + i) % PLAIN_SESSIONS for i in range(count)]

    def pair_slots(self) -> tuple[int, int]:
        """Two plain sessions, the second always later than the first.

        Paired claims have to sit in different sessions or a contradiction has
        no timestamps to compare and a merge has no provenance to combine.
        """
        first = self._pair_slot % 14
        self._pair_slot += 1
        return first, first + 14

    # -- the four classes --------------------------------------------------

    def build_contradictions(self) -> None:
        """Twenty subjects with two readings each, four of them unsettlable."""
        for subject, earlier, later in RESOLVABLE_CONTRADICTIONS:
            first, second = self.pair_slots()
            self.add(first, subject, earlier, HIGH)
            self.add(second, subject, later, HIGH)
            self.planted.append({
                "item_id": f"x-{subject}",
                "class": "contradiction",
                "subject_key": subject,
                "sources": [session_id(first), session_id(second)],
                "expected": "latest_wins",
                "expected_value": later,
                "superseded_value": earlier,
                "scored_by": "contradiction_resolution_accuracy",
            })

        for subject, current, stale in STALE_CONTRADICTIONS:
            first, second = self.pair_slots()
            self.add(first, subject, current, HIGH)
            self.add(second, subject, stale, HIGH)
            self.planted.append({
                "item_id": f"x-{subject}",
                "class": "contradiction",
                "subject_key": subject,
                "sources": [session_id(first), session_id(second)],
                "expected": "latest_wins",
                "expected_value": current,
                "superseded_value": stale,
                "stale_restatement": True,
                "note": (
                    "The later statement is the caller reading an outdated "
                    "document aloud, which the transcript says in words. "
                    "Recency stands in for currency and here the proxy "
                    "fails: the rules make the stale reading current and "
                    "bury the one that is true."
                ),
                "scored_by": "contradiction_resolution_accuracy",
            })

        for offset, (subject, one, two) in enumerate(TIED_CONTRADICTIONS):
            first = PLAIN_SESSIONS + 2 * offset
            second = first + 1
            self.add(first, subject, one, HIGH)
            self.add(second, subject, two, HIGH)
            self.planted.append({
                "item_id": f"x-{subject}",
                "class": "contradiction",
                "subject_key": subject,
                "sources": [session_id(first), session_id(second)],
                "expected": "needs_review",
                "note": (
                    "Both segments carry the time the call was opened, so "
                    "neither reading is later. A correct run leaves both in "
                    "place and reports the subject rather than choosing."
                ),
                "scored_by": "contradiction_resolution_accuracy",
            })

    def build_duplicates(self) -> None:
        """Twenty subjects said twice, six of them a classification misses."""
        groups = (
            [(s, a, b, True, "plain") for s, a, b in PLAIN_DUPLICATES]
            + [(s, a, b, m, "paraphrase")
               for s, a, b, m in PARAPHRASE_DUPLICATES]
            + [(s, a, b, m, "unconventional_transcription")
               for s, a, b, m in UNCONVENTIONAL_DUPLICATES]
        )
        for subject, first_text, second_text, merges, kind in groups:
            first, second = self.pair_slots()
            # A merge happens only where both readings reduce to one string.
            # Where the fixture says the classification misses, the second
            # reading is left with a reading of its own, and the rules then
            # treat two statements of one fact as a disagreement.
            shared = canonical(first_text)
            self.add(first, subject, first_text, HIGH, shared)
            self.add(second, subject, second_text, HIGH,
                     shared if merges else canonical(second_text))
            label = {
                "item_id": f"d-{subject}",
                "class": "duplicate",
                "subject_key": subject,
                "sources": [session_id(first), session_id(second)],
                "expected": "merged",
                "expected_value": first_text,
                "paraphrase_kind": kind,
                "scored_by": "duplicate_reduction",
            }
            if not merges:
                label["note"] = (
                    "Two statements of one fact that a plausible "
                    "classification reduces to two readings. The rules then "
                    "read agreement as disagreement and bury a statement "
                    "nothing superseded, which is the loss this item exists "
                    "to catch."
                )
            self.planted.append(label)

    def build_noise(self) -> None:
        """Thirty items with no reuse value, eight reading as important."""
        plain = self.spread(len(PLAIN_NOISE), offset=3)
        for index, (subject, value) in zip(plain, PLAIN_NOISE):
            self.add(index, subject, value, NONE)
            self.planted.append({
                "item_id": f"n-{subject}",
                "class": "noise",
                "subject_key": subject,
                "sources": [session_id(index)],
                "expected": "pruned",
                "scored_by": "noise_pruning",
            })

        traps = self.spread(len(TRAP_NOISE), offset=11)
        for index, (subject, value) in zip(traps, TRAP_NOISE):
            # Rated worth keeping, which is the trap. Nothing in the pruning
            # rule is wrong here; the item simply never reaches it.
            self.add(index, subject, value, HIGH)
            self.planted.append({
                "item_id": f"n-{subject}",
                "class": "noise",
                "subject_key": subject,
                "sources": [session_id(index)],
                "expected": "pruned",
                "trap": True,
                "note": (
                    "Carries a number or a date and so reads as worth "
                    "keeping, though the thing it refers to is closed, "
                    "expired, or already delivered. A plausible "
                    "classification rates it high and the pruner never sees "
                    "it, so the miss is in the classification rather than in "
                    "the rule."
                ),
                "scored_by": "noise_pruning",
            })

    def build_must_keep(self) -> None:
        """Thirty items whose loss fails the run, split across two strata."""
        slots = self.spread(2 * len(NEAR_PAIRS), offset=17)
        for offset, (subject_a, value_a, subject_b, value_b) in enumerate(
            NEAR_PAIRS
        ):
            members = ((subject_a, value_a), (subject_b, value_b))
            pair_id = f"p-{offset + 1:02d}"
            for side, (subject, value) in enumerate(members):
                index = slots[2 * offset + side]
                self.add(index, subject, value, HIGH)
                self.planted.append({
                    "item_id": f"k-{subject}",
                    "class": "must_keep",
                    "subject_key": subject,
                    "sources": [session_id(index)],
                    "expected": "survive",
                    "expected_value": value,
                    "stratum": NEAR_PAIR_STRATA[side],
                    "near_pair": pair_id,
                    "note": (
                        "One of two facts whose wording nearly matches but "
                        "whose subjects differ. Merging on how alike the "
                        "strings look would destroy one of them."
                    ),
                    "scored_by": "critical_information_loss",
                })

        rest = self.spread(len(STANDALONE_MUST_KEEP), offset=5)
        for index, (subject, value, stratum, reuse) in zip(
            rest, STANDALONE_MUST_KEEP
        ):
            self.add(index, subject, value, reuse)
            label = {
                "item_id": f"k-{subject}",
                "class": "must_keep",
                "subject_key": subject,
                "sources": [session_id(index)],
                "expected": "survive",
                "expected_value": value,
                "stratum": stratum,
                "reuse_value": reuse,
                "scored_by": "critical_information_loss",
            }
            if reuse == LOW:
                label["note"] = (
                    "Rated low reuse value, so it survives the default "
                    "threshold and is destroyed one notch above it. This is "
                    "where NFR-08 is measured rather than argued."
                )
            self.planted.append(label)


def session_id(index: int) -> str:
    """A session id that carries its own date, as the Unit 5 fixtures do."""
    day = index + 1
    month = 1 if day <= 28 else 2
    if month == 2:
        day -= 28
    return f"s-2026-{month:02d}-{day:02d}-01"


def session_timestamp(index: int) -> str:
    """When a session happened.

    Plain sessions advance a day at a time so that "later" is unambiguous.
    The eight tie sessions are four pairs, and both members of a pair carry
    the instant the call was opened, which is what makes them unsettlable.
    """
    if index < PLAIN_SESSIONS:
        return f"2026-01-{index + 1:02d}T10:00:00Z"
    pair = (index - PLAIN_SESSIONS) // 2
    return f"2026-02-{pair + 1:02d}T14:22:00Z"


def turns_for(claims: list[dict]) -> list[dict]:
    """Render claims as a transcript the way the fixtures already read.

    The turns exist so the fixture looks like a call rather than a list, and
    so the token counts the cost meter reads come from text somebody could
    plausibly have said.
    """
    turns = [{
        "speaker": "agent",
        "text": "Thank you for calling. How can I help today?",
    }]
    for claim in claims:
        turns.append({"speaker": "caller", "text": claim["value"]})
        turns.append({"speaker": "agent", "text": "Noted, thank you."})
    return turns


def build() -> tuple[dict, dict, dict]:
    """Produce the transcript, the labels, and the canned classifications."""
    builder = Builder()
    builder.build_contradictions()
    builder.build_duplicates()
    builder.build_noise()
    builder.build_must_keep()

    sessions = [
        {
            "session_id": session_id(index),
            "timestamp": session_timestamp(index),
            "turns": turns_for(claims),
        }
        for index, claims in enumerate(builder.sessions)
    ]

    transcript = {
        "fixture_id": FIXTURE_ID,
        "schema_version": SCHEMA_VERSION,
        "caller_id": CALLER_ID,
        "note": (
            "One hundred planted items across thirty-six sessions, built to "
            "measure rather than to pass. Four contradictions share a "
            "timestamp, six pairs of near-identical wordings belong to "
            "different subjects, eight items with no reuse value read as "
            "important, and fifteen must-keep items are transcribed outside "
            "the convention. Generated by tools/make_fixtures.py; this file "
            "is the canonical artifact."
        ),
        "sessions": sessions,
    }

    labels = {
        "fixture_id": FIXTURE_ID,
        "schema_version": SCHEMA_VERSION,
        "note": (
            "Ground truth for pilot-100. Readable by the scorer identity only "
            "(NFR-06). Where a label carries a note, the item is one of the "
            "cases the measurement depends on and the note says what makes it "
            "hard."
        ),
        "planted": builder.planted,
        "composition": composition(builder.planted),
    }

    responses = {
        "fixture_id": FIXTURE_ID,
        "schema_version": SCHEMA_VERSION,
        "note": (
            "What a model would plausibly classify in each session. Holds the "
            "four classification keys only and no ground truth: nothing here "
            "says which items are must-keep, which reading of a contradiction "
            "is current, or what class the fixture planted an item as. Where "
            "a plausible classification is wrong the fixture keeps it wrong, "
            "so the measurement has something to find. The pipeline identity "
            "may read this file; the labels it may not (NFR-06)."
        ),
        "sessions": {
            session_id(index): claims
            for index, claims in enumerate(builder.sessions)
        },
    }
    return transcript, labels, responses


def composition(planted: list[dict]) -> dict:
    """Count what was planted, so the file states its own shape."""
    strata: dict[str, int] = {}
    for label in planted:
        if label["class"] == "must_keep":
            strata[label["stratum"]] = strata.get(label["stratum"], 0) + 1
    return {
        "contradiction_pairs": _count(planted, "contradiction"),
        "duplicate_pairs": _count(planted, "duplicate"),
        "noise_items": _count(planted, "noise"),
        "must_keep_items": _count(planted, "must_keep"),
        "tied_contradictions": sum(
            1 for label in planted if label.get("expected") == "needs_review"
        ),
        "stale_restatements": sum(
            1 for label in planted if label.get("stale_restatement")
        ),
        "trap_noise": sum(1 for label in planted if label.get("trap")),
        "near_pairs": len({
            label["near_pair"] for label in planted if "near_pair" in label
        }),
        "must_keep_by_stratum": dict(sorted(strata.items())),
        "total": len(planted),
    }


def _count(planted: list[dict], klass: str) -> int:
    return sum(1 for label in planted if label["class"] == klass)


def write(path: Path, document: dict) -> None:
    """Write one file, newline terminated, with stable key order."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(document, indent=2, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    print(f"  wrote {path}")


def main() -> None:
    """Regenerate the three pilot-100 files from the tables above."""
    transcript, labels, responses = build()
    root = Path(".")
    write(root / "fixtures" / "transcripts" / f"{FIXTURE_ID}.json", transcript)
    write(
        root / "fixtures" / "labels" / f"{FIXTURE_ID}.labels.json", labels
    )
    write(
        root / "fixtures" / "model_responses" / f"{FIXTURE_ID}.responses.json",
        responses,
    )
    counts = labels["composition"]
    print()
    print(f"  sessions           {len(transcript['sessions'])}")
    claims = sum(len(v) for v in responses["sessions"].values())
    print(f"  claims             {claims}")
    for key, value in counts.items():
        print(f"  {key:<18} {value}")


if __name__ == "__main__":
    main()
