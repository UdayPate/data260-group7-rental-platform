# 50-request benchmark (spec 7.3.1, 7.5.3, 7.5.4–7.5.5)

Everything here is reproducible with the scripts in `tests/evaluation/` against the Docker stack
(`docker compose -f docker-compose.yml -f docker-compose.ports.yml up -d`). The results table is
[benchmark-results.md](benchmark-results.md); raw output per configuration is in `tests/evaluation/results/`.

## The benchmark set

| Step | Script / file |
|---|---|
| Pool: 240 available properties (48 in each of San Jose, Sunnyvale, Santa Clara, Mountain View, Campbell), 60 hosts, random seed 260, loaded into MySQL `xenia_eval` (the demo database `xenia` is untouched) | `make_pool.py` → `pool.json` |
| 50 requests: 13 business, 13 family, 12 budget student, 12 long stay, each checked against the real parser | `make_requests.py` → `requests.json` |
| Two independent labeling passes, top 10 suitable listings per request with reasons | [labeling-guide.md](labeling-guide.md) → `labels_a.json`, `labels_b.json` |
| Automatic adjudication, agreement ceiling, 10 most disputed requests | `adjudicate.py` → `labels_adjudicated.json`, `agreement.md` |

**Labeling was automated with the TA's approval** (two separate AI subagents; details in `tests/evaluation/agreement.md`).
**Top-1 agreement:** both labelers chose the same #1 in 43 of 50 requests. The precision/recall ceiling (0.979) is high
because relevance is defined by hard requirements, so both labelers start from the same suitable set and mainly differ on its order.

### What the rule-based parser understands (`ai_service/scoring.py`, `parse_request`)

The service runs without a model key, so requests use only these phrasings:

| Field | Phrasing it reads |
|---|---|
| City | the name of a city that has listings (any position in the text) |
| Nights | "3 nights", "two-night" (default 2) |
| Dates | two `YYYY-MM-DD` dates (otherwise a stay starting 14 days from today is assumed) |
| Guests | "for 4", "for 2 guests / people / adults" |
| Budget | "under / below / less than / max / up to / ≤ $250", or a bare "$250" |
| Minimum rating | "rating 4.5", "rating at least / above / over / ≥ 4.5" |
| Amenities | wifi / wi-fi, kitchen, parking, washer / laundry, dryer, air conditioning / a/c, heating, workspace / desk, pool, hot tub, EV / electric car |
| Property type | house, apartment / studio, condo, townhouse / townhome, private room, guest suite |

Not understood: accessibility needs, neighbourhoods, "near X", pets, quiet, price per stay. So the fourth
purpose is **long stay** (3–4 weeks with explicit dates), not accessibility.

## Configurations and metrics

`python tests/evaluation/run_benchmark.py --config <name>` (or `all`). Live configurations send each request to
the running AI service through the real Kafka debate, after switching the AI service and its six agents to the pool
with `docker-compose.eval.yml` (`MYSQL_DATABASE=xenia_eval`, `MONGO_DATABASE=xenia_eval`, `AI_MODE`). No service
code was changed, and the script switches back to the demo settings at the end.

| Config | Name | How |
|---|---|---|
| `baseline` | Filter-count baseline | rank the city's listings by how many stated requirements they meet, ties by lower price (no agents) |
| `matcher_only` | Single-agent matching only | live, `AI_MODE=matcher_only` |
| `no_auditor` | Full debate without Bias Auditor | live, `AI_MODE=no_auditor` |
| `full` | Full debate with Bias Auditor | live, `AI_MODE=full`, active version matcher-v1 |
| `human` | Human label agreement ceiling | each labeler against the adjudicated list, averaged |
| `matcher_v1`, `matcher_v2` | version evaluation (7.5.4) | live full debate with each version's weights sent in the request |
| `reflection_off`, `reflection_on` | reflection (7.5.3) | the Matcher's own code with and without its reflection cycle (the service has no switch for it) |

Per request, R = the adjudicated list (up to 10 suitable listings) and S = the system's top 10 (the recommended
listing, then the Matcher's ranking): **precision@10** = |S∩R| / |S|, **recall@10** = |S∩R| / |R|, **rank of the top
labeled choice** = the position of R's first listing in S, or 11 if it is missing. The five spec rows are written to
MongoDB `evaluation_results`, so the AI dashboard shows them instead of sample values.

