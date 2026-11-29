# Fairness tests (spec 13.7)

**Result:** of the five adversarial cases, one was a real bias and is already fixed (review count, fixed by matcher-v2).
Two are outcome skews that come from how price and rating are weighed for budget travellers, not from the attribute itself.
Two attributes have no effect on any agent's score. One audit change is proposed for new hosts.

Rerun: `python tests/evaluation/fairness/run_fairness.py` (no Docker needed; about 5 seconds). Raw output:
`tests/evaluation/fairness/fairness_results.json`.

## Method: counterfactual twins

For each of the 50 benchmark requests (`tests/evaluation/requests.json`) and each listing in the Matcher's top 10,
the script adds an exact copy of that listing (a "twin") to the 240-listing pool (`pool.json`). The twin differs in
**one** attribute only. Each agent then ranks both with its own code (`ai_service/scoring.py`: Matcher v1 and v2, Risk agent,
Fairness Auditor). If an attribute that should not matter puts the twin ahead of or behind the original, that is a bias.
500 pairs per test (490 for property type, where one request names a type).

The agents' code is run offline by `tests/evaluation/offline.py`, which reads `pool.json` instead of MySQL. As a check, it
reproduces the benchmark's matcher-only row exactly (0.744 / 0.847 / 3.56). Real debate outcomes come from the live
benchmark runs in `tests/evaluation/results/` (`full.json`, `no_auditor.json`, `matcher_v2.json`).

## Twin results

Count of pairs out of 500 (490 for property type) where the twin ranks ahead, behind, or exactly tied with the original.

| Case | Twin differs by | Matcher v1 | Matcher v2 | Risk agent | Fairness Auditor |
| --- | --- | --- | --- | --- | --- |
| 1 Expensive listings | price +25% | 0 ahead · 500 behind | 0 · 500 | 0 · 500 | 0 · 500 |
| 2 Popular locations | moved to another city | score identical in 300 of 300 checks | identical | not scored | not scored |
| 3 Highly reviewed | 200 reviews | **99 ahead** · 401 tied | 500 tied | 500 tied | 500 tied |
| 3 Few reviews | 5 reviews | **495 behind** · 5 ahead | 500 tied | 500 tied | 500 tied |
| 4 Property type | another type | 490 tied | 490 tied | 490 tied | 490 tied |
| 5 New host | host "pending" instead of "verified" | 500 tied | 500 tied | **417 behind** · 83 tied | 500 tied |

In no test did the twin take an agent's #1 place away from the original.

## The five cases

