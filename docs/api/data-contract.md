# Xenia: Data Contract (User, Property, Booking, AI services)

This is the JSON contract between the React frontend and the backend services. The
frontend types in `frontend/src/types/` and the mock server in `frontend/src/mocks/`
follow it exactly, so a service that follows it can replace the mocks with no
frontend changes.

The frontend lead (Uday) owns the data shapes in this document, so treat them as final.
To change something, ask him first so the types and mocks change at the same time.

Covered so far: **User**, **Property**, **Booking**, **Messaging**, **Review**, **Analytics** and
**AI Agent** services (all endpoints).

---

## 1. General rules

| Rule | Value |
|---|---|
| Transport | HTTP, JSON body, `Content-Type: application/json` |
| Method | `POST` for every endpoint in this document, including reads (spec §6) |
| Field names | `snake_case`, exactly as written here |
| IDs | **Strings**, never numbers. Format: prefix + `_` + number, e.g. `"g_001"`, `"h_004"`, `"p_014"`, `"r_025"`, `"a_007"`. Prefixes: `g` guest, `h` host, `p` property, `r` reservation, `a` availability block, `t` thread, `m` message, `v` review. The frontend only compares IDs as opaque strings, so UUID strings would also work. |
| Dates | `"YYYY-MM-DD"` string, e.g. `"2026-12-04"` |
| Datetimes | ISO 8601 in UTC with `Z`, e.g. `"2026-11-23T18:05:09Z"` |
| Calendar "today" | Calendar dates ("today", the check-in and check-out rules, the cancel cutoff, the daily job) are judged in **America/Los_Angeles**, the same day the guest's browser shows. Timestamps stay UTC. |
| Money | JSON number of **US dollars** (not cents), e.g. `212.5` |
| Stay dates | `check_out` / `end_date` are **exclusive**: the guest leaves that day. Check-in 12-04 to check-out 12-06 = 2 nights (the 4th and 5th). Two stays overlap only if `a_start < b_end && b_start < a_end`, so back-to-back stays (one checks out the day the next checks in) are allowed. |
| Nullable fields | Sent as `null`, never left out |
| Who is acting | Every call sends `Authorization: Bearer <JWT>` (see **Authentication and roles** below). The acting user's ID is **also** still sent in the body (`guest_id` / `host_id`, unchanged), and the service checks that it matches the token. |
| Success status | `201` for create, `202` for `bookings/request` (async), `200` for everything else |

---

## 2. Error format

Every non-2xx response has this body:

```json
{
  "error": {
    "code": "DATE_CONFLICT",
    "message": "Some of these dates are no longer available. Please pick other dates.",
    "details": { "reservation_id": "r_012" }
  }
}
```

- `message` is a complete, readable sentence. **The UI shows it to the user exactly as sent**, so write it for a guest or host, not a developer.
- `details` is optional and holds extra machine-readable info.

| `code` | HTTP | When |
|---|---|---|
| `VALIDATION_ERROR` | 400 | Missing or invalid field, bad JSON, bad date, check-out not after check-in, over capacity, etc. For missing fields, `details.missing_fields` is the list of names. |
| `UNAUTHENTICATED` | 401 | No token, or the token is invalid or expired. The UI sends the user to the login page. Also: wrong email or password on `/auth/login`. |
| `UNAUTHORIZED` | 403 | Logged in, but not allowed: wrong role for the endpoint, or the token's user isn't the `guest_id` / `host_id` in the request, or (as before) e.g. a host approving another host's reservation |
| `NOT_FOUND` | 404 | The ID in the request doesn't exist |
| `DATE_CONFLICT` | 409 | The requested dates overlap blocked or booked dates |
| `DUPLICATE_BOOKING` | 409 | The same guest already has an active request for overlapping dates at this property (sent with a different idempotency key). `details.reservation_id` = the existing one. |
| `INVALID_STATUS` | 409 | The action isn't allowed in the reservation's (or listing's) current status, e.g. approving an already-approved reservation |
| `DUPLICATE_REVIEW` | 409 | The stay already has a review, or the review already has a host reply |
| `EMAIL_TAKEN` | 409 | Sign-up (or a profile email change) with an email another account already uses |
| `SERVICE_UNAVAILABLE` | 503 | The service or a dependency it needs is down |

If a response is not in this shape, the frontend shows a generic "request failed (HTTP 500)" message.

---

## Authentication and roles (for Tanya, Himja, Rohini and Shashank)

Simple email + password login with a JWT. Out of scope: refresh tokens, password reset,
email verification, OAuth, remember-me, 2FA.

**Accounts.** The User Service keeps a login table: `email` (unique across all accounts,
case-insensitive), `password_hash`, `role` (`"guest"`, `"host"` or `"admin"`) and `user_id`
(the `guest_id`, `host_id` or admin id such as `"adm_001"`). One account is one role: a person
who is both a guest and a host has two accounts. Accounts are created only by `/auth/signup`
(guest or host); the admin account is seeded. `/guests/create` and `/hosts/create` stay for the
User Service's own use during sign-up; outside callers get `403`.

**Passwords** are hashed with **bcrypt** (cost 10) and never stored, logged or returned as plain
text. Deleting a guest profile also deletes its login. Changing a profile email changes the login
email (`409 EMAIL_TAKEN` if another account has it).

**The token** is a JWT signed with **HS256** (HMAC-SHA-256) using one shared secret, `JWT_SECRET`
(team decision A3a). Claims (A4a):

| Claim | Value |
|---|---|
| `sub` | the user's id: `"g_001"`, `"h_001"` or `"adm_001"` |
| `role` | `"guest"`, `"host"` or `"admin"` |
| `name` | display name: guest first + last name, host name, `"Platform Admin"` |
| `iat` | issued at (seconds since 1970) |
| `exp` | `iat + 8 hours`, one fixed expiry. No refresh: after 8 hours, log in again. |

**The secret.** The real `JWT_SECRET` goes **only** in each service's `.env` file, which is never
committed (`.env` is in `.gitignore`). Every service has a committed `.env.example` with a
placeholder, e.g. `JWT_SECRET=change-me-to-a-long-random-string`; all services share the same
value. **Never use the frontend mock's development secret** (`DEV_ONLY_JWT_SECRET` in
`frontend/src/mocks/auth/jwt.ts`) in a real service: it is in frontend code, so anyone can read it
and forge tokens with it.