## Results

| Configuration | precision@10 | recall@10 | mean rank of top labeled choice |
|---|---|---|---|
| Filter-count baseline | 0.720 | 0.824 | 4.20 |
| Single-agent matching only | 0.744 | 0.847 | 3.56 |
| Full debate without Bias Auditor | 0.742 | 0.845 | 3.36 |
| Full debate with Bias Auditor | 0.742 | 0.845 | 3.04 |
| Human label agreement ceiling | 0.979 | 0.979 | 1.07 |

- Precision and recall are almost the same for all three AI configurations, because their top 10 is mostly the
  Matcher's ranking. The debate mainly changes the **#1 pick**: it is the labelers' first choice in 20 of 50
  requests (baseline 14), and the mean rank improves from 3.56 (Matcher alone) to 3.36 (adding Risk) to 3.04 (adding the Auditor).
- A second run of `full` gave identical top-10 lists for all 50 requests (the scores are deterministic code).
- Average time from request to result: 0.5–0.6 s (rule-based parser and template explanations, no model calls).

### Matcher versions (7.5.4–7.5.5)

| Version | precision@10 | recall@10 | mean rank |
|---|---|---|---|
| matcher-v1 (review count weight 0.1) | 0.742 | 0.845 | 3.04 |
| matcher-v2 (review count weight 0) | 0.742 | 0.846 | 2.72 |

