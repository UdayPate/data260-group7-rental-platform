# Xenia API design document (Deliverable A)

DATA-260 Group 7. Seven FastAPI services, one shared Kafka event contract, three WebSockets. This document is the
reviewer-facing design; [data-contract.md](data-contract.md) is the source of truth for every field and rule, and nothing
here changes a shape from it. Every endpoint listed below exists in the code (`services/*/…/main.py`), and every Kafka topic,
producer and consumer group was read from the code, not from the plan.

## 1. Services

| Service | Port | Owner | Store | Publishes | Consumes (group) |
| --- | --- | --- | --- | --- | --- |
| User | 8001 | Tanya | MySQL `accounts`, `guests`, `hosts` | – | – |
| Property | 8002 | Tanya | MySQL `properties`, `saved_properties`, availability; Redis search cache | `availability.blocked/released` (host blocks), `property.saved` | `availability.*` (`property-ws-<host>`), `review.created` (`property-service-rating`) |
| Booking API | 8003 | Tanya | MySQL `reservations`, `reservation_status_history`, `idempotency_keys` | `booking.requested`, `booking.approved/declined/cancelled/completed`, `availability.released` | – |
| Booking worker | – | Tanya | MySQL `availability_nights`, `processed_events` | `availability.blocked` | `booking.requested` (`booking-workers`) |
| Messaging | 8004 | Himja | MongoDB `threads`, `messages` | `message.sent` | – |
| Review | 8005 | Himja | MongoDB `reviews` | `review.created` | – |
| Analytics | 8006 | Uday | MongoDB `events`, `trace_steps`, `dead_letters`, `consumer_lag`; SELECT-only MySQL | browser events from `/events/ingest` | every topic (`analytics-consumers`) |
| AI API + 6 agents | 8007 | Himja | MongoDB `ai_tasks`, `ai_events`, `ai_feedback`, `ai_versions`, `model_calls`; SELECT-only MySQL | `ai.requests`, `debate.round.*`, `ai.results` | see section 6 |

## 2. Conventions

| Rule | Value |
| --- | --- |
| Transport | HTTP + JSON (`Content-Type: application/json`); WebSockets for live availability and the live debate |
| Method | `POST` with a JSON body for every spec endpoint, reads included (spec 6). Analytics and AI read endpoints are `GET` |
| Names, ids | `snake_case`; string ids with a prefix: `g_` guest, `h_` host, `p_` property, `r_` reservation, `a_` availability block, `t_` thread, `m_` message, `v_` review |
| Dates / times | `YYYY-MM-DD`; datetimes ISO 8601 UTC with `Z`; calendar "today" in America/Los_Angeles; `check_out` / `end_date` exclusive |
| Money | US dollars as JSON numbers |
| Paging | request `page` (from 1), `page_size` (1–100); response `{ "items", "total", "page", "page_size" }` |
| Success | `201` create, `202` accepted for async work (`/bookings/request`, `/ai/requests`, `/events/ingest`), `200` otherwise |
| Idempotency | state-changing calls a user may retry carry `idempotency_key` (booking request, approve, decline, cancel; message send). A repeat returns the first result with `200` and changes nothing |

### Authentication and roles

`POST /auth/login` returns `{ "token", "user": { "id", "role", "name" } }`. The token is an HS256 JWT (`sub`, `role`,
`name`, `iat`, `exp` = 8 hours), passwords are bcrypt. Every other call sends `Authorization: Bearer <token>`; the acting
user's id stays in the body and must match the token's `sub`.

