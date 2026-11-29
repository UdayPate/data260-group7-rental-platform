# Qualitative cases (spec 7.3.3)

Seven debates from the live 50-request benchmark: three where the system was wrong, three where the Fairness Auditor
changed the outcome, and one deadlock resolved by the chair's rule. Task and trace ids are from
`tests/evaluation/results/full.json` (and `no_auditor.json` for the without-Auditor runs).

**How the round messages were traced.** The debate is deterministic code, so `tests/evaluation/cases/debate_offline.py`
replays it with the agents' own functions and the chair's rule. The replay matches the live recommendation and consensus
flag in **200 of 200** runs (50 requests × full, no Auditor, matcher-v2, matcher only). The real stored events of each case
can be printed with `tests/evaluation/cases/extract_cases.py` (reads the `xenia_eval` MongoDB) into `cases/transcripts/`.

Votes follow the code: the Matcher and the Risk agent keep their round-0 pick; the Fairness Auditor switches to the Risk
agent's pick only when its own pick has a risk flag. Most votes wins; a tie goes to fewer risk flags, then the lower price.

## Three cases where the system was wrong

### W1 · q33, budget student: a single risk flag buys a room that costs twice as much

Request: "2 nights in Mountain View for 1, under $170, wifi, rating at least 4.0". task_291, trace `26c3d5f5-0c1e-428e-b7ed-069c6a7c0a71`.

| Round | What happened |
| --- | --- |
| 0 | Matcher: **pe_180** Compact Private Room, $69, rating 4.38 (score 0.82). Risk: **pe_160** Quiet Guest Suite, $146, 4.92 (0.98). Auditor: pe_180. Disagreement 0.33. |
| 1 | Chair asks the Matcher why "host replies to only 75% of messages" should not lower pe_180, and the Risk agent why pe_160 is worth $77 more a night. |
| 2 | Matcher keeps pe_180. Risk keeps pe_160. The Auditor's own pick (pe_180) has a risk flag, so it **switches** to pe_160. |
| Result | pe_160, 2 votes to 1, consensus. |

**Why it is wrong.** The labelers' top two are pe_159 ($65) and pe_180 ($69); pe_160 is not in their top 10 for a student
at all. The Auditor's switch rule looks only at whether its own pick has a flag, not at what the switch costs: a 75% reply
rate turned into a vote for a room 112% more expensive. **Fix:** let the Auditor switch only when the alternative is within
a set price gap (for example 25%), or use the student weights proposed in `fairness.md` case 1.

### W2 · q43, long stay: one flagged listing swapped for another, and the best one buried by review count

Request: "Long stay from 2027-05-10 to 2027-06-01 in Campbell for 3, under $280, kitchen, washer". task_301, trace `a814d443-78e6-405b-9f9a-290797746178`.

| Round | What happened |
| --- | --- |
| 0 | Matcher: **pe_212** Compact Condo, $188, host replies to 70%. Risk: **pe_214** Quiet Condo, $209, host **unverified**. Auditor: pe_212. Disagreement 0.33. |
| 2 | The Auditor's pick has a flag (70% replies), so it switches to pe_214, which has a flag of its own (unverified host). |
| Result | pe_214, consensus. The labelers' #1 is 8th in the list. |

**Why it is wrong.** The labelers' #1, **pe_204** (Hillside Condo, $154, verified host replying to 95%, every amenity), has
only 13 reviews, and matcher-v1's review-count term holds it at 8th. With matcher-v2 it ranks 2nd. Second issue: the switch
rule does not check whether the listing it switches to is flag-free. **Fixes:** matcher-v2 (already evaluated), and switch
only to a pick with fewer flags than one's own.

### W3 · q48, long stay: the right pick, but a top 10 that ignores the washer

Request: "Long stay from 2027-11-01 to 2027-11-29 in Campbell for 1, under $220, kitchen, washer, parking". task_305, trace `5801e093-4b25-4152-a0f4-16a8c00d585b`.

Round 0: Matcher **pe_213** (Cozy Private Room, $52, rating 3.86, host replies to 62%); Risk and Auditor **pe_193**
(Spacious Apartment, $108, 4.89). Result: pe_193, the labelers' #1, by consensus.