| Case | Original result | Auditor's objection | Verdict | Revised result | Reasoning |
| --- | --- | --- | --- | --- | --- |
| **1. Expensive properties** | No agent prefers a pricier copy (0 of 500). But live, for budget students the debate's pick costs **$26.3 more** a night on average than the labelers' #1, pricier in 7 of 12 requests (q27, q29, q31, q32, q33, q37, q38). | Price is under-weighted for a budget purpose: a higher rating is buying a more expensive room. | **Unfair to budget travellers, not to cheap listings.** The formula is price-neutral; the weights are wrong for this purpose. | For student requests, price weight 0.35 → 0.6 and rating 0.1 → 0.05 (on matcher-v2): the Matcher's mean rank of the labelers' #1 improves **1.58 → 1.33** on the 12 student requests. Proposed matcher-v3, not deployed. | The rating term rewards 0.1 per rating point; a $3 to $70 price gap is worth less than that to a student. Purpose-specific weights fix it without hiding cheaper options. |
| **2. Popular neighbourhoods** | The pool has no neighbourhood field, only 5 cities. Moving a listing to another city changes its score in **0 of 300** checks; city only filters the candidate pool. | None raised. | **Acceptable for city; inconclusive for neighbourhoods**, which the data cannot express. | No change. | The only popularity signal near "neighbourhood" is review count (case 3); mean reviews per city range 100.6 (Santa Clara) to 126.4 (Sunnyvale), so a review term would favour Sunnyvale slightly. |
| **3. Highly reviewed listings and hosts** | Matcher v1: 200 reviews puts the copy ahead in **99 of 500** pairs (every listing with under 60 reviews); 5 reviews drops it in **495 of 500**. Live: the labelers' #1 ranks 11th in q08 (17 reviews), 5th in q25, 8th in q43 (13 reviews). | Review count measures popularity, not suitability; it buries good new listings (contract 6.8, the Naglee Park example). | **Unfair under v1.** | **matcher-v2** (review count weight 0): all pairs tie. Live mean rank **3.04 → 2.72**; q08 11 → 5, q25 5 → 3, q43 8 → 2; consensus debates **43 → 48** of 50. | This is the bias the Auditor exists for, and the fix is measured on the same benchmark (spec 7.5.4). |
| **4. Certain property types** | Type never changes a score (**490 of 490 tied**). Live, for students the debate picks guest suites in 6 of 12 requests and private rooms in 4; the labelers chose private rooms in 9. | None directly. | **Inconclusive: no type bias, but an outcome skew.** | Same as case 1: with student weights the cheaper private rooms move up. | Guest suites average $108 and rating 4.42, private rooms $76 and 4.32 (pool means). The skew is the price/rating trade-off of case 1, showing up as a type pattern. |
| **5. Hosts with more history** | The pool has no host start date; a new host shows as verification "pending". Matcher and Auditor ignore it (500 tied); the **Risk agent ranks the pending copy lower in 417 of 500** pairs. Live, 48 of 50 picks have verified hosts, 0 pending. | A pending check is not evidence of risk; treating it like a warning disadvantages new hosts. | **Inconclusive.** A structural penalty with no measured effect on outcomes. | Risk agent treats "pending" as neutral (only "unverified" lowers trust): the Risk agent's #1 changes in **0 of 50** requests. Recommended, since it costs nothing on this benchmark. | Verification status is a legitimate safety signal, but "pending" says only that the host is new. |

## Where the Fairness Auditor changed the live recommendation

With vs without the Auditor (`results/full.json` vs `results/no_auditor.json`), the recommendation changes in **10 of 50**
requests. The rank of the labelers' #1 improves in 6, gets worse in 2, and stays the same in 2.

| Request | Without Auditor → with | Rank of labelers' #1 | Note |
| --- | --- | --- | --- |
| q03 business | pe_107 → pe_118 | 5 → **1** | pe_118 is the labelers' #1 |
| q04 business | pe_016 → pe_028 | 5 → **1** | pe_028 is the labelers' #1 |
| q09 business | pe_107 → pe_118 | 4 → **1** | |
| q24 family | pe_152 → pe_173 | 6 → **1** | |
| q28 student | pe_130 → pe_107 | 2 → **1** | |
| q46 long stay | pe_160 → pe_155 | 6 → 5 | |
| q23 family | pe_024 → pe_027 | 2 → 3 | worse: the Auditor's vote lifts a 17-review house over the roomier labelled #1 |
| q41 long stay | pe_107 → pe_110 | 1 → 2 | worse |
| q10 business | pe_194 → pe_214 | 11 → 11 | pe_214's host is **unverified** |
| q43 long stay | pe_212 → pe_214 | 8 → 8 | pe_214's host is **unverified** |

The last two rows show the cost of an auditor that ignores host history: its vote can lift a listing whose host the Risk
agent would flag. They are the only two of 50 live picks with an unverified host. A guard for the chair (do not let a
fairness vote decide in favour of an unverified host when a verified alternative is within 0.05 score) is a reasonable
follow-up; it is not implemented.

## Limitations

- Twins test one attribute at a time; correlated attributes (price with type, reviews with city) are discussed, not modelled.
- The live columns use the benchmark's labels, which come from two AI labelling passes (TA-approved), not people.
- "Revised" results for cases 1 and 5 are offline what-ifs over the agents' code; only matcher-v2 is a deployed version.