| Who | Endpoints |
| --- | --- |
| Public | `/auth/*`, `/properties/search`, `/properties/get`, availability `get`, availability WebSocket, `/hosts/get`, `/reviews/get`, `/reviews/byProperty` |
| Guest (own id) | `/guests/update`, `/guests/delete`, `/properties/save`, `/bookings/request`, `/bookings/byGuest`, `/bookings/cancel`, `/reviews/create`, `/reviews/byGuest`, all `/ai/requests` and `/ai/tasks/*`, guest dashboard |
| Host (own id) | `/hosts/update`, `/properties/create/update/delete`, availability `block` / `unblock`, `/bookings/byProperty`, `/bookings/approve`, `/bookings/decline`, `/bookings/cancel`, `/reviews/respond`, host dashboard, `/analytics/funnel` |
| Guest or host (own id) | `/threads/*`, `/messages/*`, `/bookings/get` (guest of the reservation or host of the listing) |
| Admin | `/guests/search`, `/ai/feedback`, `/ai/versions/*`, platform and AI dashboards, `/analytics/traces*`, `/analytics/properties/top`, `/analytics/geo` |

Missing, bad or expired token → `401 UNAUTHENTICATED` (WebSocket close `4401`); wrong role or someone else's id → `403
UNAUTHORIZED` (close `4403`).

## 3. Error format

Every non-2xx response: `{ "error": { "code", "message", "details"? } }`. `message` is a sentence written for the guest or
host; the UI shows it as sent.

| Code | HTTP | Example |
| --- | --- | --- |
| `VALIDATION_ERROR` | 400 | missing field (`details.missing_fields`), check-out not after check-in, over capacity, review under 20 characters |
| `UNAUTHENTICATED` | 401 | no token, expired token, wrong email or password |
| `UNAUTHORIZED` | 403 | wrong role, another user's id, a host approving another host's reservation |
| `NOT_FOUND` | 404 | unknown id |
| `DATE_CONFLICT` | 409 | requested or blocked nights overlap taken ones (`details.availability_id` / `reservation_id`) |
| `DUPLICATE_BOOKING` | 409 | same guest, same listing, overlapping active request with a new idempotency key |
| `INVALID_STATUS` | 409 | approving an approved reservation, deleting a listing with upcoming stays, AI result not ready |
| `DUPLICATE_REVIEW` | 409 | second review for a stay, second host reply |
| `EMAIL_TAKEN` | 409 | sign-up with an email in use |
| `SERVICE_UNAVAILABLE` | 503 | Kafka or a database is down; for `/bookings/request` the reservation row is removed again, so nothing is left half-done |

## 4. REST endpoints

Request and response examples use the demo seed (Alex Chen `g_001`, host Maya Ortiz `h_001`). `{…Property}` stands for a full
object with every field of that entity (contract section 3).

### 4.1 User Service (8001)

| Endpoint | Request example | Success | Failure behaviour |
| --- | --- | --- | --- |
| `POST /auth/signup` | `{"role":"guest","email":"new@example.com","password":"demo12345","first_name":"Ana","last_name":"Lee","phone":"(408) 555-0199","location":"San Jose, CA"}` | `201 {"token":"eyJ…","user":{"id":"g_013","role":"guest","name":"Ana Lee"}}` | 400 password under 8 / bad email / missing field; 409 `EMAIL_TAKEN` |
| `POST /auth/login` | `{"email":"alex.chen@example.com","password":"demo1234"}` | `200 {"token":"eyJ…","user":{"id":"g_001","role":"guest","name":"Alex Chen"}}` | 401 "Wrong email or password." (same for unknown email) |
| `POST /guests/create` | Guest without server fields | `201 {…Guest}` | not callable from outside (sign-up creates guests) |
| `POST /guests/get` | `{"guest_id":"g_001"}` | `200 {"guest_id":"g_001","first_name":"Alex",…,"saved_properties_count":3,"booking_count":5}` | 403 not yourself / not your guest; 404 |
| `POST /guests/update` | `{"guest_id":"g_001","phone":"(408) 555-0111"}` | `200 {…Guest}` | 400; 403; 409 `EMAIL_TAKEN` |
| `POST /guests/delete` | `{"guest_id":"g_001"}` | `200 {"guest_id":"g_001","deleted":true}` | 409 `INVALID_STATUS` with upcoming stays (`details.reservation_ids`) |
| `POST /guests/search` | `{"query":"chen","page":1,"page_size":12}` | `200 {"items":[{…Guest}],"total":1,"page":1,"page_size":12}` | 403 not admin |
| `POST /hosts/create` | `{"name":"…","email":"…"}` | `201 {…Host}` | not callable from outside |
| `POST /hosts/get` | `{"host_id":"h_001"}` | `200 {"host_id":"h_001","name":"Maya Ortiz","verification_status":"verified","response_rate":98,…}` | 404 |
| `POST /hosts/update` | `{"host_id":"h_001","phone":"(408) 555-0101"}` | `200 {…Host}` | 403 not yourself |

### 4.2 Property Service (8002)

| Endpoint | Request example | Success | Failure behaviour |
| --- | --- | --- | --- |
| `POST /properties/create` | `{"host_id":"h_001","title":"Garden Studio","property_type":"guest_suite","address":"12 Elm St","city":"San Jose","state":"CA","zip_code":"95125","capacity":2,"bedrooms":1,"bathrooms":1,"amenities":["wifi","kitchen"],"nightly_price":129,"cleaning_fee":40}` | `201 {"property_id":"p_031",…,"rating":0,"review_count":0}` | 400 (unknown amenity or type, capacity < 1, price ≤ 0); 403 |
| `POST /properties/get` | `{"property_id":"p_005","guest_id":"g_001"}` | `200 {…Property,"is_saved":true}` | 404 |
| `POST /properties/update` | `{"property_id":"p_005","host_id":"h_004","nightly_price":235}` | `200 {…Property}`; bumps the search cache version | 403 not the owner |
| `POST /properties/delete` | `{"property_id":"p_005","host_id":"h_004"}` | `200 {"property_id":"p_005","deleted":true}` | 409 upcoming stays |
| `POST /properties/search` | `{"location":"san jose","check_in":"2026-12-04","check_out":"2026-12-06","guest_count":2,"max_price":250,"amenities":["parking"],"available_only":true,"page":1,"page_size":12}` | `200 {"items":[{…Property,"is_saved":false}],"total":7,"page":1,"page_size":12}`, header `X-Cache: HIT/MISS` | 400 dates without both ends, min > max, `available_only` without dates |
| `POST /properties/save` | `{"guest_id":"g_001","property_id":"p_005","saved":true}` | `200 {"property_id":"p_005","saved":true,"saved_properties_count":4}` | 403; 404 |
| `POST /properties/availability` (get) | `{"property_id":"p_005","start_date":"2026-12-01","end_date":"2026-12-31"}` | `200 {"items":[{"availability_id":"a_007","start_date":"2026-12-10","end_date":"2026-12-12","status":"booked","source":"booking",…}]}` | 404 |
| `POST /properties/availability` (block) | `{"action":"block","property_id":"p_005","host_id":"h_004","start_date":"2026-12-20","end_date":"2026-12-23"}` | `201 {…AvailabilityBlock,"status":"blocked","source":"host"}` | 409 `DATE_CONFLICT` with the clashing `availability_id` (first write wins, no merging); 400 past dates |
| `POST /properties/availability` (unblock) | `{"action":"unblock","availability_id":"a_031","host_id":"h_004"}` | `200 {"availability_id":"a_031","unblocked":true}` | 409 a booking block (free it by declining or cancelling) |

### 4.3 Booking Service (8003)

| Endpoint | Request example | Success | Failure behaviour |
| --- | --- | --- | --- |
| `POST /bookings/request` | `{"property_id":"p_005","guest_id":"g_001","check_in":"2026-12-04","check_out":"2026-12-06","guest_count":2,"guest_message":"Arriving late","idempotency_key":"4fd6…"}` | **`202`** `{"reservation_id":"r_065","trace_id":"6f1c…","status":"processing","nights":2,"price_breakdown":{"nightly_price":240,"subtotal":480,"cleaning_fee":80,"total":560},…}`; same key again → `200` with the original | 400 validation (synchronous); 409 `DUPLICATE_BOOKING`; 503 Kafka down (row removed). A date clash is found by the worker: status becomes `failed`, `failure_code: "DATE_CONFLICT"` |
| `POST /bookings/get` | `{"reservation_id":"r_065"}` | `200 {…Reservation}` (the UI polls this every second while `processing`) | 403; 404 |
| `POST /bookings/byProperty` | `{"property_id":"p_005","status":"pending"}` | `200 {"items":[{…Reservation}]}`, never `processing` or `failed` | 403 not the listing's host |
| `POST /bookings/byGuest` | `{"guest_id":"g_001"}` | `200 {"items":[…]}`, every status | 403 |
| `POST /bookings/approve` | `{"reservation_id":"r_065","host_id":"h_004","idempotency_key":"…"}` | `200 {…Reservation,"status":"approved"}`; publishes `booking.approved` | 409 `INVALID_STATUS` (not `pending`); 403 |
| `POST /bookings/decline` | `{"reservation_id":"r_065","host_id":"h_004","reason":"Dates no longer work","idempotency_key":"…"}` | `200 {…,"status":"declined"}`; releases the nights | 409; 403 |
| `POST /bookings/cancel` | `{"reservation_id":"r_065","guest_id":"g_001","cancellation_reason":"Plans changed","idempotency_key":"…"}` | `200 {…,"status":"cancelled"}`; releases the nights | 409 (already finished); 400 both or neither of guest_id / host_id |

Status machine: `processing → pending | failed` (worker), `pending → approved | declined | cancelled`, `approved → cancelled
| completed` (daily job). Every transition writes `reservation_status_history` with actor and `trace_id`.

### 4.4 Messaging Service (8004)

| Endpoint | Request example | Success | Failure behaviour |
| --- | --- | --- | --- |
| `POST /threads/open` | `{"guest_id":"g_001","host_id":"h_004","property_id":"p_005","actor_id":"g_001"}` | `201` new or `200` existing ThreadSummary `{"thread_id":"t_009",…,"last_message":null,"unread_count":0}` | 403 a host opening a thread with a guest who never booked; 400 host does not host the listing |
| `POST /threads/get` | `{"thread_id":"t_009","user_id":"g_001"}` | `200 {…ThreadSummary}` | 403 not a participant |
| `POST /threads/byUser` | `{"user_id":"g_001"}` | `200 {"items":[…]}`, most recent first; marks incoming messages `delivered` | 403 |
| `POST /messages/list` | `{"thread_id":"t_009","user_id":"g_001"}` | `200 {"items":[{…Message}]}`, oldest first; marks them `read` | 403 |
| `POST /messages/send` | `{"thread_id":"t_009","sender_id":"g_001","message_text":"Is early check-in possible?","idempotency_key":"…"}` | `201 {"message_id":"m_041","receiver_id":"h_004","delivery_status":"sent",…}`; publishes `message.sent` | 400 empty or over 2000 characters; 403 |

### 4.5 Review Service (8005)

| Endpoint | Request example | Success | Failure behaviour |
| --- | --- | --- | --- |
| `POST /reviews/create` | `{"reservation_id":"r_012","guest_id":"g_001","rating":5,"review_text":"Spotless, quiet and close to Santana Row."}` | `201 {"review_id":"v_031","property_id":"p_005","host_id":"h_004","response_text":null,…}`; publishes `review.created` (listing rating updated by the Property Service) | 409 `INVALID_STATUS` stay not completed; 409 `DUPLICATE_REVIEW`; 403 not the stay's guest; 400 text under 20 |
| `POST /reviews/get` | `{"review_id":"v_031"}` | `200 {…Review}` | 404 |
| `POST /reviews/byProperty` | `{"property_id":"p_005","page":1,"page_size":10}` | `200` paged Review, newest first | 404 |
| `POST /reviews/byGuest` | `{"guest_id":"g_001"}` | `200 {"items":[…]}` | 403 |
| `POST /reviews/respond` | `{"review_id":"v_031","host_id":"h_004","response_text":"Thank you, come back soon!"}` | `200 {…Review,"response_text":"…"}` | 403 not the listing's host; 409 already answered |

### 4.6 Analytics Service (8006)

| Endpoint | Request example | Success | Failure behaviour |
| --- | --- | --- | --- |
| `POST /events/ingest` | one shared envelope (section 5), e.g. `property.viewed` from the browser | `202 {"accepted":true,"duplicate":false}`; same key → `200 {"duplicate":true}` | 400 invalid envelope, counted as a rejected envelope and written to the dead-letter list |
| `GET /analytics/guest/dashboard?guest_id=g_001&days=30` | – | `200 {"bookings_per_day":[…],"status_summary":[…],"saved_per_week":[…],"average_match_score":0.81,"recommendation_approvals":{…},"sources":{…}}` | 400 `days` not 7/30/90; 403 |
| `GET /analytics/host/dashboard?host_id=h_001&days=30` | – | `200 {"funnel":[…],"occupancy_rate":0.42,"revenue_by_month":[…],…}` | 403 |
| `GET /analytics/platform/dashboard?days=30` | – | `200 {"events_by_topic":[…],"consumer_lag":[…],"throughput":[…],"dead_letters":[…],"workflow_latency":[…]}` | 403 not admin |
| `GET /analytics/ai/dashboard?days=30` | – | `200 {"debates":…,"disagreement_histogram":[…],"votes":[…],"evaluation":[…5 rows],"approvals":{…}}` | 403 |
| `GET /analytics/traces?limit=20` | – | `200 {"items":[{"trace_id":"…","kind":"booking","total_ms":…,"has_problem":false}]}` | 403 |
| `GET /analytics/traces/{trace_id}` | – | `200 {…TraceSummary,"steps":[{"event_type","service","timestamp","latency_ms","status","error"}]}` | 404 unknown trace |
| `GET /analytics/properties/top?limit=5` | – | `200 {"items":[{"property_id","title","city","bookings","revenue"}]}` | 403 |
| `GET /analytics/funnel?days=30&host_id=h_001` | – | `200 {"host_id":"h_001","days":30,"funnel":[…]}` | 403 |
| `GET /analytics/geo` | – | `200 {"items":[{"city":"San Jose","listings":11,"bookings":…}]}` | 403 |

### 4.7 AI Agent Service (8007)

| Endpoint | Request example | Success | Failure behaviour |
| --- | --- | --- | --- |
| `POST /ai/requests` | `{"guest_id":"g_001","request_text":"2 nights in San Jose for 2, under $250, parking, kitchen, rating 4.5"}` (optional `weights`, `parent_task_id`, `demo` flags) | **`202`** `{"task_id":"task_012","trace_id":"…","status":"waiting"}` | 400 text under 10 or over 500 characters; 503 Kafka down (task marked failed) |
| `GET /ai/tasks/{task_id}` | – | `200 {"task":{…,"status":"in_debate","plan":{…}},"events":[…every StreamEvent so far]}` | 403 another guest's task; 404 |
| `GET /ai/results/{task_id}` | – | `200 {"recommended":{…},"ranked":[…5],"evidence":[…],"risks":[…],"consensus":true,"decision_rule":null,"dissent":[…],"missing_agents":[],"comparison":{…},"matcher_ranking":[…10]}` | 409 `INVALID_STATUS` while the debate runs |
| `POST /ai/tasks/{task_id}/approve` | `{"guest_id":"g_001","edits":{"property_id":"p_001"},"reason":"Cheaper for the same rating"}` | `200 {…AiResult,"human_decision":{"decision":"edited",…}}` (no edits → `"approved"`); books nothing | 400 edited pick not in `ranked`; 409 already decided |
| `POST /ai/tasks/{task_id}/reject` | `{"guest_id":"g_001","reason":"No kitchen although asked"}` | `200 {…,"human_decision":{"decision":"rejected",…}}` | 400 no reason; 409 already decided |
| `GET /ai/feedback` | – | `200 {"items":[{"feedback_id","trace_id","decision","reason","outcome",…}]}` | 403 not admin |
| `GET /ai/versions` | – | `200 {"active_version_id":"matcher-v1","versions":[{"version_id":"matcher-v2","weights":{…},"evaluation":{…}}]}` | 403 |
| `POST /ai/versions/{id}/promote` | `{}` | `200` VersionsResponse with the version active | 404; 409 already active or older |
| `POST /ai/versions/{id}/rollback` | `{}` | `200` VersionsResponse with the older version active | 409 already active or newer |

### 4.8 WebSockets

| Socket | Who | Messages | Close codes |
| --- | --- | --- | --- |
| `/properties/{property_id}/availability/stream` (8002) | anyone viewing the listing | the shared envelope for `availability.blocked` / `availability.released`; `timestamp` = when the block was written, for latency | 4404 unknown property, 4401 bad token |
| `/ai/tasks/{task_id}/stream?token=…&after_seq=N` (8007) | the guest who made the request | every stored debate event after `seq` N, then live; only events of this task's `trace_id` | 4401 no or bad token, 4403 another guest's task |

## 5. Shared event envelope (spec 6.2)

Every Kafka message on every topic, every WebSocket message and every `/events/ingest` body uses one envelope, defined
once in `shared/xenia_shared/envelope.py`. It is checked **before publishing** (an invalid message is never sent) and
**after consuming** (an invalid message never reaches a handler; it goes to `dead.letter`).

| Field | Rule |
| --- | --- |
| `event_type` | one of the known types (the topic names plus the debate event types); an unknown type is rejected, so a typo cannot travel silently |
| `trace_id` | not blank; the same for a whole booking journey or a whole debate |
| `timestamp` | ISO 8601 in UTC, ending in `Z` |
| `actor_id` | not blank: a user id, a service (`booking-worker`) or an agent (`fairness`) |
| `entity` | `{ "entity_type", "entity_id" }` |
| `payload` | a JSON object |
| `idempotency_key` | not blank; consumers skip a key they have already processed |

**Valid** (made by `make_envelope`, accepted by `validate`):

```json
{
  "event_type": "booking.requested",
  "trace_id": "6f1c2a9e-4b7d-4e0a-9c55-2d1f8e3a7b10",
  "timestamp": "2026-11-28T22:51:34.715Z",
  "actor_id": "g_001",
  "entity": { "entity_type": "reservation", "entity_id": "r_065" },
  "payload": { "property_id": "p_005", "check_in": "2026-12-04", "check_out": "2026-12-06", "guest_count": 2 },
  "idempotency_key": "4fd65ba4-1db8-4df1-9766-cfa4d38ab6ef"
}
```

**Invalid**: the same message with a misspelt type, a blank trace id, a local-time timestamp and no idempotency key:

```json
{ "event_type": "booking.requestd", "trace_id": "  ", "timestamp": "2026-12-01T10:00:00-08:00", "actor_id": "g_001",
  "entity": { "entity_type": "reservation", "entity_id": "r_065" }, "payload": { "property_id": "p_005" } }
