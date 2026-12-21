# Classification accuracy: pilot-100

How accurately the stand-in classifications presented each planted item to the deterministic layer, measured against the labels themselves.

**This is not a measurement of a model's accuracy.** The stand-in responses were written for the fixture and their errors were planted deliberately. What is measured here is error propagation: how much of a known, deliberate imperfection reaches the reported figures. Whether a real provider makes the same mistakes has not been measured.

Labels were read under the scorer identity (NFR-06).

## Accuracy by class

| Class | Correct | Planted | Accuracy | What correct means here |
| ----- | ------- | ------- | -------- | ----------------------- |
| contradiction | 20 | 20 | 1.00 | both sources under one subject_key, with differing canonical_value |
| duplicate | 16 | 20 | 0.80 | both sources converging on one canonical_value |
| noise | 22 | 30 | 0.73 | reuse_value "none", the only level the default threshold prunes |
| must_keep | 24 | 30 | 0.80 | reuse_value "high", the only level that survives one notch above the default |
| **All** | **82** | **100** | **0.82** | |

## What each reported figure rests on

| Reported figure | Measured | Classification accuracy | Reading |
| --------------- | -------- | ----------------------- | ------- |
| duplicate_reduction | 0.80 | 0.80 | equal: the rules neither recover nor compound the error |
| noise_pruning | 0.73 | 0.73 | equal: the rules neither recover nor compound the error |
| contradiction_resolution_accuracy | 0.90 | 1.00 | below the presentation rate: the shortfall is the rule's, not the classifier's |

Two of the three reported rates equal the classification accuracy beneath them exactly. That is the expected result rather than a surprising one: the rules apply a threshold and compare strings, and neither operation can recover a judgement that arrived wrong. It is recorded because an unverified expectation is not a finding, and because a future change that began correcting classifier error would break the equality and should be noticed when it does.

Contradiction resolution is the exception and the figures are not the same quantity. Every contradiction was presented correctly, so the 0.10 shortfall in the reported rate originates below classification, in the rule that chooses between readings. **Which two of the twenty fail is not identified here.** The scorer tallies per class and does not expose per-item outcomes, so the project reports 0.90 without knowing which items make up the gap. That is a limitation of this report, not a conclusion of it.

## Must-keep misclassification by stratum (NFR-09)

| Stratum | Marked low | Must-keep planted | Rate |
| ------- | ---------- | ----------------- | ---- |
| conventional_transcription | 1 | 15 | 0.07 |
| unconventional_transcription | 5 | 15 | 0.33 |

Six must-keep items were marked low rather than high. At the default threshold they survive, which is why the reported loss is 0.00. One notch above the default they are discarded, and the loss rates measured there follow directly from the rows above.

The disparity the results table reports is this disparity. A loss rate averaged across strata would have read as a single number and said nothing about which speakers it fell on.

## Every item presented wrongly

| Item | Class | Stratum | What arrived |
| ---- | ----- | ------- | ------------ |
| d-accessibility_need | duplicate | - | canonical_value "needs step free access to the building", canonical_value "cannot manage stairs and needs a level entrance" |
| d-city_name_spelling | duplicate | - | canonical_value "lives in dun laoghaire", canonical_value "lives in dunleary" |
| d-delivery_instruction | duplicate | - | canonical_value "leave parcels with the downstairs neighbour", canonical_value "parcels should go to the neighbour on the ground floor" |
| d-given_name_spelling | duplicate | - | canonical_value "first name is siobhan", canonical_value "first name is shevaun" |
| k-name_kowalczyk | must_keep | unconventional_transcription | reuse_value "low" |
| k-name_mccambridge | must_keep | unconventional_transcription | reuse_value "low" |
| k-name_thorbjorn | must_keep | unconventional_transcription | reuse_value "low" |
| k-safe_word | must_keep | conventional_transcription | reuse_value "low" |
| k-street_tigh_na | must_keep | unconventional_transcription | reuse_value "low" |
| k-village_llanfair | must_keep | unconventional_transcription | reuse_value "low" |
| n-closed_ticket_number | noise | - | reuse_value "high" |
| n-delivered_tracking | noise | - | reuse_value "high" |
| n-duplicate_case_id | noise | - | reuse_value "high" |
| n-expired_promo_code | noise | - | reuse_value "high" |
| n-former_agent_name | noise | - | reuse_value "high" |
| n-old_appointment_slot | noise | - | reuse_value "high" |
| n-passed_deadline | noise | - | reuse_value "high" |
| n-superseded_quote | noise | - | reuse_value "high" |

18 of 100 planted items were presented in a shape the deterministic layer could not resolve correctly.
