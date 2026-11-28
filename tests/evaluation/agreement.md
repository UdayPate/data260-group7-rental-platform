# Labeler agreement (spec 7.3.1)

**Labeling was automated with the TA's approval.** Two independent labeling passes (labelers `a` and `b`) were made by
two separate AI subagents. Each saw only `pool.json`, `requests.json` and [the labeling guide](../../docs/reports/labeling-guide.md),
never the system's output, the Matcher's formula or the other pass, and picked up to 10 suitable listings per request,
best first, with a one-line reason each (`labels_a.json`, `labels_b.json`). The labels were made before any benchmark run.

## Adjudication

Automatic (`adjudicate.py`): listings both labelers picked come first, ordered by average rank; then listings only one
picked, by average rank (a missing pick counts as 11); the list keeps the longer labeler's length, at most 10.
Result: `labels_adjudicated.json` (each pick with both ranks and a reason).

## Human agreement ceiling

Each labeler's list scored against the adjudicated list with the benchmark's metrics (see `run_benchmark.py`).

| Labeler | precision@10 | recall@10 | mean rank of top labeled choice |
|---|---|---|---|
| a | 0.978 | 0.978 | 1.08 |
| b | 0.980 | 0.980 | 1.06 |
| **Ceiling (average)** | **0.979** | **0.979** | **1.07** |

**Top-1 agreement: both labelers chose the same #1 in 43 of 50 requests.** Average set overlap (Jaccard): 0.93.

The precision/recall ceiling is high because relevance is defined by hard requirements (city, guests, budget, rating,
type, amenities), so both labelers start from the same suitable set and mainly differ on its order and on the cut at 10.

## The 10 most disputed requests

| Request | Purpose | Text | Shared / A / B picks | Same #1 | Disagreement |
|---|---|---|---|---|---|
| q02 | business | 2 nights in Mountain View for 1, under $280, wifi, workspace | 8 / 10 / 10 | yes | 0.33 |
| q44 | long_stay | Long stay from 2027-06-07 to 2027-06-28 in San Jose for 1, under $220, kitchen, wifi, workspace | 8 / 10 / 10 | yes | 0.33 |
| q41 | long_stay | Long stay from 2027-03-01 to 2027-03-21 in Santa Clara for 1, under $230, kitchen, washer | 9 / 10 / 10 | no | 0.18 |
| q42 | long_stay | Long stay from 2027-04-05 to 2027-05-02 in Mountain View for 2, under $300, kitchen, washer | 9 / 10 / 10 | no | 0.18 |
| q10 | business | 3 nights in Campbell for 2, under $260, wifi, workspace | 9 / 10 / 10 | yes | 0.18 |
| q05 | business | 2 nights in Campbell for 1, under $220, wifi, parking | 9 / 10 / 10 | yes | 0.18 |
| q36 | student | 2 nights in San Jose for 2, under $140, wifi, parking | 9 / 10 / 10 | yes | 0.18 |
| q46 | long_stay | Long stay from 2027-09-06 to 2027-09-27 in Mountain View for 1, under $280, kitchen, washer, rating at least 4.2 | 9 / 10 / 10 | yes | 0.18 |
| q01 | business | 3 nights in Sunnyvale for 1, under $240, wifi, workspace | 9 / 10 / 10 | yes | 0.18 |
| q03 | business | Business trip: 2027-01-12 to 2027-01-15 in Santa Clara for 1, under $230, wifi, desk | 9 / 10 / 10 | yes | 0.18 |

## Limitations

- The two passes are AI subagents of the same model, not two people, so they share biases and agree more than two humans
  would; the ceiling is probably optimistic.
- The ceiling is measured against an adjudicated list built from the same two passes, which also raises it.
- Suitability is defined by the request's stated requirements (the guide); preferences a guest did not state are only
  reflected through the travel purpose.
- When more than 10 listings are suitable, the cut-off at 10 is where most disagreement comes from; when fewer are,
  both labelers list the same suitable set and only the order can differ.