```

`validate` rejects it with (actual output): `event_type: unknown event_type 'booking.requestd'; trace_id: must not be
empty; timestamp: must be in UTC (end with Z); idempotency_key is missing`.

## 6. Kafka topics

Apache Kafka 3.8 (KRaft), 20 topics created by `infra/kafka/create-topics.sh`, 3 partitions each. The message key is the
envelope's entity id unless stated, so one entity's events stay in order on one partition.

| Topic | Producer | Consumer group(s) | Key | Payload |
| --- | --- | --- | --- | --- |
| `booking.requested` | Booking API | `booking-workers`, `analytics-consumers` | `reservation_id` | property, dates, guest count |
| `booking.approved` / `declined` / `cancelled` / `completed` | Booking API, daily job | `analytics-consumers` | `reservation_id` | the reservation, reason |
| `availability.blocked` / `availability.released` | booking worker, Booking API, Property Service | `property-ws-<host>` (one group per instance: every instance pushes to its own sockets), `analytics-consumers` | `property_id` | `{ block, reason }` |
| `review.created` | Review Service | `property-service-rating` (updates the listing rating), `analytics-consumers` | `review_id` | the review |
| `message.sent` | Messaging Service | `analytics-consumers` | `message_id` | the message |
| `property.viewed`, `property.saved`, `search.performed`, `availability.notified` | browser via `/events/ingest`, Property Service | `analytics-consumers` | entity id | view, save, `{ results, latency_ms }`, `{ latency_ms, … }` |
| `ai.requests` | AI API, chair, parser | `ai-chair`, `agent-parser`, `agent-matcher`, `agent-risk`, `agent-fairness` | `trace_id` | request, plan steps, parsed requirements |
| `debate.round.0` | matcher, risk, fairness | `ai-chair` | `trace_id` | `opinion.published`: ranking, confidence, reasons, reflections |
| `debate.round.1` | chair | `agent-matcher`, `agent-risk`, `agent-fairness` | `trace_id` | `challenge.issued`: to whom, about which listing, question |
| `debate.round.2` | matcher, risk, fairness | `ai-chair` | `trace_id` | `challenge.answered`, `vote.cast` (keep / switch / abstain + reason) |
| `ai.results` | chair, explanation agent | `ai-chair`, `agent-explanation` | `trace_id` | draft result, rationale, `result.published`, `decision.recorded` |
| `trace.steps` | every service | `analytics-consumers` | `trace_id` | `{ event_type, service, latency_ms, status, error }` |
| `dead.letter` | every consumer | `analytics-consumers` | original `trace_id` | see section 7 |

The contract asks for `property_id` as the key of `booking.requested`; the code uses the entity id (`reservation_id`).
Double booking does not depend on it: the database's `(property_id, night_date)` primary key decides.

## 7. Delivery guarantees and the dead-letter policy

`run_consumer()` in `shared/xenia_shared/kafka.py` handles every message the same way:

1. **Validate** the envelope. Invalid → `dead.letter` at once.
2. **Skip duplicates:** `(consumer_group, idempotency_key)` already in `processed_events` → commit the offset, do nothing.
3. **Handle** the message and insert the `processed_events` row in **one MySQL transaction**.
   - Transient failure (deadlock, lost connection, database down): retry after **1 s, 2 s, 4 s**, then `dead.letter`.
   - Permanent failure (bad data, a bug): `dead.letter` at once.
4. **Commit the offset** manually (`enable.auto.commit = false`) only after the transaction committed, then publish any
   follow-up events. Producers use `enable.idempotence = true`.

Result: at-least-once delivery with effectively-once database effects. A crash before the commit is redelivered and
processed normally; a crash after the commit but before the offset commit is redelivered and skipped.

**A dead letter** keeps the original `trace_id`, so the failure shows in that journey on the admin dashboard:

```json
{ "event_type": "dead.letter", "actor_id": "booking-workers",
  "entity": { "entity_type": "message", "entity_id": "booking.requested:1:4087" },
  "payload": { "original_topic": "booking.requested", "partition": 1, "offset": 4087, "reason": "…",
               "invalid_fields": ["timestamp"], "consumer_group": "booking-workers", "original_message": "…first 2,000 characters…" },
  "idempotency_key": "dead:booking-workers:booking.requested:1:4087", "trace_id": "…original…", "timestamp": "…" }
```

The Analytics service stores every dead letter (`dead_letters` collection, unique per `dead_key`) and lists them on the
platform dashboard. Nothing re-sends them automatically: a dead letter means a person must look, and the original message
is kept for that.
