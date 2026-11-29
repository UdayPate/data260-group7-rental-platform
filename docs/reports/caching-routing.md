# Semantic caching and model routing (slide 6)

**Result:** routing sends 150 of 175 parse requests (86%) to the small model, which cuts the estimated model cost by
**77%** against sending everything to the frontier model. The semantic cache, at its shipped threshold of 0.95, avoids
**26 of 175 model calls (15%)**, almost all of them exact repeats, and never reuses a wrong answer. At 0.90 it would
avoid 32 (18%), still with no wrong reuse.

Rerun: `python tests/evaluation/caching_routing.py` (no Docker, no model key, under a second). Raw output:
`tests/evaluation/results/caching_routing.json`.

## What is measured, and how

The AI service has no model key in Docker (`ANTHROPIC_API_KEY=""`), so every call is logged as "rules-only" and the parser
never reaches the cache or the router (`parser_agent.parse`). Routing and caching themselves are plain code, though:
`llm.route` (the routing rule), `llm.embed` (a hashed bag-of-words embedding) and `llm.cache_lookup` / `cache_store`
(cosine similarity ≥ threshold **and** the same nights, guests, dates, budget and rating). The script runs those exact
functions over a fixed workload, with an in-memory store in place of MongoDB, in the same order as `parse`.

**Workload, 175 requests (seed 260):** the 50 benchmark requests first, then, mixed: 50 paraphrases of them (synonyms the
parser treats alike, amenity order, filler words, case), 25 exact repeats, 25 near-misses (one budget figure or the city
changed, which must **not** reuse a cached answer), and 25 vague free-form requests ("Something cozy in San Jose next
weekend for my parents").

**Wrong reuse** = a cache hit whose cached request parses to different requirements (city, guests, budget, rating, types
or amenities) than the new one.

**Cost** uses the service's own price table (`llm.COST_PER_1K`: frontier = 10 × small) with tokens estimated from the real
prompt (characters / 4, average 167 input tokens) plus 80 output tokens. Latency and answer quality need real model calls
(see "Live numbers").

## Routing (small vs frontier)

Rule (`llm.route`): **frontier** when the request is longer than 160 characters, the rules read fewer than 3 of the usual
fields, or it uses vague time words ("next weekend", "in March", "tomorrow"); otherwise **small**.

| Requests | To small | To frontier |
| --- | --- | --- |
| Benchmark, paraphrases, repeats, near-misses (150) | 150 | 0 |
| Vague free-form (25) | 0 | 25 |
| **All 175** | **150 (86%)** | **25 (14%)** |

The rule separates the two kinds perfectly on this workload: every request in parser-friendly phrasing goes to the small
model, and every vague one to the frontier model.

## Cost at frontier = 10 × small

| Setup | Model calls | Estimated cost (units) | Saving vs all-frontier |
| --- | --- | --- | --- |
| Everything to the frontier model, no cache | 175 | 0.432 | – |
| Routing, no cache | 175 | 0.098 | **77.2%** |
| Routing + semantic cache (0.95) | 149 | 0.092 | **78.7%** |

## Semantic cache on vs off

| Request kind | Requests | Hits at 0.95 | Wrong reuse |
| --- | --- | --- | --- |
| Original (first time seen) | 50 | 0 | 0 |
| Paraphrase | 50 | 1 | 0 |
| Exact repeat | 25 | 25 | 0 |
| Near-miss (one value or city changed) | 25 | 0 | 0 |
| Free-form | 25 | 0 | 0 |
| **All** | **175** | **26 (14.9%)** | **0** |

Model calls fall from 175 (cache off) to **149 (−14.9%)**.

### Threshold sweep

| Threshold | Hits | Paraphrase hits | Near-miss hits | Wrong reuse | Model calls |
| --- | --- | --- | --- | --- | --- |
| **0.95 (shipped)** | 26 | 1 | 0 | 0 | 149 |
| **0.90** | 32 | 7 | 0 | **0** | 143 |
| 0.85 | 43 | 14 | 4 | 4 | 132 |
| 0.80 | 62 | 26 | 11 | 11 | 113 |
| 0.75 | 77 | 38 | 14 | 14 | 98 |
| 0.70 | 86 | 46 | 14 | 15 | 89 |

**Recommendation.** Lower `SEMANTIC_CACHE_THRESHOLD` to **0.90**: more hits with no wrong reuse. Below that, the wrong hits
are near-misses that change only the **city**, because the guard checks the numbers but not the location. Adding the
rule-parsed city to `parser_agent._guard` would rule those out and make lower thresholds safe. The hashed bag-of-words
embedding is cheap but literal; a real sentence embedding would catch more paraphrases at the same threshold.

**Caveat on impact.** The model only fills fields the rules left empty, so a wrong reuse cannot change the city or a number
the rules read; it could only supply wrong model-only fields (for example types inferred from vague words).

## Live numbers (need a model key)

Latency saved per hit, small vs frontier latency, and answer quality need real calls. With a key in the stack:

1. `python tests/evaluation/caching_routing.py --send` (cache on), then `--live` → calls by tier, cache hits, mean and p95
   latency of model calls vs cache hits, cost from `model_calls`.
2. Restart the AI services with `tests/performance/configs/semantic-cache-off.yml`, run `--send` and `--live` again.

The workload is about **43,000 tokens** in total (175 parse calls, 150 of them on the small model). If no key is approved,
slide 6 reports the offline numbers above and states that latency and quality were not measured.
