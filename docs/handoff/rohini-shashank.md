# Rohini and Shashank: steps

Evaluation, performance, documents and slides. Numbered roughly in the order they can start. Each step
says what it needs from Tanya (T) or Himja (H) first; the step numbers refer to [tanya-steps.md](tanya-steps.md)
and [himja-steps.md](himja-steps.md).

**Uday builds the Analytics service and has done the 50-request benchmark (steps 1 and 2)**, so you two can focus on JMeter, the caching and routing numbers, the
fairness tests, the approval study, the API doc, the 3 extension proposals, the
contributions page and the slides.

**Rules that apply to any code you write** (see [README](README.md#rules-for-every-service-all-owners)):
- FastAPI with the shared `shared/` library: token check, error format, CORS for `http://localhost:5173`.
- `JWT_SECRET` only in `.env`.
- Every Kafka message is the shared envelope, with a `dead.letter` topic.

**Evidence rule (spec 13.13 and "Verification Rule"):** every number in the report and slides must
come from a script anyone can rerun, with raw output saved. Put scripts in `tests/evaluation/` and
`tests/performance/`, and results in `docs/reports/`.

---

## 1. Benchmark set: done by Uday

- [x] **Pool:** 240 available properties (48 in each of 5 cities) and 60 hosts, random seed 260, in MySQL `xenia_eval` (the demo database is untouched). `tests/evaluation/make_pool.py` → `pool.json`.
- [x] **50 requests:** 13 business, 13 family, 12 budget student and 12 long stay, each checked against the rule-based parser. `make_requests.py` → `requests.json`. What the parser understands is listed in [docs/reports/benchmark.md](../reports/benchmark.md).
- [x] **Two independent labeling passes** (automated with the TA's approval: two separate AI subagents following [docs/reports/labeling-guide.md](../reports/labeling-guide.md)) → `labels_a.json`, `labels_b.json`.
- [x] **Automatic adjudication, the agreement ceiling and the 10 most disputed requests:** `adjudicate.py` → `labels_adjudicated.json`, `tests/evaluation/agreement.md`.

## 2. Benchmark runs: done by Uday

- [x] **All configurations:** `python tests/evaluation/run_benchmark.py --config all`. It runs the baseline, matcher only, debate without the Auditor, the full debate, the human ceiling, matcher-v1 vs v2, and reflection on vs off. The live runs use the real AI service, switched to `xenia_eval` with `docker-compose.eval.yml` and switched back afterwards.
- [x] **Results:** the table is in [docs/reports/benchmark-results.md](../reports/benchmark-results.md); the method, the v1/v2 and reflection findings, an explanation for every request where the debate doesn't beat the baseline, and the limitations are in [docs/reports/benchmark.md](../reports/benchmark.md). Raw output is in `tests/evaluation/results/`.
- [x] **The five spec rows are in MongoDB `xenia.evaluation_results`**, so the AI dashboard shows them (no SAMPLE chip). `docker compose down -v` deletes them: `docker compose run --rm benchmark-rows` loads them back from `tests/evaluation/results/`.
- [x] **Version numbers:** `GET /ai/versions` (the AI dashboard's Versions panel) shows the benchmark's matcher-v1, matcher-v2 and baseline numbers, with `evaluation_sample: false` (in `services/ai-service/ai_service/versions.py`, with Himja's OK).

## 3. Fairness tests (spec 13.7)

- [ ] **Design adversarial cases** that could favour:
  - expensive properties
  - popular neighbourhoods
  - highly reviewed hosts
  - certain property types
  - hosts with more history.

  For each: the original result, the Auditor's objection, a verdict (acceptable, unfair or inconclusive), the revised result after a scoring or audit change, and the reasoning.
- The prepared example: review count pushes Naglee Park from #3 to #2, which leads to matcher-v2 with review count 0. It is already in the mock debate and in contract 6.8.
- **Build on the benchmark:** use the `xenia_eval` pool and the same live switch (`run_benchmark.py`'s `switch_to_eval` and `restore_demo`). The "highly reviewed hosts" case already has measured evidence: in q08 and q43 the labelers' first choice has few reviews, and matcher-v1 ranks it 11th and 8th against 5th and 2nd with v2 (`benchmark.md`, "Matcher versions"). Start the fairness cases from the 24 requests in `benchmark.md` where the debate doesn't beat the baseline.
- **Done when:** `tests/evaluation/fairness/` holds the cases and a script; the write-up is in `docs/reports/`.
- **Needs:** H4–H6, H10.
- Target: ____

## 4. Human-in-the-loop study (spec 7.3.2) and qualitative cases (7.3.3)

- [ ] **Run the approval study:** at least **30 generated recommendations** (the texts in `tests/evaluation/requests.json` are ready-made requests the parser reads correctly), each approved as-is, edited or rejected, with reasons, using The Forum's Approve, Edit and Reject. Report the approval rate per category. The AI dashboard's "approvals" and `GET /ai/feedback` give the raw data.
- [ ] **Pull the qualitative cases:**
  - **3 cases** where the system was wrong (trace the round messages): pick them from the "worse" rows in `docs/reports/benchmark.md` (e.g. q33, q43, q48); their `task_id` and `trace_id` are in `tests/evaluation/results/full.json`, and the debates are in the `xenia_eval` MongoDB
  - **3 cases** where the Fairness Auditor changed the outcome: the requests whose recommendation differs between `results/no_auditor.json` and `results/full.json` (10 requests: q03, q04, q09, q10, q23, q24, q28, q41, q43, q46)
  - **1 deadlock** with forced resolution, including the dissent note and an evaluation of the chair's rule.
- **Done when:** a table of 30 decisions with trace ids, and the seven cases, are in `docs/reports/`.
- **Needs:** H9 (real decisions), H14 (easy case extraction).
- Target: ____

## 5. Performance tests with JMeter (spec 9 and slide 5)

- [ ] **Log in first:** every JMeter script calls `POST /auth/login`, extracts `token`, and sends `Authorization: Bearer ${token}`. See the contract's "Performance tests" note in [Authentication and roles](../api/data-contract.md#authentication-and-roles-for-tanya-himja-rohini-and-shashank). Without it everything returns 401.
- [ ] **Dataset:** at least **10,000 records** (Tanya's generator, T14).
- [ ] **Spec 9 experiments:**

| Experiment | Measure |
|---|---|
| Property search | Throughput, average, p50, p95, p99, error rate, with rising concurrency |
| Booking request | End-to-end time from the API call (`202 processing`) through Kafka and the consumer to the database update (`pending` or `failed`): poll `/bookings/get`, or use the `processing → pending` status-history timestamps |
| AI debate | Time to first agent update, to challenge, to verdict, and WebSocket delivery latency |
| Kafka scaling | One consumer vs several consumers in a group |
| Indexing | Search with and without indexes (T14 scripts) |
| Failure recovery | Retry duration, duplicate prevention, dead-letter count, consistency after a consumer restart (T12) |
| Search strategies (13.8) | MySQL indexed vs Redis-cached search on the same workload: latency, throughput, memory, errors |

  The AI debate timings come from `ai_events` timestamps.
- [ ] **Slide 5 comparison: 100 simultaneous threads, four configurations, throughput bars with units:**
  - **B**: baseline (`USE_KAFKA=off`, `SEARCH_CACHE=off`, `SEMANTIC_CACHE=off`)
  - **B+S**: plus semantic caching (`SEMANTIC_CACHE=on`)
  - **B+S+K**: plus Kafka (`USE_KAFKA=on`)
  - **B+S+K+Other**: your own researched optimisation, e.g. Redis search cache (`SEARCH_CACHE=on`), database connection pooling, or more consumer instances.

  Use the same workload mix for all four (e.g. 70% search, 20% booking, 10% AI requests) and write down the machine, duration and dataset size.
- **Done when:** `.jmx` files are in `tests/performance/`, raw `.jtl` results and graphs in `docs/reports/`, and the report states which configuration the demo uses and why.
- **Needs:** T5–T12, T14 switches; H2–H8 and H11 for the AI parts.
- Target: ____

## 6. Semantic caching and model routing numbers (slide 6)

- [ ] **Report:**
  - cache-hit rate, latency improvement and reduction in model calls, with the semantic cache on vs off
  - the routing strategy (which requests go to the small vs the frontier model)
  - quality, latency, request distribution and **cost**, assuming the frontier model costs **10×** the small one
  - the estimated saving from routing simple requests to the small model.
- **Source:** Himja's `model_calls` and `semantic_cache_stats` logs (H11), on the 50-request benchmark (`tests/evaluation/requests.json`) plus repeats. Note: the Docker stack has no model key, so these logs only show "rules-only" calls until a key is set (ask Uday first: it costs money).
- **Done when:** a script computes every slide-6 number from those logs.
- **Needs:** H11.
- Target: ____

## 7. API document (Deliverable A)

- [ ] **Turn [`docs/api/data-contract.md`](../api/data-contract.md) into the API design document:**
  - every REST endpoint with request and response examples, status codes, validation rules and failure behaviour (spec 3.1, 12)
  - the **Kafka topic list** with producer, consumer group and payload per topic (from Tanya's guide step 1 and Himja's AI topics)
  - the **shared envelope** with a valid and an invalid example
  - the dead-letter policy.
- The contract is the source of truth: don't change shapes. Ask Uday if something looks wrong.
- **Done when:** `docs/api/api-design.md` (or a PDF) covers all seven services and the event contracts.
- **Needs:** topic and payload confirmation from Tanya and Himja.
- Target: ____

## 8. Three original extension proposals (spec 13.14)

- [ ] **Write three original features:** for each, its purpose, user benefit, required services and technologies, implementation challenges, and why it is feasible in the timeline. They must be the team's own ideas, not the spec's examples.
- **Suggested first one: the floating AI concierge.** It is already built in the frontend (`frontend/src/components/ai/AssistantLauncher.tsx`).
  - The round button opens on any guest page; on the search page it starts from the current filters.
  - It shows the debate live in a compact form and keeps running while the guest browses.
  - Write it up as a proposal, with what a full version would add.
- Brainstorm the other two as a team.
- **Done when:** a three-proposal section is in `docs/reports/`.
- Target: ____

## 9. Contributions page

- [ ] **Map every vertical slice to its owner and their commits** (spec 12): frontend (Uday), infra, `shared/`, User, Property, Booking (Tanya), AI, Messaging, Review (Himja), Analytics, evaluation, performance, documents (Rohini and Shashank). Use `git log --author` per person.
- **Also state** which mandatory features are complete (spec 13.13 "a statement identifying which features are mandatory and which are extensions").
- **Done when:** `docs/reports/contributions.md` exists.
- Target: ____

## 10. The 6-slide deck

- [ ] **Follow the spec's six slides:**
  1. Overview and team: title, objective, group 7, members.
  2. Database design and performance: MySQL and MongoDB schema, tables, relationships, keys, indexes (from Tanya's and Himja's scripts).
  3. Architecture: services, Kafka topics, producers and consumers, cache, databases, agents, data flow (start from the diagram in [README](README.md#how-the-services-connect)).
  4. Agent architecture and Kafka orchestration: input processing, caching, model routing, reasoning, tool use, recommendation, approval flow, agent topics.
  5. Scalability and performance: 10,000 records, 100 threads, B / B+S / B+S+K / B+S+K+Other throughput bars with units (step 5).
  6. Agent quality, semantic caching and model routing: the five-row table from [benchmark-results.md](../reports/benchmark-results.md) (also on the AI dashboard), matcher-v1 vs v2, reflection, plus step 6.
- **Done when:** the deck is in `docs/reports/`, every number traceable to a script.
- **Needs:** steps 2, 5 and 6.
- Target: ____