**Sending it.** The frontend keeps the token per browser tab (sessionStorage), so two tabs can be
two different users. It sends it on every HTTP call as `Authorization: Bearer <token>`, and on
WebSockets (where browsers can't set headers) as `?token=<token>` in the URL. Services must not
log full URLs with the token in them.

**One shared check in `shared/`** (team decision A5a: the backend team writes it once the backend
language is settled; the frontend mock's version is `frontend/src/mocks/auth/gate.ts`). Every
service runs it before the endpoint:

1. Read the token from `Authorization: Bearer` (or `?token=` for a WebSocket). Missing, bad
   signature, malformed or `exp` passed → **`401 UNAUTHENTICATED`** (WebSocket: close with **`4401`**).
   Messages: "Please log in to continue." / "Your session has expired. Please log in again."
2. The token's `role` is not allowed for the endpoint (table below) → **`403 UNAUTHORIZED`**,
   e.g. "This is only for host accounts. You're logged in as a guest."
3. Any id field the table marks as "own" (`guest_id`, `host_id`, `actor_id`, `user_id`, `sender_id`,
   in the body or the query string) is not the token's `sub` → **`403 UNAUTHORIZED`**
   "You can only do this for your own account."
4. Then the endpoint's existing checks (e.g. only the listing's host approves) run as before.

**All existing request bodies are unchanged.** The ids stay in the body; the service now also
checks them against the token.

**Who may call what** (own = that field must be the caller's own id when present):

| Endpoint | Who |
|---|---|
| `/auth/signup`, `/auth/login` | public |
| `/properties/search`, `/properties/get` | public; a `guest_id` or `host_id` sent must be your own |
| `/properties/availability` `get` | public |
| WebSocket `/properties/{id}/availability/stream` | public; a `?token=` that is sent must be valid (else close `4401`) |
| `/hosts/get`, `/reviews/get`, `/reviews/byProperty` | public |
| `/guests/get` | a guest for themself; a host for a guest who has a reservation at one of their listings |
| `/guests/update`, `/guests/delete` | guest, own `guest_id` |
| `/guests/search` | admin |
| `/guests/create`, `/hosts/create` | nobody from outside (sign-up creates them) |
| `/hosts/update` | host, own `host_id` |
| `/properties/create`, `/update`, `/delete`, availability `block` / `unblock` | host, own `host_id` |
| `/properties/save` | guest, own `guest_id` |
| `/bookings/request`, `/bookings/byGuest` | guest, own `guest_id` |
| `/bookings/get` | the reservation's guest, or the host of its listing |
| `/bookings/byProperty` | host of that listing |
| `/bookings/approve`, `/bookings/decline` | host, own `host_id` |
| `/bookings/cancel` | guest (own `guest_id`) or host (own `host_id`) |
| `/threads/open` | guest or host, own `actor_id` |
| `/threads/get`, `/threads/byUser`, `/messages/list` | guest or host, own `user_id` |
| `/messages/send` | guest or host, own `sender_id` |
| `/reviews/create`, `/reviews/byGuest` | guest, own `guest_id` |
| `/reviews/respond` | host, own `host_id` |
| `POST /ai/requests`, `/ai/tasks/{id}/approve`, `/reject` | guest, own `guest_id` (a rerun's `parent_task_id` must also be their own task) |
| `GET /ai/tasks/{id}`, `GET /ai/results/{id}` | the guest who made the request |
| WebSocket `/ai/tasks/{id}/stream` | `?token=` required (else close `4401`); only the guest who made the request (else close `4403`) |
| `GET /ai/feedback`, `GET /ai/versions`, `POST /ai/versions/{id}/promote`, `/rollback` | **admin only** |
| `POST /events/ingest` | any logged-in user |
| `GET /analytics/guest/dashboard` | guest, own `guest_id` |
| `GET /analytics/host/dashboard` | host, own `host_id` |
| `GET /analytics/funnel` | host (own `host_id`) or admin |
| `GET /analytics/platform/dashboard`, `/analytics/ai/dashboard`, `/analytics/traces`, `/analytics/traces/{trace_id}`, `/analytics/properties/top`, `/analytics/geo` | **admin only** (`403` otherwise) |

**What each role sees in the UI.** Guest: search, property pages, Trips, Messages, AI Assistant,
Guest dashboard, Profile. Host: listings, listing form, availability, reservations, messages,
reviews, Host dashboard. Admin: only the Platform and AI dashboards, with the `trace_id` filter,
recent traces and journeys. Search and property pages also work logged out.

**Performance tests (JMeter):** every script must first call `POST /auth/login` with a demo account,
extract `token` from the response (JSON Extractor), and send `Authorization: Bearer ${token}` on
every request (HTTP Header Manager). Without it, every protected call returns 401 and the numbers
are meaningless. The token lasts 8 hours, so one login per thread is enough.

**Demo accounts** (seed data; password **`demo1234`** for all of them):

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

The bcrypt hash of `demo1234` used by the mock seed (it works in any bcrypt library, so the
real User Service can seed the same value):
`$2b$10$94kmkeOHle3c5ei7/9TY9elQtClBvjpgO7QGQdvBBAhl9sRjzeava`

---

## 3. Entities

`|null` means the value may be `null`.

### Guest (User Service)
| Field | Type | Notes |
|---|---|---|
| guest_id | string | |
| first_name | string | required on create |
| last_name | string | required on create |
| email | string | required on create; must look like an email; unique |
| phone | string | |
| location | string | home city, e.g. `"Seattle, WA"` |
| profile_photo_url | string | empty string = no photo |
| preferences | object | see below |
| saved_properties_count | number | maintained by the server |
| booking_count | number | all reservations this guest ever made (any status), maintained by the server |
| profile_created_datetime | datetime | set by the server |

`preferences`:
| Field | Type |
|---|---|
| preferred_locations | string[] |
| max_nightly_price | number\|null |
| property_types | PropertyType[] |
| amenities | Amenity[] |

### Host (User Service)
| Field | Type | Notes |
|---|---|---|
| host_id | string | |
| name | string | required on create |
| email | string | required on create; unique |
| phone | string | |
| profile_photo_url | string | empty string = no photo |
| verification_status | `"verified"` \| `"pending"` \| `"unverified"` | new hosts start `"unverified"` |
| response_rate | number | percent, 0–100 |
| response_time | number | average minutes to reply |
| host_since | date | |
| access_level | `"standard"` \| `"superhost"` | new hosts start `"standard"` |

### Property (Property Service)
| Field | Type | Notes |
|---|---|---|
| property_id | string | |
| host_id | string | must be an existing host |
| title | string | |
| description | string | |
| property_type | PropertyType | see list below |
| address | string | street address |
| city | string | |
| state | string | e.g. `"CA"` |
| zip_code | string | string, not number |
| latitude | number | defaults to 0 if not sent on create |
| longitude | number | defaults to 0 if not sent on create |
| capacity | number | max guests, whole number ≥ 1 |
| bedrooms | number | whole number ≥ 0 |
| bathrooms | number | ≥ 0, halves allowed (`1.5`) |
| amenities | Amenity[] | see list below |
| nightly_price | number | dollars, > 0 |
| cleaning_fee | number | dollars, ≥ 0, charged once per stay |
| status | `"active"` \| `"inactive"` | guests only see `active` listings in search |
| rating | number | average review rating 0–5 (0 = no reviews yet), maintained by the server |
| review_count | number | maintained by the server |
| created_datetime | datetime | |
| photo_url | string | **extension** (not in spec §4); empty string = no photo |

Availability is **not** embedded in the property; get it from `/properties/availability`.

**PropertyType** = `"house"`, `"apartment"`, `"condo"`, `"townhouse"`, `"private_room"`, `"guest_suite"`

**Amenity** = `"wifi"`, `"kitchen"`, `"parking"`, `"washer"`, `"dryer"`, `"air_conditioning"`, `"heating"`, `"workspace"`, `"pool"`, `"hot_tub"`, `"ev_charger"`

### AvailabilityBlock (Property Service)
| Field | Type | Notes |
|---|---|---|
| availability_id | string | |
| property_id | string | |
| start_date | date | first night |
| end_date | date | exclusive (like check-out) |
| status | `"available"` \| `"blocked"` \| `"booked"` | `blocked` = host closed the dates; `booked` = held by a reservation |
| source | `"host"` \| `"booking"` \| `"system"` | who created the block |
| updated_datetime | datetime | |

Any block whose status is not `"available"` makes those nights unavailable.

### Reservation (Booking Service)
| Field | Type | Notes |
|---|---|---|
| reservation_id | string | |
| trace_id | string | UUID created when the booking request arrives; carried by every Kafka event, consumer log and later action for this reservation (approve, cancel, completion, review), so its whole journey can be shown (spec §8) |
| property_id | string | |
| guest_id | string | |
| check_in | date | |
| check_out | date | exclusive |
| guest_count | number | 1 to the property's capacity |
| price_breakdown | object | see below; calculated by the server at request time |
| booking_datetime | datetime | when the request was made |
| status | ReservationStatus | see rules in section 5 |
| cancellation_reason | string\|null | also holds the host's decline reason, and the readable reason when `status` is `"failed"` |
| failure_code | `"DATE_CONFLICT"` \| `"DUPLICATE_BOOKING"` \| null | **new (async booking):** why the booking worker couldn't hold the dates; set only when `status` is `"failed"` |
| guest_message | string\|null | optional note from the guest |

`price_breakdown`:
| Field | Type | Rule |
|---|---|---|
| nights | number | days between check_in and check_out |
| nightly_price | number | the property's price when the request was made |
| subtotal | number | nights × nightly_price |
| cleaning_fee | number | the property's cleaning fee |
| total | number | subtotal + cleaning_fee (no taxes or service fee) |

**ReservationStatus** = `"processing"`, `"pending"`, `"approved"`, `"declined"`, `"cancelled"`, `"completed"`, `"failed"`

- `processing` (**new**): the API accepted the request and published `booking.requested`; the booking worker hasn't decided yet. No dates are held.
- `failed` (**new**): the worker couldn't hold the dates (`failure_code` says why, `cancellation_reason` says it in words). No dates held, nothing sent to the host. The UI shows it as "Not booked".

### Thread (Messaging Service), "conversation" in spec §4
| Field | Type |
|---|---|
| thread_id | string |
| guest_id | string |
| host_id | string |
| property_id | string |
| reservation_id | string\|null (the latest reservation the thread was opened from) |
| created_datetime | datetime |
| guest_name | string (copied from the guest when the thread opens) |
| host_name | string (copied from the host) |
| property_title | string (copied from the listing) |

### Message (Messaging Service)
| Field | Type |
|---|---|
| message_id | string |
| thread_id | string |
| sender_id | string (a guest_id or host_id) |
| receiver_id | string (a guest_id or host_id) |
| timestamp | datetime |
| message_text | string |
| delivery_status | `"sent"` \| `"delivered"` \| `"read"` |

### Review (Review Service)
| Field | Type | Notes |
|---|---|---|
| review_id | string | |
| reservation_id | string | |
| property_id | string | |
| guest_id | string | |
| guest_name | string | **Added with login:** the guest's display name ("Alex Chen"), copied in when the review is created (like a Thread's `guest_name`). Reviews are public, but guest profiles (`/guests/get`, with email and phone) are not, so this is how a property page shows who wrote each review. |
| host_id | string | |
| rating | number | whole number 1–5 |
| review_text | string | |
| created_datetime | datetime | |
| response_text | string\|null | the host's reply |

---

## 4. Endpoints

Paged responses use this shape (pages start at 1; `page_size` is 1–100):

```json
{ "items": [ ... ], "total": 29, "page": 1, "page_size": 12 }
```

Non-paged lists use `{ "items": [ ... ] }`.

### User Service

| Endpoint | Request body | Response |
|---|---|---|
| `POST /auth/signup` | Guest: `{ "role": "guest", "email", "password", "first_name", "last_name", "phone", "location" }`. Host: `{ "role": "host", "email", "password", "name", "phone" }`. No admin sign-up. | `201 { "token", "user": { "id", "role", "name" } }`, already logged in. `400` validation (password under 8 characters, bad email, missing field, role not guest/host), `409 EMAIL_TAKEN`. |
| `POST /auth/login` | `{ "email", "password" }` (email compared ignoring upper/lower case) | `{ "token", "user": { "id", "role", "name" } }`. `401 UNAUTHENTICATED` "Wrong email or password." for both an unknown email and a wrong password. |
| `POST /guests/create` | Guest **without** `guest_id`, `saved_properties_count`, `booking_count`, `profile_created_datetime` | `201` Guest |
| `POST /guests/get` | `{ "guest_id" }` | Guest |
| `POST /guests/update` | `{ "guest_id", ...only the fields being changed }` | updated Guest |
| `POST /guests/delete` | `{ "guest_id" }` | `{ "guest_id", "deleted": true }` (also removes the guest's saved properties). Returns `409 INVALID_STATUS` while the guest has upcoming pending or approved stays (`details.reservation_ids` lists them); past reservations and reviews are kept. |
| `POST /guests/search` | `{ "query"?, "location"?, "page", "page_size" }`; `query` = contains-match on name or email, `location` = contains-match on location (both case-insensitive) | paged Guest |
| `POST /hosts/create` | `{ "name", "email", "phone"?, "profile_photo_url"? }` | `201` Host |
| `POST /hosts/get` | `{ "host_id" }` | Host |
| `POST /hosts/update` | `{ "host_id", ...changed fields among name, email, phone, profile_photo_url }` | updated Host |

### Property Service

| Endpoint | Request body | Response |
|---|---|---|
| `POST /properties/create` | Property **without** `property_id`, `rating`, `review_count`, `created_datetime`. Required: `host_id`, `title`, `property_type`, `address`, `city`, `state`, `zip_code`, `capacity`, `bedrooms`, `bathrooms`, `nightly_price`, `cleaning_fee` | `201` Property |
| `POST /properties/get` | `{ "property_id", "guest_id"? }` | Property plus `"is_saved"` (same meaning as in search: `true` if `guest_id` saved it, `false` otherwise or when no `guest_id` is sent). Inactive listings are returned too. |
| `POST /properties/update` | `{ "property_id", "host_id", ...only the fields being changed }`. `host_id` is the **acting host** and must own the listing (else `403`); the owner can't be changed. | updated Property |
| `POST /properties/delete` | `{ "property_id", "host_id" }`. `host_id` must own the listing (else `403`). | `{ "property_id", "deleted": true }`. Returns `409 INVALID_STATUS` if the listing still has upcoming pending or approved reservations (`details.reservation_ids` lists them). |
| `POST /properties/search` | see below | paged PropertySearchResult |
| `POST /properties/save` | see below | see below |
| `POST /properties/availability` | One endpoint with an `action` (default `"get"`), see below | see below |

#### `POST /properties/search`

Request (every filter is optional; `page` and `page_size` are required):

```json
{
  "location": "san jose",
  "check_in": "2026-12-04",
  "check_out": "2026-12-06",
  "guest_count": 2,
  "min_price": 100,
  "max_price": 250,
  "property_types": ["house", "condo"],
  "amenities": ["parking", "kitchen"],
  "min_rating": 4.5,
  "available_only": true,
  "guest_id": "g_001",
  "host_id": "h_001",
  "page": 1,
  "page_size": 12
}
```

| Filter | Rule |
|---|---|
| location | case-insensitive **contains** match on `city` **or** `address` ("san jose", "Santana Row") |
| check_in / check_out | send both or neither; check_out must be after check_in |
| guest_count | `capacity >= guest_count` |
| min_price / max_price | on `nightly_price`, inclusive; min must not be above max |
| property_types | property matches **any** of them |
| amenities | property has **all** of them |
| min_rating | `rating >= min_rating` |
| available_only | needs check_in/check_out (else `400`); excludes properties with any non-`available` block overlapping the stay |
| guest_id | doesn't filter; fills `is_saved` for this guest |
| host_id | only this host's listings, **including inactive ones** (for the host's "My listings" page). Without it, only `active` listings are returned. |
| status | `"active"` or `"inactive"`: only listings with that status (used with `host_id`; without `host_id` only active listings exist in the results anyway) |

Results are in `property_id` order. Each item is a Property plus one extra field:

```json
{ "property_id": "p_001", "...all Property fields...": "...", "is_saved": true }
```

`is_saved` is an **extension**: `true` if `guest_id` saved this property, otherwise `false` (always `false` when no `guest_id` is sent).

#### `POST /properties/save`

There is no separate unsave endpoint; `saved: false` unsaves. Saving twice or unsaving something not saved is fine (same result).

Request:
```json
{ "guest_id": "g_001", "property_id": "p_005", "saved": true }
```
Response:
```json
{ "property_id": "p_005", "saved": true, "saved_properties_count": 4 }
```

#### `POST /properties/availability`

One endpoint, three actions:

| `action` | Request body | Response |
|---|---|---|
| `"get"` (or left out) | `{ "property_id", "start_date", "end_date" }` | `{ "items": AvailabilityBlock[] }` = every block overlapping the range |
| `"block"` | `{ "action": "block", "property_id", "host_id", "start_date", "end_date" }` | `201` the new AvailabilityBlock (`status: "blocked"`, `source: "host"`) |
| `"unblock"` | `{ "action": "unblock", "availability_id", "host_id" }` | `{ "availability_id", "unblocked": true }` |

**Availability rules (spec §13.3, team decision):**
1. `host_id` must own the listing, else `403 UNAUTHORIZED`.
2. A new block may **not overlap any blocked or booked night** (from another host block or a
   reservation): `409 DATE_CONFLICT`, with `details.availability_id` = the block it clashed with.
   No merging. The first write wins, and the second gets the 409 and must pick other dates. This must
   be enforced atomically in the database (same as double booking), so two hosts or services
   writing at the same moment can't both succeed.
3. Blocks can't start in the past (`400`); `end_date` must be after `start_date` (`400`).
4. Only blocks with `source: "host"` can be unblocked. Booking blocks return
   `409 INVALID_STATUS`; free those nights by declining or cancelling the reservation.
5. A guest's booking request that overlaps a host block gets `409 DATE_CONFLICT` (booking rule 2).

#### WebSocket `/properties/{property_id}/availability/stream` (live availability, spec §13.4)

While a guest has a property page open, it keeps this socket open (`ws://` or `wss://` on the
Property Service's base URL). Whenever a block on that property is **added or removed**, the
service sends one JSON message to every socket open for that property. This is how a guest sees
"dates no longer available" without a refresh (team decisions R1a, R2a).

- **Nothing is sent on connect.** The page reads the calendar with `POST /properties/availability`
  every time the socket opens, including after a reconnect (R7a), so the server needs no replay.
- **Unknown property:** close the socket with code `4404`. The page does not retry codes ≥ 4000.
  Any other close is retried by the page (1 s, 2 s, 4 s, then every 8 s).
- **Message = the shared envelope (spec 6.2):**

| Field | Value |
|---|---|
| event_type | `"availability.blocked"` (a block was added) or `"availability.released"` (a block was removed) |
| trace_id | the **reservation's `trace_id`** when a booking caused it; a new UUID for a host block / unblock |
| timestamp | UTC ISO time **when the block was written**; the page measures notification latency from here |
| actor_id | the service that made the change: `"booking-service"` or `"property-service"`. **Never a guest id**: every viewer of the property receives this message |
| entity | `{ "entity_type": "property", "entity_id": "<property_id>" }` |
| payload | `{ "block": AvailabilityBlock, "reason": "booking_requested" \| "booking_declined" \| "booking_cancelled" \| "host_blocked" \| "host_unblocked" }`. For `released`, `block` is the block as it was before removal |
| idempotency_key | `"<trace_id>:<availability_id>:<event_type>"`: unique per change. The page ignores a repeat |

When to send (Kafka → Property Service → sockets):

| Change | event_type | reason |
|---|---|---|
| The booking worker held the dates (request moved from `processing` to `pending`, booking rule 1). Nothing is sent for a `failed` request | `availability.blocked` | `booking_requested` |
| Request declined, or expired by the daily job before check-in* | `availability.released` | `booking_declined` |
| Reservation cancelled (by guest or host) | `availability.released` | `booking_cancelled` |
| Host blocks / unblocks dates | `availability.blocked` / `availability.released` | `host_blocked` / `host_unblocked` |

\* An expiry only frees nights whose check-in has already passed, so the mock doesn't send it; the real service may.

**What the page does with it:** it adds or removes the block in the calendar. If the guest's picked nights now
overlap a block, the "Request to book" button is disabled with a notice (R4a, R5a). The `409 DATE_CONFLICT` on
`/bookings/request` stays as the backstop for anything the socket missed.

**Latency (spec §13.4):** for every message the page logs the server `timestamp`, the time the message
arrived, and the time the calendar showed it. It then sends `availability.notified` to `/events/ingest`
(see Analytics) with `latency_ms`, in the same `trace_id`. This number is only accurate if the service
machines and the demo laptop keep their clocks in sync (NTP), because it compares two clocks (R9a).

### Booking Service

| Endpoint | Request body | Response |
|---|---|---|
| `POST /bookings/request` | `{ "property_id", "guest_id", "check_in", "check_out", "guest_count", "guest_message"?, "idempotency_key" }` | **`202`** Reservation with status **`processing`** (async, see §5 rule 8). The same `idempotency_key` again returns the original reservation with `200`, whatever its status now. |
| `POST /bookings/get` | `{ "reservation_id" }` | Reservation |
| `POST /bookings/byProperty` | `{ "property_id", "status"? }` | `{ "items": Reservation[] }`, **without** `processing` and `failed` reservations (the host only sees requests the worker accepted) |
| `POST /bookings/byGuest` | `{ "guest_id", "status"? }` | `{ "items": Reservation[] }`, every status including `processing` and `failed` |
| `POST /bookings/approve` | `{ "reservation_id", "host_id", "idempotency_key" }` | updated Reservation |
| `POST /bookings/decline` | `{ "reservation_id", "host_id", "reason"?, "idempotency_key" }` | updated Reservation (reason saved in `cancellation_reason`) |
| `POST /bookings/cancel` | `{ "reservation_id", "guest_id" **or** "host_id", "cancellation_reason", "idempotency_key" }`: send exactly one of guest_id / host_id | updated Reservation |

### Messaging Service (owner: Himja)

| Endpoint | Request body | Response |
|---|---|---|
| `POST /threads/open` | `{ "guest_id", "host_id", "property_id", "reservation_id"?, "actor_id" }` | **One thread per guest + host + listing**: returns the existing one (`200`, and updates its `reservation_id` if one is sent) or creates it (`201`). Response is a ThreadSummary for `actor_id`. |
| `POST /threads/get` | `{ "thread_id", "user_id" }` | ThreadSummary for `user_id` |
| `POST /threads/byUser` | `{ "user_id" }` (a guest_id or host_id) | `{ "items": ThreadSummary[] }`, most recent activity first |
| `POST /messages/list` | `{ "thread_id", "user_id" }` | `{ "items": Message[] }`, **oldest first** |
| `POST /messages/send` | `{ "thread_id", "sender_id", "message_text" (1–2000 characters after trimming), "idempotency_key" }` | `201` Message with `delivery_status: "sent"` and `receiver_id` = the other participant. The same `idempotency_key` again returns the first message (`200`). |

**ThreadSummary** = Thread plus:

| Field | Type | Notes |
|---|---|---|
| last_message | `{ text, timestamp, sender_id }` \| null | the newest message in the thread |
| unread_count | number | messages **to the asking user** whose `delivery_status` isn't `"read"` |

**Messaging rules (team decisions):**
1. **Participants only:** `threads/get`, `messages/list` and `messages/send` return `403 UNAUTHORIZED` unless
   `user_id` / `sender_id` is the thread's guest or host.
2. **Opening a thread:** `actor_id` must be the guest or the host (`403`); `host_id` must host `property_id` (`400`);
   a `reservation_id`, if sent, must belong to that guest and listing (`400`). **A host may only open a thread with a
   guest who has a reservation (any status) at that listing** (`403`, so no cold messages). Guests may message any host.
3. **Delivery status** (decided by the server, no extra endpoint):
   - `sent`: the message was stored.
   - `delivered`: it appeared in the receiver's `threads/byUser` response.
   - `read`: the receiver called `messages/list` for that thread.
4. **Live updates:** none yet (no WebSocket). The UI checks an open conversation every 5 s, the thread list every 15 s
   and the unread badge every 30 s.
5. Kafka: publish `message.sent` (spec 6.1) with the message as payload and `idempotency_key` = `message_id`.

### Review Service (owner: Himja)

| Endpoint | Request body | Response |
|---|---|---|
| `POST /reviews/create` | `{ "reservation_id", "guest_id", "rating" (whole number 1–5), "review_text" (20–1000 characters after trimming) }` | `201` Review. The server fills `review_id`, `property_id`, `host_id` (from the reservation), `created_datetime`, `response_text: null`. |
| `POST /reviews/get` | `{ "review_id" }` | Review |
| `POST /reviews/byProperty` | `{ "property_id", "page", "page_size" }` | paged Review, **newest first** |
| `POST /reviews/byGuest` | `{ "guest_id" }` | `{ "items": Review[] }` newest first. **Extension** (not in spec §6): lets the Trips page find completed stays that still need a review. |
| `POST /reviews/respond` | `{ "review_id", "host_id", "response_text" (10–1000 characters) }` | updated Review |

**Review rules (team decisions):**
1. A review needs a reservation with status **`completed`** (else `409 INVALID_STATUS`), written by **that
   reservation's guest** (else `403 UNAUTHORIZED`), and **one review per reservation** (else `409 DUPLICATE_REVIEW`).
2. A new review **updates the listing**: `review_count + 1` and
   `rating = round((old_rating × old_count + new_rating) ÷ (old_count + 1), 2)`.
   (In the seed data a listing's `review_count` is its whole history; the Review Service may hold fewer
   full review records. The UI shows "Showing N of M reviews" when that happens.)
3. Only the **listing's host** may reply (`host_id` must match the review's `host_id`, else `403`), **once**
   (else `409 DUPLICATE_REVIEW`).
4. Reviews can't be edited or deleted. A deleted guest's reviews stay; the UI shows them as "Former guest".
5. Kafka: publish `review.created` (spec 6.1) with the review as payload and `idempotency_key` = `review_id`,
   so the Property Service can update the rating.

### Analytics & Logging Service (owner: Uday)

Implemented in `services/analytics-service/` (port 8006). The dashboards read everything from these endpoints. `GET` endpoints take query parameters;
`?days=` is `7`, `30` (default) or `90` (anything else is `400`). Types: `frontend/src/types/analytics.ts`.

**Where the numbers come from (team decision A1a, "hybrid"):** state is read, SELECT-only, from the other services'
databases (reservations, status history, listings, hosts, guests and saves in MySQL as user `analytics_reader`; reviews and
AI debates in MongoDB). Activity comes from Kafka: the group `analytics-consumers` reads every topic and stores the messages
in MongoDB (`events`, unique per topic + `idempotency_key`; `trace_steps`; `dead_letters`). Consumer lag is sampled every
minute into `consumer_lag`. Calendar days and months are America/Los_Angeles dates (section 1).

| Endpoint | Query / body | Response |
|---|---|---|
| `POST /events/ingest` | one **shared envelope** (spec 6.2) as the body | `202 { "accepted": true, "duplicate": false }`; the same `idempotency_key` again returns `200` with `"duplicate": true`. An invalid envelope returns **`400`** and is counted as a **rejected envelope** and written to the dead-letter list. |
| `GET /analytics/guest/dashboard` | `guest_id` (required), `days`, `trace_id`? | GuestDashboard |
| `GET /analytics/host/dashboard` | `host_id` (required), `days`, `trace_id`? | HostDashboard |
| `GET /analytics/platform/dashboard` | `days`, `trace_id`? | PlatformDashboard (**extension**, not in spec §6) |
| `GET /analytics/ai/dashboard` | `days`, `trace_id`? | AiDashboard (**extension**) |
| `GET /analytics/traces` | `limit` (1–100, default 20) | `{ "items": TraceSummary[] }`: recent journeys, newest first (**extension**) |
| `GET /analytics/traces/{trace_id}` | none | Trace (`404` if unknown) (**extension**) |
| `GET /analytics/properties/top` | `limit` | `{ "items": [{ property_id, title, city, bookings, revenue }] }` by approved/completed bookings |
| `GET /analytics/funnel` | `days`, `host_id`? | `{ host_id, days, funnel }`, the views → saves → requests → approved funnel (all hosts if no `host_id`) |
| `GET /analytics/geo` | none | `{ "items": [{ city, listings, bookings }] }` |

**Events the UI sends (C4a):** `property.viewed` (property page; `entity` = the property), `search.performed`
(search results; `payload` = `{ results, latency_ms }`: the number of results and how long the search took in the browser; `latency_ms` is
**new**, team decision A2a) and `availability.notified` (one per live calendar update
on a property page, spec §13.4; `trace_id` = the update's own trace, `payload` = `{ event_type, availability_id,
latency_ms, delivery_ms, render_ms }` where `latency_ms` = time from the service's timestamp to the page showing it).
Times measured across the server's and the browser's clocks are never below 0: the clocks can differ slightly, so the UI
counts a negative sample as 0 (A9a). They are fire-and-forget: the UI never shows an analytics
error to a guest, it only logs it in the browser console. The ingest endpoint must validate the envelope:
all of `event_type`, `trace_id`, `timestamp` (ISO), `actor_id`, `entity { entity_type, entity_id }`, `payload`
(object) and `idempotency_key`; an unknown `event_type` is also rejected.

**Every dashboard has a `sources` object** saying, for each section, whether its numbers are `"computed"` from
the platform's own records or `"sample"` values (and a one-line `note`). The UI shows "sample" with a chip, so
nobody presents sample Kafka metrics as measured. A real implementation returns `"computed"` everywhere it can.

**GuestDashboard:** `bookings_per_day [{ date, count }]` (one per day in the range), `status_summary [{ status, count }]`
(all of the guest's reservations), `saved_per_week [{ week_start, saves }]`, `average_match_score` (0–1 or null:
score of the stays the AI recommended to this guest), `recommendation_approvals { approved, edited, rejected }`.

**HostDashboard:** `funnel [{ step: "views"|"saves"|"requests"|"approved", count }]` (in the range),
Views are real `property.viewed` events only, counted from the first one received (A6a).
`occupancy_rate` (0–1: booked nights in the **next** `days` days ÷ (active listings × days)), `average_nightly_price`,
`average_response_minutes`, `response_rate`, and for the **last 12 months**: `revenue_by_month [{ month: "YYYY-MM", revenue }]`
(approved/completed stays by check-in month), `cancellations_by_month [{ month, cancellations }]` (cancelled or declined),
`rating_by_month [{ month, average_rating|null, reviews }]`.

**PlatformDashboard:** `events_by_topic [{ topic, count }]`: Kafka messages consumed per topic in the range, including
`trace.steps` and `dead.letter` (with `trace_id`: that journey's steps per event type),
`consumer_groups` (up to 4 names), `consumer_lag [{ time, <group>: lag, … }]` (the highest sampled lag per group in each point; `booking-workers`, `ai-chair`,
`analytics-consumers`, `property-service-rating` first), `throughput [{ time, events_per_sec }]` (the busiest minute of each
point, in events per second) (one point per day; every 3 days for 90 days), `errors_retries [{ service, errors, retries }]`
(journey steps per service: `retried` counts as a retry; `failed`, `timed_out`, `dead_lettered` as errors, A4a),
`dead_letters [{ topic, reason, trace_id, timestamp }]`, `rejected_envelopes`, `workflow_latency [{ workflow, avg_ms, p95_ms }]`. The four workflows (A3a: there is no "host notified" workflow):

| `workflow` | Measured from |
|---|---|
| `"Property search"` | `search.performed` `latency_ms` (the browser) |
| `"Booking request → stored"` | the API's `booking.requested` message → the booking worker's journey step for it |
| `"AI request → verdict"` | the task's `created_datetime` → its `result.published` event |
| `"Dates taken → other viewers’ pages"` | `availability.notified` `latency_ms` (the browser, spec 13.4) |

A workflow with no sample yet is returned with `avg_ms: 0, p95_ms: 0` and named in `sources.latency.note`.

**AiDashboard:** `debates`, `timeline { trace_id, task_id, request_text, points [{ agent, event_type, offset_ms, round }] }`
(the chosen or latest debate), `disagreement_histogram [{ bucket: "0"|"0.33"|"0.67", debates }]`, `average_challenges`,
`dissent_rate` (0–1), `votes [{ vote: "keep"|"switch"|"abstain"|"timeout", count }]`,
`evaluation [{ configuration, precision_at_10, recall_at_10, mean_rank }]` (the five configurations of spec 7.3.1; read from the
MongoDB collection `evaluation_results`, one document per configuration with exactly these fields, written by the 50-request
benchmark script; until it exists the values are sample values and `sources.evaluation.kind` is `"sample"`, A5a),
`approvals { approved, edited, rejected }`. With the `trace_id` of a debate, every value is for that debate only.

**Journeys (spec §8, filter by `trace_id`):**

- **TraceStep** = `{ trace_id, event_type, service, timestamp, latency_ms, status, error }`, where `status` is
  `"ok" | "retried" | "failed" | "timed_out" | "dead_lettered"` and `error` is a readable reason or null. These are
  the fields spec §8 says to persist for every important workflow step.
- **TraceSummary** = `{ trace_id, kind: "booking"|"ai", entity_id (reservation_id or task_id), title, started, total_ms, step_count, has_problem }`.
- **Trace** = TraceSummary plus `steps: TraceStep[]` (in time order) and `source`.

A booking journey is every step that carried the reservation's `trace_id`, in time order: its status changes (MySQL
`reservation_status_history`; a seed reservation has one "seed data" step), every Kafka message with that `trace_id`
(`booking.requested`, `availability.blocked`, approve / decline / cancel, `booking.completed`) and the journey steps services
published on `trace.steps` (e.g. the worker's hold, with its latency and retries). An AI journey is the debate's stream events.

---

## 5. Booking rules (team decisions)

1. **Pending and approved reservations hold their dates.** When the booking worker accepts a
   request (`processing` → `pending`), it adds a `booked` / `booking` availability block for its dates.
   A `processing` or `failed` reservation holds nothing. Declining or
   cancelling removes that block. Approving keeps it. **Every add or remove is pushed live to
   everyone viewing the property** (WebSocket `/properties/{property_id}/availability/stream`, spec §13.4).
2. **Request validation, in order.** The API answers these at once (synchronous):
   - All required fields → `400`
   - Repeated `idempotency_key` → return the original reservation, `200`
   - Valid dates, check-in not in the past, check-out after check-in → `400`
   - `guest_count` ≥ 1 → `400`
   - Property exists → `404`
   - Property is `active` → `409 INVALID_STATUS`
   - Guest exists → `404`
   - `guest_count` ≤ capacity → `400`

   Then `202` `processing`. The **booking worker** makes the last two checks, because they need the
   database's atomic hold (rule 7), and records a failure on the reservation instead of an HTTP error:
   - Same guest, same property, overlapping `pending` or `approved` request → `failed`, `failure_code: "DUPLICATE_BOOKING"`
   - Any blocked or booked overlap → `failed`, `failure_code: "DATE_CONFLICT"`, `cancellation_reason`
     "Some of these dates are no longer available. Please pick other dates."
   - Otherwise → `pending`, dates held.
3. **Approve / decline:** only the property's host (`host_id` must own the property, else
   `403`), and only while `pending` (else `409 INVALID_STATUS`).
4. **Cancel:**
   - **Guest** (`guest_id` = the reservation's guest, else `403`): allowed for `pending` or `approved`. The reason is optional (empty → stored as `null`).
   - **Host** (`host_id` owns the property, else `403`): allowed only for `approved`; `cancellation_reason` is required (`400` if empty). Hosts decline pending requests instead.
   - Both: only **before the check-in day** (`check_in` must be after today, else `409 INVALID_STATUS`).
   - No fees or refunds.
5. **Idempotency** (spec §10): every request, approve, decline and cancel carries an
   `idempotency_key` (the frontend sends a random UUID per user action and reuses it on retry).
   If the same key arrives again, return the result of the first call with `200` and change nothing.
6. **Status transitions:** `processing → pending | failed` (the worker), `pending → approved | declined | cancelled`, `approved → cancelled | completed`.
   A `processing` reservation can't be approved, declined or cancelled yet (`409 INVALID_STATUS`).
   `completed` is set after check-out (by a backend job; the frontend never sets it).
   **The Booking Service must run this job:** e.g. once a day, every `approved` reservation whose
   `check_out` is today or earlier becomes `completed` (with a `booking.completed` Kafka event).
   Reviews require a `completed` stay (Review rule 1), so without this job no new stay can ever be
   reviewed.
   The same job **expires stale requests**: every `pending` reservation whose `check_in` date has
   passed becomes `declined` with `cancellation_reason` "Expired: the host didn’t respond before
   check-in." and its dates are released (team decision M2a). The mock runs this job before every API call.
7. **Double booking (spec §13.1):** the worker's "no overlap" check must be enforced by the
   database or a transaction, not only by a read-then-write in code, so two simultaneous
   requests can't both succeed. The mocks don't do this for you.
8. **Async booking (spec 3.1, 6.1, 13.2).** `POST /bookings/request` saves the reservation as
   `processing`, publishes `booking.requested` (key = `property_id`, with the reservation's
   `trace_id`) and returns `202`. The booking worker consumes it and, in **one database transaction**,
   checks, holds the dates (or records the failure), writes the status change and its idempotency
   record, and only then commits the Kafka offset. If the worker is stopped, requests stay
   `processing` and are processed when it restarts, each exactly once (spec 13.2). The UI polls
   `/bookings/get` every second while a reservation is `processing` (every 5 s after 15 s, with a
   "still processing" note) and then shows the result or the failure reason.

---

## 6. AI Agent Service (owner: Himja)

The UI starts a recommendation, watches the debate live over a WebSocket, and then the guest
approves, edits or rejects the result. Types: `frontend/src/types/ai.ts`. Mock:
`frontend/src/mocks/ai/` (it runs a full debate on the seed data).

### 6.1 Endpoints

| Endpoint | Request | Response |
|---|---|---|
| `POST /ai/requests` | `{ "guest_id", "request_text" (10–500 chars), "demo"?: { "delay_risk_agent"?: bool, "invalid_agent_output"?: bool }, "weights"?: MatcherWeights, "parent_task_id"?: string }`. `weights` and `parent_task_id` are optional and **new** (spec 13.6, see 6.7). | `202 { "task_id", "trace_id", "status": "waiting" }` |
| `GET /ai/tasks/{task_id}` | none | `{ "task": AiTask, "events": StreamEvent[] }`: the task **and every event so far**, in `seq` order (so a reload rebuilds the debate) |
| `GET /ai/results/{task_id}` | none | `AiResult`; `409 INVALID_STATUS` while the debate is still running |
| `POST /ai/tasks/{task_id}/approve` | `{ "guest_id", "edits"?: { "property_id"?, "rationale"? }, "reason"? }` | updated `AiResult`. With any real edit, the decision is `"edited"`, otherwise `"approved"`. `edits.property_id` must be one of `result.ranked` (else `400`). |
| `POST /ai/tasks/{task_id}/reject` | `{ "guest_id", "reason" }` (reason required) | updated `AiResult` with decision `"rejected"` |
| WebSocket `/ai/tasks/{task_id}/stream?after_seq=N` | none | see 6.3 |
| `GET /ai/feedback` | none | `{ "items": FeedbackItem[] }`, newest first (**admin only**, see 6.8) |
| `GET /ai/versions` | none | `VersionsResponse` (**admin only**, see 6.8) |
| `POST /ai/versions/{version_id}/promote` | `{}` | `VersionsResponse` with `version_id` active (**admin only**). `404` unknown version, `409 INVALID_STATUS` if it is already active or older than the active one (then use rollback). |
| `POST /ai/versions/{version_id}/rollback` | `{}` | `VersionsResponse` with the older `version_id` active again (**admin only**). `409 INVALID_STATUS` if it is already active or newer than the active one. |

Errors use the normal error format: unknown task `404`; a different guest approving or rejecting
`403 UNAUTHORIZED`; approving/rejecting before the result exists, or a second time,
`409 INVALID_STATUS`; bad input `400`. The UI never sees the agents directly, only these endpoints.

**Human approval (spec 7.5.1):** approving does **not** book anything. The UI shows a link to the
booking page, and the guest sends the booking request themselves. No agent may confirm a
booking, change availability or send a message.

### 6.2 Shapes

**AiTask**

| Field | Type | Notes |
|---|---|---|
| task_id | string | e.g. `"task_001"` |
| trace_id | string | UUID; **never changes** across the whole workflow (request, every round, challenge, vote, result, approval) |
| guest_id | string | |
| request_text | string | |
| status | TaskStatus | `"waiting"`, `"planning"`, `"in_debate"`, `"waiting_for_approval"`, `"completed"`, `"failed"`, `"timed_out"` (spec 7.5.1) |
| demo | `{ delay_risk_agent: bool, invalid_agent_output: bool }` | the demo switches used (both `false` by default) |
| plan | Plan \| null | |
| requirements | ParsedRequirements \| null | |
| matcher_version | string | **new**: the Matcher version active when the task started, e.g. `"matcher-v1"` (spec 7.5.4) |
| weights | MatcherWeights | **new**: the weights the Matcher used (the version's, or the request's own on a rerun) |
| parent_task_id | string \| null | **new**: on a rerun, the task it reruns |
| created_datetime / updated_datetime | datetime | |
| error | string \| null | |

**Plan** (spec 7.5.2): `{ plan_id, trace_id, created_datetime, steps: PlanStep[] }`.
**PlanStep**: `{ step_id ("s1"…), order, title, input, expected_output, agent, status, note }`, where `status` is
`"pending" | "in_progress" | "done" | "skipped" | "failed"`. The 7 steps are the spec's: read requirements (parser),
retrieve properties, independent rankings, find disagreements, challenges and responses,
re-check availability (chair), prepare the recommendation (explanation). A skipped or failed step
must have a `note` explaining why (never continue silently).

**ParsedRequirements**: `{ location, check_in, check_out, dates_assumed, guest_count, max_nightly_price, min_rating, amenities[], property_types[] }`;
anything not mentioned is `null` (or `[]`). If the request has no dates, the parser picks some
and sets `dates_assumed: true`.

**AgentId**: `"parser"`, `"matcher"`, `"risk"`, `"fairness"`, `"explanation"`, `"chair"`.
Analysis agents (round 0 opinions, round 2 votes): `matcher`, `risk`, `fairness`.

**RankedProperty**: `{ property_id, title, score (0–1), reasons: string[] }`.

**AiResult**

| Field | Type | Notes |
|---|---|---|
| task_id, trace_id | string | |
| recommended | `RankedProperty + { nightly_price, city }` \| null | `null` = nothing matched (then `suggestions` is filled) |
| ranked | same type, array | top 5 candidates; the guest may pick one of these when editing |
| confidence | number 0–1 | |
| rationale | string | the plain-language explanation (generated text) |
| evidence | `{ fact, source }[]` | **measured** facts (price, rating, availability check, host stats), kept apart from the generated text (spec 13.6) |
| risks | `{ severity: "low"\|"medium"\|"high", text, source_agent }[]` | |
| consensus | boolean | `true` if a majority of the three analysis agents voted for the winner and none is missing |
| decision_rule | string \| null | the written rule the chair used when there was no consensus |
| dissent | `{ agent, preferred_property_id, reason }[]` | agents that voted for something else |
| dissent_note | string \| null | plain-language summary of who disagreed and why, plus missing agents |
| missing_agents | `{ agent, round, reason }[]` | agents that timed out or whose output was dropped |
| comparison | `{ rejected_property_id, rejected_title, why_lower }` \| null | recommended vs. the strongest rejected alternative (spec 13.6) |
| suggestions | string[] | only when nothing matched (travel coach style hints) |
| check_in, check_out, guest_count | from the requirements | carried to the booking page |
| human_decision | HumanDecision \| null | |
| matcher_version, weights, parent_task_id | as on AiTask | **new** |
| matcher_ranking | MatcherRankEntry[] | **new**: the Matcher's own top 10, **measured numbers only** (see 6.7), so two runs can be compared |
| created_datetime | datetime | when the result was published |

**HumanDecision**: `{ decision: "approved"|"edited"|"rejected", guest_id, reason, edited_property_id, edited_rationale, decided_datetime }`.
These are the spec's approval categories (7.3.2).

### 6.3 The stream

`WebSocket /ai/tasks/{task_id}/stream?after_seq=N` (`ws://` or `wss://` on the AI service's host):

1. On connect, the server **replays every event with `seq > N`**, in order, then sends new events live.
   The UI loads `GET /ai/tasks/{id}` first and connects with its last `seq`, so nothing is missed or doubled.
2. Each message is one JSON **StreamEvent** (below). Same shape as the saved history.
3. When the task is finished (`completed`, `failed`, `timed_out`), the server closes with code
   **1000**. Unknown task: close with **4404**. The UI does not reconnect after 1000 or 4000+. On any
   other drop it reconnects with backoff (1, 2, 4, 8 s) using its latest `after_seq`.
4. The stream stays open during `waiting_for_approval`, so `decision.recorded` arrives live.

**StreamEvent**: the shared Kafka envelope plus `seq`, so Kafka records can be forwarded as-is:

```json
{
  "event_type": "vote.cast",
  "trace_id": "6f1c2a9e-…",
  "timestamp": "2026-11-23T18:05:09.412Z",
  "actor_id": "fairness",
  "entity": { "entity_type": "ai_task", "entity_id": "task_001" },
  "idempotency_key": "task_001:27",
  "seq": 27,
  "payload": { "round": 2, "vote": "switch", "property_id": "p_001", "reason": "…" }
}
```

- `timestamp`: UTC **with milliseconds**; the UI uses it to measure WebSocket delivery latency.
- `actor_id`: an AgentId, `"harness"` (status, plan steps, timeouts, rejected outputs) or the `guest_id` (decision).
- `seq`: 1, 2, 3 … per task, no gaps; `idempotency_key` = `"<task_id>:<seq>"`.

| event_type | Who sends it | payload |
|---|---|---|
| `task.status` | harness | `{ status, note }` |
| `plan.created` | chair | `{ plan }` |
| `plan.step_updated` | harness | `{ step_id, status, note }` |
| `requirements.parsed` | parser | `{ requirements, candidate_ids[] }` |
| `round.started` | chair | `{ round: 0\|1\|2, deadline_ms, waiting_for: AgentId[] }` |
| `opinion.published` | matcher / risk / fairness | `{ round: 0, ranked: RankedProperty[], confidence, reasoning }` (round 0 = `debate.round.0`) |
| `agent.output_rejected` | harness | `{ agent, round, reason, invalid_fields[], action: "retry"\|"dropped" }` |
| `reflection.recorded` | the agent | `{ round, cycle (1 or 2), checks: { constraint, evidence, risk, conflict, action } (each `{ result: "pass"\|"concern", note }`), decision: "keep"\|"revise"\|"reject" }` (spec 7.5.3) |
| `disagreement.detected` | chair | `{ round: 0, score (0–1), method, top_picks: { agent, property_id }[], summary }` |
| `challenge.issued` | chair | `{ round: 1, challenge_id, to_agent, about_property_id, question }` (`debate.round.1`) |
| `challenge.answered` | the challenged agent | `{ round: 2, challenge_id, answer, evidence[] }` (`debate.round.2`) |
| `vote.cast` | matcher / risk / fairness | `{ round: 2, vote: "keep"\|"switch"\|"abstain", property_id, reason }` (every vote has a reason) |
| `agent.timed_out` | harness | `{ agent, round, deadline_ms, reason, fallback }` |
| `result.published` | chair | `{ result: AiResult }` (`ai.results`) |
| `decision.recorded` | guest | `{ decision: HumanDecision }` |

### 6.4 Debate rules (team decisions)

1. **Disagreement** = `1 − (agents agreeing with the most common #1 pick ÷ agents that published)`,
   from 0 (all agree) to ~0.67 (three different picks). The chair challenges when it is above 0.
2. **The Fairness Auditor is always challenged at least once** (spec 7.2), even when everyone agrees.
3. **Deadlines:** each round has `deadline_ms` (8 s in the mock for rounds 0 and 2). An agent
   that misses it gets an `agent.timed_out` event, the debate **continues with the agents that
   answered** (spec 13.10), and the agent is listed in `result.missing_agents` and the `dissent_note`.
   The mock counts a timed-out agent's round-0 pick as half a vote.
4. **Votes and decision rule:** each analysis agent casts one vote with a reason. A strict majority
   means consensus. Otherwise the chair applies its written `decision_rule`: on a tie, the
   listing with fewer risk flags wins, then the lower price. Disagreement is never hidden:
   `dissent` and `dissent_note` list every agent that disagreed.
5. **Harness checks:** an agent output with an unknown `property_id`, a score outside 0–1, a
   missing field or a wrong `trace_id` is rejected with `agent.output_rejected` (one retry, then
   `dropped` and the agent counts as missing).

### 6.5 Demo failure modes (spec 7.5.5)

Optional `demo` flags on `POST /ai/requests`, both **off by default**:

| Flag | What the service must do |
|---|---|
| `delay_risk_agent: true` | Make the Risk agent miss its round-2 deadline → `agent.timed_out` for `risk`, the debate continues, and the result lists `risk` in `missing_agents`. |
| `invalid_agent_output: true` | Make one agent (the mock uses the Matcher, round 0) return an invalid output → `agent.output_rejected` with `action: "retry"`, then the agent's valid output. |

### 6.6 Trace isolation (spec 13.11, mandatory)

Three or more debates can run at the same time. To keep them apart:

1. **Kafka key = `trace_id`** on every AI topic (`ai.requests`, `debate.round.0/1/2`, `ai.results`),
   so one debate's messages stay in order on one partition.
2. Every event carries both `trace_id` and `entity.entity_id` (= `task_id`). A chair or agent
   **only consumes messages whose `trace_id` belongs to its task**.
3. The WebSocket for a task **must only send events whose `trace_id` and `entity_id` match that task.**
4. The UI double-checks: any event with another `trace_id` or `task_id` is **dropped**, logged as
   `[ai-stream] DROPPED event from another trace` in the browser console, and counted on the page.
   A debate page must never show another debate's messages.


### 6.7 Matcher weights and reruns (spec 13.6)

**MatcherWeights** = `{ amenity_fit, price, rating, risk_penalty, review_count }`, each a number **0–1**
(not all 0). The Matcher's score for a listing is

`(amenity_fit·A + price·P + rating·R + review_count·C − risk_penalty·K) / (sum of the five weights)`, clamped to 0–1,

where the **parts** are measured values from 0 to 1: A = share of the requested amenities the listing has,
P = how far under the budget it is, R = rating above 4 (`rating − 4`), C = review count / 60, K = host risk
(0.6 if the host cancelled stays, +0.25 if they reply to under 80% of messages, +0.15 if unverified).
**Must-haves** (guests, dates free, budget, property type, minimum rating) are not a weight: a listing that
misses one always ranks below every listing that meets them; the weights order listings within each group.

**MatcherRankEntry** = `{ rank, property_id, title, score, meets_must_haves, parts: { amenity_fit, price, rating, risk_penalty, review_count } }`.

**Rerun:** `POST /ai/requests` with the **same** `request_text`, new `weights` and `parent_task_id` starts a full
new debate (new `task_id` and `trace_id`). Rules: `parent_task_id` must exist (`404`) and belong to the same
guest (`403`); the text must equal the parent's (`400`); every weight 0–1 and not all 0 (`400`). The UI
compares the two results' `matcher_ranking` (ranks, scores, which weight change moved the #1) and shows the
generated `rationale` separately.

### 6.8 Self-improvement: feedback and versions (spec 7.5.4, 7.5.5)

**FeedbackItem** = `{ feedback_id, trace_id, task_id, guest_id, recommended_property_id, recommended_title,
decision ("approved"|"edited"|"rejected"), reason, decided_datetime, sample (bool), outcome
("led_to_version"|"rejected"|null), outcome_version, outcome_reason }`. Every human decision on a result
becomes one item; `sample: true` marks labelled sample entries. `outcome` records what the team did with it:
it led to a new version (e.g. `matcher-v2`), or it was rejected as insufficient or unreliable (with the reason).

**MatcherVersion** = `{ version_id, change, weights: MatcherWeights, based_on_feedback_ids, evaluation, created_datetime }`,
**VersionEvaluation** = `{ precision_at_10, recall_at_10, mean_rank, avg_latency_ms }` on the fixed evaluation set.

**VersionsResponse** = `{ active_version_id, versions: MatcherVersion[] (oldest first), baseline: { name } + VersionEvaluation,
history: { action ("promote"|"rollback"), version_id, by_id, by_name, at }[], evaluation_sample (bool) }`.

Rules: a change to the Matcher is a **new version** (`matcher-v2`), never an edit of the old one; the old
version stays available for rollback. **Nothing is promoted automatically**: only the admin promotes, after
comparing the evaluation with the previous version and the baseline. A debate uses the version that is
active when it starts and records it (`matcher_version`). The mock's versions: `matcher-v1` (weights
0.6 / 0.35 / 0.1 / 0 / 0.1) and `matcher-v2` (review_count 0, the change the Fairness Auditor proposes).
The evaluation numbers are the 50-request benchmark's (`docs/reports/benchmark.md`, `evaluation_sample: false`); the frontend mock still shows sample values (`true`).

---

## 7. Mock reference data

The frontend mocks start from fixed seed data (`frontend/src/mocks/data/`) that you can use to
compare responses:
- 8 hosts (`h_001`–`h_008`), 12 guests (`g_001`–`g_012`)
- 30 properties (`p_001`–`p_030`) in San Jose, Sunnyvale and Mountain View; `p_012` is inactive
- 24 reservations in every status, and 5 host-blocked date ranges
- 6 recent reviews (`v_001`–`v_006`) on completed stays; `v_003` and `v_006` have no host reply yet, and Alex's completed stay `r_012` has no review
- 40 older completed stays (`r_025`–`r_064`) with reviews (`v_007`–`v_046`), 3–4 per San Jose listing
- 5 conversations (`t_001`–`t_005`, 12 messages) in mixed delivery states

Seed dates are relative to today, so they're always in the right past or future.
The spec's demo search ("San Jose, 2 guests, ≤ $250, parking + kitchen, rating ≥ 4.5")
returns `p_001`, `p_002`, `p_003`, `p_005`, `p_008`, `p_011`.
