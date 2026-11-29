# Contributions (spec 12)

Every vertical slice has one owner. Commit counts and line totals are from `git log origin/main --author=<name> --no-merges
--shortstat` on 2026-11-28; the evaluation, performance and documents work of Rohini and Shashank is the commit that adds
this file and the files listed in their row.

| Vertical slice | Owner | Main paths | Commits | Lines added |
| --- | --- | --- | --- | --- |
| React client: guest and host journeys, The Forum (live debate), floating AI concierge, four dashboards, JWT roles, live availability, mock backend, data contract | **Uday Patel** | `frontend/`, `docs/api/data-contract.md`, `docs/handoff/` | 29 commits, Nov 23–28 (shared with the rows below) | 54,102 across all his commits |
| Analytics & Logging service, Docker Compose for the whole app, 50-request benchmark (pool, requests, labels, five configurations, v1 vs v2, reflection) | **Uday Patel** | `services/analytics-service/`, `docker-compose*.yml`, `tests/evaluation/` (benchmark), `docs/reports/benchmark*.md` | (included above) | (included above) |
| Infrastructure, `xenia_shared` (envelope, Kafka loop with retries and dead letters, JWT, errors, Redis cache), User, Property and Booking services and the booking worker, evidence for double booking, availability conflict, consumer recovery, Redis | **Tanya** | `infra/`, `shared/`, `services/user-service/`, `services/property-service/`, `services/booking-service/`, `tests/evidence/{double-booking,availability-conflict,consumer-recovery,redis}` | 1 commit, Nov 26 | 7,210 (73 files) |
| AI Agent service (chair, parser, matcher, risk, fairness, explanation, harness, routing and semantic cache, versions), Messaging and Review services, evidence for agent timeout, invalid output, three concurrent debates | **Himja** | `services/ai-service/`, `services/messaging-service/`, `services/review-service/`, `tests/evidence/{agent-timeout,invalid-agent-output,three-debates}` | 2 commits, Nov 26 | 5,716 (58 files) |
| Fairness tests, qualitative cases, approval-study kit, semantic caching and routing numbers, JMeter plan and all spec-9 experiments, API design document, extension proposals, report, slides, Q&A preparation | **Rohini and Shashank Ranjan** | `tests/evaluation/{offline.py,fairness/,cases/,approval/,caching_routing.py}`, `tests/performance/`, `docs/api/api-design.md`, `docs/reports/{fairness,qualitative-cases,caching-routing,performance,approval-study,extensions,contributions}.md` | this commit | – |

Automated tests in the repository: 180 test functions (`shared` 45, User 27, Property 40, Booking 28, AI 22, Analytics 10,
Messaging 4, Review 4), plus seven rerunnable evidence scripts in `tests/evidence/`.

## Mandatory features and extensions (spec 13.13)

| Spec | Feature | Kind | Status | Evidence |
| --- | --- | --- | --- | --- |
| 13.1 | Concurrent double-booking prevention | **Mandatory** | Complete | `tests/evidence/double-booking`, booking tests |
| 13.2 | Kafka consumer failure and recovery | **Mandatory** | Complete | `tests/evidence/consumer-recovery`, `run_perf.py recovery` |
| 13.9 | Redis cache invalidation | **Mandatory** | Complete | `tests/evidence/redis` |
| 13.10 | Agent timeout and partial results | **Mandatory** | Complete | `tests/evidence/agent-timeout` |
| 13.11 | Three concurrent debates, trace isolation | **Mandatory** | Complete | `tests/evidence/three-debates` |
| 13.3 | Dynamic availability conflict | Extension | Complete | `tests/evidence/availability-conflict` |
| 13.4 | Real-time booking state (WebSocket) | Extension | Complete | live availability stream, `availability.notified` latency |
| 13.5 | Disagreement score and forced resolution | Extension | Complete | `docs/reports/qualitative-cases.md` (q46) |
| 13.6 | Explainable comparison, weight reruns | Extension | Complete | `parent_task_id` reruns, comparison block |
| 13.7 | Fairness and bias tests | Extension | Complete | `docs/reports/fairness.md` |
| 13.8 | Search strategy comparison (MySQL vs Redis) | Extension | Scripted; run with the performance suite | `run_perf.py search-strategy` |
| 7.5.3 | Reflection | Required by spec 7.5 | Complete (no measured effect on this benchmark) | `docs/reports/benchmark.md` |
| 7.5.4 | Self-improvement: feedback → matcher-v2 | Required by spec 7.5 | Complete | `docs/reports/benchmark.md`, `/ai/versions` |
| 13.14 | Three original extension proposals | Required | Complete | `docs/reports/extensions.md` |
