# data260-group7-rental-platform

**Xenia**: Where every stay feels like belonging. A rental and booking platform with a multi-agent
AI concierge (SJSU DATA-260, Group 7). How to run the frontend: see [`frontend/README.md`](frontend/README.md).

## Run the whole app with Docker (the easy way)

The only thing you need is **Docker Desktop** (running). No Python, Node or WSL setup. From the repo root:

| What | Command |
|---|---|
| **Start** (first time builds the images, creates the tables, loads the seed data) | `docker compose up -d --build` |
| Open the app | <http://localhost> (or <http://localhost:5173>; log in with a demo account below). Port 80 taken on your machine? Start with `WEB_PORT=8080 docker compose up -d` and open <http://localhost:8080> |
| See what's running | `docker compose ps` (everything "healthy" or "running"; `jwt-secret` and `kafka-init` exit after their one job) |
| **Stop** (the data is kept) | `docker compose down` |
| **Reset the demo data** (back to the seed) | `docker compose down -v`, then `docker compose up -d` |
| **Spec 13.2 demo** (Kafka consumer stops and recovers) | `docker compose stop booking-worker`, make a booking (it stays "Processing…"), then `docker compose start booking-worker` (it becomes pending, once) |
| Logs of one service | `docker compose logs -f booking-worker` |

What runs: the frontend (80), User (8001), Property (8002), Booking (8003) + its Kafka worker, Messaging (8004),
Review (8005), Analytics (8006), the AI service (8007) + its six agents, and Kafka, MySQL, MongoDB and Redis. The
frontend's nginx is the single entry point: it also passes `/api/user/`, `/api/property/`, `/api/booking/`,
`/api/messaging/`, `/api/review/`, `/api/analytics/` and `/api/ai/` (WebSockets included) to the services, so the
browser only talks to port 80 and the same build works on any address. The service ports stay published for local
tools. MySQL, Kafka, MongoDB and Redis are not published, so nothing clashes with a MySQL or Redis already on your machine. There is
**no mock data** in this build: every page, dashboard and journey comes from the real services (the login page still lists
the demo accounts). The AI runs without a model key (rule-based parser and template explanations, no cost).

- **Before a demo:** after `docker compose down -v` and `docker compose up -d`, the activity charts (events by topic,
  views, searches, latencies, lag) start at zero, because the seed data never went through Kafka. Spend two minutes
  using the app first: do a few searches, open a few listings, make one booking, and run one debate in The Forum
  (then approve it). After that, every dashboard has data. `down -v` also deletes the 50-request benchmark rows
  on the AI dashboard; put them back with one command: `docker compose run --rm benchmark-rows` (loads the saved
  results from `tests/evaluation/results/`, no rerun).
- **Secret:** on the first start a random JWT secret is made in `.secrets/jwt_secret` (git-ignored) and reused after
  that. Nobody edits any file. Delete that file to make a new one (everyone has to log in again).
- **Evidence scripts and database clients** need the databases on your laptop too:
  `docker compose -f docker-compose.yml -f docker-compose.ports.yml up -d` (MySQL on 3307; see `tests/evidence/README.md`).
- **One stack at a time:** `infra/docker-compose.yml` (only the databases, for running the services in a virtualenv,
  see `services/README.md`) uses the same container names. `docker compose down` one before starting the other.
- The frontend on its own with mock data still works as before: `cd frontend && npm run dev` (see `frontend/README.md`).
- **On a server (AWS):** [docs/deploy-aws.md](docs/deploy-aws.md), step by step. Commands for the live demo
  (Kafka topics, consumer lag, logs, the 13.2 demo): [docs/demo-cheatsheet.md](docs/demo-cheatsheet.md). The
  presenter's script in demo order: [docs/demo-runbook.md](docs/demo-runbook.md).
- **Helpers** (need only Docker; work on the server, in WSL and in Windows Git Bash):
  - `bash scripts/check.sh [host]`: PASS / FAIL for every container, every `/api/<service>/health`, the Kafka topics and consumer lag.
  - `bash scripts/reset-demo.sh`: asks first, then `down -v`, `up -d`, restores the benchmark rows, and makes real
    warm-up activity (searches, views, a save, a booking watched live, two debates) so every dashboard has data.
  - `bash scripts/run-jmeter-aws.sh <host>`: the JMeter plan against `http://<host>/api/...`; summary and HTML report in
    `tests/performance/results-aws/<timestamp>/` (installing JMeter: `tests/performance/README.md`).

## Demo accounts

With the frontend's mock data (or a backend seeded with the same data), every account below
logs in with the password **`demo1234`**. The login page also lists them.
Each browser tab keeps its own login, so two tabs can be two different users.