**Why it is still wrong.** Precision@10 drops from 10 (baseline) to 7: amenities are a weight in the Matcher, not a
must-have, so listings missing the washer or kitchen stay in its top 10 ahead of suitable ones. For a 28-night stay a
missing washer is a deal-breaker. **Fix:** treat amenities as must-haves for long stays, or move listings that miss a
requested amenity below every listing that has them all (the rule already used for must-haves).

## Three cases where the Fairness Auditor changed the outcome

Without the Auditor, any 1–1 split between the Matcher and the Risk agent is a tie, and the rule picks the listing with
fewer flags, then the **cheaper** one. With the Auditor there is a third vote.

| Case | Without Auditor | With Auditor | Labelers' #1 | Effect |
| --- | --- | --- | --- | --- |
| **A1 · q03 business** (task_260) | Matcher pe_107 ($77, rating 4.21, **192 reviews**) vs Risk pe_118 ($120, 4.89, 28 reviews): tie, cheaper pe_107 wins | Auditor also ranks **pe_118** first (it ignores review count, which lifts pe_107 in the Matcher): 2–1 | pe_118 | rank of labelers' #1: **5 → 1** |
| **A2 · q24 family** (task_282) | Matcher pe_152 ($195 condo) vs Risk pe_173 ($409 house for 6): tie, cheaper pe_152 | Auditor's own pick pe_161 has two flags (pending host, 70% replies), so it switches to **pe_173**: 2–1 | pe_173 | **6 → 1** |
| **A3 · q23 family** (task_281) | Matcher pe_024 ($229, 4.24) vs Risk pe_027 ($304, 4.96, 17 reviews): tie, cheaper pe_024 | Auditor ranks **pe_027** first: 2–1 | pe_044 ($278, 206 reviews) | **2 → 3** (worse) |

A3 is worse on the metric but not on the pick: the debate moves from the labelers' 3rd choice (pe_024) to their 2nd
(pe_027). The labelers' #1 slips one place in the list because the new pick is put first. Across all 10 requests where the
Auditor changed the pick, the labelers' #1 rose in 6, fell in 2, and stayed in 2 (`fairness.md`).

## Deadlock with forced resolution · q46

Request: "Long stay from 2027-09-06 to 2027-09-27 in Mountain View for 1, under $280, kitchen, washer, rating at least 4.2".
task_304, trace `0f279813-56e7-4b95-9e3e-8390916d3328`.

| Round | What happened |
| --- | --- |
| 0 | Matcher: **pe_164** Spacious Guest Suite, $110, rating 4.80, host replies to **62%** (score 0.863; pe_155 is 0.862). Risk: **pe_160** Quiet Guest Suite, $146, 4.92. Auditor: **pe_155** Modern Guest Suite, $122, 4.94. Three different picks: disagreement **0.67**. |
| 1 | Chair challenges the Matcher on the 62% reply rate, the Risk agent on the $36 premium, and the Auditor on popularity. |
| 2 | All three keep their picks (the Auditor's pick has no flag, so it does not switch). Votes 1–1–1. |
| Rule | No majority. Fewest risk flags removes pe_164; pe_155 and pe_160 both have none, so the **lower price wins: pe_155**. |
| Result | pe_155, `consensus: false`, `decision_rule` = the written rule, dissent from the Matcher (pe_164) and the Risk agent (pe_160), shown in the dissent note. |

**Evaluation of the rule.** Here it chose well: pe_155 is every agent's 1st or 2nd choice (rank sum 5, against 14 for
pe_160 and 17 for pe_164). The labelers ranked it 6th and their #1 (pe_177, $130, 214 reviews) was nobody's first pick, so
no tie rule could have reached it. Across all 7 deadlocks in the benchmark (q20, q27, q32, q36, q39, q42, q46), the written
rule and a rank-sum (Borda) rule give the **same mean rank of the labelers' #1: 3.14**. There is no evidence for changing it.
Its weakness is that it ignores score margins: the Matcher preferred pe_164 over pe_155 by 0.001.