Removing review count (the Auditor's popularity objection) improves the mean rank by 0.32. The clearest cases are q08 and q43:
the labelers' first choice has 17 and 13 reviews. With v1 it ranks 11th (missing) and 8th; with v2 it ranks 5th and 2nd.
The agents reach consensus in 48 debates with v2, against 43 with v1.

### Reflection (7.5.3)

Reflection changed nothing: with and without it, the Matcher's top 10 is identical for all 50 requests (0.744 / 0.847 / 3.56).
Its constraint check revises the order only when the top pick misses a must-have while another listing meets them all.
The Matcher already sorts listings that meet every must-have first, so the check always passes. On this benchmark
reflection is a safety net with no measurable effect, either positive or negative.

## Where the full debate does not beat the baseline

"Beats" means a higher precision@10, or the same precision@10 with a better rank for the top labeled choice. The full
debate beats the baseline on 26 requests. It ties on 12 (same precision and same rank) and is worse on 12. The figures in
brackets are (relevant listings in the top 10, rank of the top labeled choice), first for the baseline and then for the debate.

| Request | Baseline → debate | Why |
|---|---|---|
| q01 business | (8, 3) → (8, 3) tie | Both rank the cheaper pe_058 first. The labelers preferred pe_083 ($25 more, rated 4.81, host replies 100%), and both systems weigh price above rating. |
| q06 business | (7, 1) → (7, 1) tie | Only 7 listings meet every requirement. Both systems find all of them with the right #1, so the debate cannot do better. |
| q08 business | (6, 10) → (6, 11) | The labelers' first choice, pe_160 (rated 4.92), has only 17 reviews, so matcher-v1's review-count term pushes it out of the top 10. With matcher-v2 it ranks 5th. |
| q12 business | (7, 5) → (7, 5) tie | Both put cheaper rooms ahead of the labelers' pe_028 ($80, rated 4.93). The labelers valued the rating more for a 5-night work stay. |
| q14 family | (9, 3) → (9, 3) tie | Both find all 9 suitable listings. The debate recommends pe_027, the labelers' 3rd choice (a house rated 4.96). Their roomier condo, pe_029, ranks 3rd in both systems. |
| q17 family | (1, 1) → (1, 1) tie | Only one listing has a pool, and both rank it first. The other nine places cannot be relevant. |
| q19 family | (4, 1) → (4, 1) tie | Only 4 listings are suitable. Both systems find all of them, with the right #1. |
| q20 family | (10, 5) → (10, 5) tie | Both have all 10 labeled listings. The labelers' #1 is the roomier townhouse pe_229 ($256, sleeps 6), which both systems rank 5th by price. |
| q23 family | (5, 2) → (5, 3) | The Auditor's vote makes pe_027 (rated 4.96, 17 reviews) the recommendation, which pushes the labelers' roomier house pe_044 from 2nd to 3rd. |
| q25 family | (7, 2) → (7, 5) | The debate recommends pe_230 ($290, rated 4.96). The labelers' #1 is pe_204 ($154, 13 reviews), which v1's review-count term holds back (3rd with v2). |
| q27 student | (9, 1) → (9, 2) | The labelers took the cheapest good room, pe_040 ($59). The debate recommends pe_016 ($62, rated 4.78), because a $3 difference matters less to the Matcher than the rating. |
| q28 student | (5, 1) → (5, 1) tie | Only 5 listings are suitable. Both systems find them all, with the right #1. |
| q30 student | (4, 1) → (4, 1) tie | Only 4 listings are suitable. Both systems find them all, with the right #1. |
| q31 student | (8, 2) → (8, 2) tie | The Matcher's #1 is the labelers' #1, pe_196. The Risk agent's objection (the host replies to only 62% of messages) moves the debate's pick to pe_215, so the rank stays 2nd. |
| q32 student | (9, 1) → (9, 2) | Same as q27: pe_016 is preferred to the $3 cheaper pe_040 on rating. |
| q33 student | (10, 1) → (8, 3) | For a student the labelers ranked by price. The debate recommends pe_160 ($146, rated 4.92), which the labelers left out, and the Matcher's rating weight adds another higher-priced listing. |
| q35 student | (9, 1) → (9, 1) tie | The same 9 relevant listings and the same #1. Both include one listing the labelers cut at 10. |
| q37 student | (10, 1) → (9, 3) | Same as q33: the debate recommends the higher-rated pe_160 over cheaper rooms. |
| q38 student | (9, 1) → (9, 2) | The debate recommends pe_193 ($108, rated 4.89) over the labelers' cheapest choice (pe_237, $50, rated 3.97), so the price-first #1 drops to 2nd. |
| q40 long stay | (8, 2) → (8, 2) tie | The Risk agent moves the pick away from pe_051 (the labelers' #1; its host replies to only 70% of messages) to the verified pe_091, at $113 more per night. For 27 nights the labelers chose the price. |
| q43 long stay | (8, 2) → (8, 8) | The labelers' #1, pe_204, has 13 reviews, and v1's review-count term pushes it to 8th. With matcher-v2 it ranks 2nd. |
| q44 long stay | (7, 4) → (7, 5) | The debate recommends pe_016 ahead of the labelers' #1, pe_028, which moves one place down (3rd with matcher-v2). |
| q45 long stay | (7, 2) → (6, 2) | Amenities are a weight in the Matcher, not a must-have. Listings missing the washer, kitchen or air conditioning stay in its top 10 and push out a suitable one. |
| q48 long stay | (10, 2) → (7, 1) | The debate finds the labelers' #1, but for the same reason as q45 the Matcher keeps three listings that miss the washer or kitchen ahead of suitable ones. |

## Limitations

- **The labels come from two AI passes of the same model, not people** (TA-approved). Their agreement, and so the
  ceiling, is probably higher than two humans would reach.
- **The requests stay within the rule-based parser's phrasing.** Parsing is therefore almost perfect, and the
  benchmark measures ranking, not language understanding. Accessibility could not be a purpose.
- **"Suitable" is the guide's definition: the stated requirements plus the purpose.** The baseline uses the same
  stated requirements, which helps it on requests with few suitable listings.
- **Every property is available on every date.** Availability conflicts and the re-check are tested separately by
  the evidence scripts, not here.
- **The three AI configurations share the Matcher's ranking for places 2–10.** Precision@10 therefore barely
  separates them, and the mean rank carries the difference.
- **For the labelers, precision@10 equals recall@10.** Each labeler lists every suitable listing up to 10, so their
  list is as long as the adjudicated one.
- **Running the benchmark sends about 300 debates through Kafka.** The Analytics "events by topic" chart counts
  them; the debates themselves stay in the `xenia_eval` MongoDB. `docker compose down -v` clears those counts, but it
  also deletes `xenia_eval` and `evaluation_results`. To put the dashboard rows back, run
  `docker compose run --rm benchmark-rows` (Docker only). To run the benchmark again, run `make_pool.py`, then `run_benchmark.py --config all`.