| Role | Name | Email | id |
|---|---|---|---|
| admin | Platform Admin | `admin@example.com` | `adm_001` |
| guest | Alex Chen | `alex.chen@example.com` | `g_001` |
| guest | Sam Rivera | `sam.rivera@example.com` | `g_002` |
| guest | Emily Novak | `emily.novak@example.com` | `g_003` |
| guest | Marcus Johnson | `marcus.johnson@example.com` | `g_004` |
| guest | Hannah Schmidt | `hannah.schmidt@example.com` | `g_005` |
| guest | Kenji Watanabe | `kenji.watanabe@example.com` | `g_006` |
| guest | Olivia Brooks | `olivia.brooks@example.com` | `g_007` |
| guest | Diego Morales | `diego.morales@example.com` | `g_008` |
| guest | Fatima Yusuf | `fatima.yusuf@example.com` | `g_009` |
| guest | Liam O'Connor | `liam.oconnor@example.com` | `g_010` |
| guest | Zoe Martin | `zoe.martin@example.com` | `g_011` |
| guest | Ravi Iyer | `ravi.iyer@example.com` | `g_012` |
| host | Maya Ortiz | `maya.ortiz@example.com` | `h_001` |
| host | Daniel Kim | `daniel.kim@example.com` | `h_002` |
| host | Rob Feeney | `rob.feeney@example.com` | `h_003` |
| host | Priya Raman | `priya.raman@example.com` | `h_004` |
| host | Luis Herrera | `luis.herrera@example.com` | `h_005` |
| host | Grace Liu | `grace.liu@example.com` | `h_006` |
| host | Tom Becker | `tom.becker@example.com` | `h_007` |
| host | Aisha Bello | `aisha.bello@example.com` | `h_008` |

Guests see search, Trips, Messages, the AI Assistant, their Guest dashboard and Profile. Hosts see
their listings, reservations, messages, reviews and Host dashboard. The admin sees only the
Platform and AI dashboards. See "Authentication and roles" in `docs/api/data-contract.md`.

## Database schema (MySQL)

Solid lines are enforced foreign keys; dashed lines are references by id across service boundaries (no FK, so each
service stays independent). `availability_nights` has the primary key `(property_id, night_date)`, which is what makes
double booking impossible. Full definitions: `infra/mysql/01_schema.sql`.

```mermaid
erDiagram
  ACCOUNTS ||..o| GUESTS : "login for"
  ACCOUNTS ||..o| HOSTS : "login for"
  HOSTS ||--o{ PROPERTIES : owns
  GUESTS ||--o{ SAVED_PROPERTIES : saves
  PROPERTIES ||--o{ SAVED_PROPERTIES : "saved as"
  PROPERTIES ||--o{ AVAILABILITY_BLOCKS : "date ranges"
  PROPERTIES ||--o{ AVAILABILITY_NIGHTS : "one row per night"
  AVAILABILITY_BLOCKS ||..o{ AVAILABILITY_NIGHTS : "expands to"
  GUESTS ||..o{ RESERVATIONS : makes
  PROPERTIES ||..o{ RESERVATIONS : "booked as"
  RESERVATIONS |o..o{ AVAILABILITY_BLOCKS : "holds dates"
  RESERVATIONS ||..o{ RESERVATION_STATUS_HISTORY : "status changes"
  RESERVATIONS ||..o{ IDEMPOTENCY_KEYS : "dedupes calls"
  ACCOUNTS {
    varchar email PK "case-insensitive"
    varchar password_hash "bcrypt"
    enum role "guest, host, admin"
    varchar user_id UK
  }
  GUESTS {
    varchar guest_id PK
    varchar first_name
    varchar email
    json preferences
  }
  HOSTS {
    varchar host_id PK
    varchar name
    enum verification_status
    int response_rate
    date host_since
  }
  PROPERTIES {
    varchar property_id PK
    varchar host_id FK
    varchar title
    enum property_type
    varchar city "indexed"
    int capacity "check 1 or more"
    decimal nightly_price "check above 0"
    json amenities
    decimal rating
    int review_count
    enum status "indexed with price"
  }
  SAVED_PROPERTIES {
    varchar guest_id PK,FK
    varchar property_id PK,FK
    datetime saved_datetime
  }
  AVAILABILITY_BLOCKS {
    varchar availability_id PK
    varchar property_id FK
    date start_date
    date end_date "check after start"
    enum status "available, blocked, booked"
    enum source "host, booking, system"
    varchar reservation_id
  }
  AVAILABILITY_NIGHTS {
    varchar property_id PK,FK
    date night_date PK "stops double booking"
    varchar availability_id
  }
  RESERVATIONS {
    varchar reservation_id PK
    char trace_id "indexed"
    varchar property_id
    varchar guest_id
    date check_in
    date check_out "exclusive"
    int guest_count
    decimal total
    enum status "7 states"
    enum failure_code "DATE_CONFLICT etc"
  }
  RESERVATION_STATUS_HISTORY {
    bigint history_id PK
    varchar reservation_id
    varchar old_status
    varchar new_status
    varchar actor_id
    char trace_id
  }
  IDEMPOTENCY_KEYS {
    varchar idempotency_key PK
    varchar scope "request, approve, cancel"
    varchar reservation_id
  }
  PROCESSED_EVENTS {
    varchar consumer_group PK
    varchar idempotency_key PK
    varchar event_type
    char trace_id
  }
  ID_COUNTERS {
    varchar prefix PK "g, h, p, r"
    bigint next_value
  }
```

`processed_events` records which Kafka messages each consumer group has already handled (written in the same
transaction as the change, so a redelivered message is skipped). `id_counters` hands out readable ids such as `r_065`.
MongoDB collections (reviews, messages, AI debate events, analytics events and traces) are listed in `infra/mongo/init.js`.