# Three original extension proposals (spec 13.14)

The first is built and running in the client; the other two are designs that reuse what already exists. None is one of the
spec's own examples.

## 1. Floating AI concierge (built)

| | |
| --- | --- |
| **Purpose** | Ask the AI from anywhere, without leaving the page you are on. A round button sits on every guest page (`frontend/src/components/ai/AssistantLauncher.tsx`). On the search page it starts from the current filters (city, dates, guests, price, amenities); elsewhere the guest types a request. |
| **User benefit** | The debate runs in a small non-blocking panel and keeps running while the guest browses (the launcher is mounted once in the layout, so the task survives page changes). Agent chips and a "Now:" line show progress; a gold dot on the button says the verdict is ready; the compact verdict has Approve / Reject, and "Open full debate" leads to The Forum for edits. No context switch, no retyping filters. |
| **Services and technology** | React client; AI service (`POST /ai/requests`, WebSocket `/ai/tasks/{id}/stream` with `after_seq` replay); Kafka debate topics; nothing new on the server. |
| **What a full version adds** | Resume after a full page reload (keep the `task_id` in session storage and replay from `seq`); a browser notification when the verdict lands while the tab is in the background; "use these filters" to send the parsed requirements back to the search page; concierge on host pages for pricing questions (proposal 3). |
| **Challenges** | One stream across page changes without leaking sockets; keeping the compact view honest (dissent and missing agents shown, not only the pick). |
| **Feasibility** | Already working end to end against the real AI service; the additions are client-side only. |

## 2. Saved-listing watch: price-drop and freed-dates alerts

| | |
| --- | --- |
| **Purpose** | A guest who saves a listing is told when its nightly price drops or when blocked dates in their wish-list window free up (a host unblocks, or a reservation is declined or cancelled). |
| **User benefit** | Guests stop re-checking listings by hand, and hosts fill freed nights faster. |
| **Services and technology** | Property Service publishes a new `property.price_changed` event on update; a new consumer group `watch-alerts` reads it and the existing `availability.released`; it looks up who saved the listing (`saved_properties`) and sends the notice through the Messaging Service as a system thread, plus an in-app badge. Redis remembers what was already sent. |
| **Challenges** | No spam: at most one alert per guest per listing per day, idempotent by `(guest, property, day)` so a Kafka redelivery never sends twice; only real drops (ignore a change that is reverted within an hour). |
| **Feasibility** | About a week for one person: it reuses the envelope, `run_consumer()` with its retries and dead letters, the saves table and the Messaging service. Only one new event type and one consumer. |

## 3. Host pricing suggestion with human approval

| | |
| --- | --- |
| **Purpose** | Hosts get a suggested nightly price per listing and month, based on their own occupancy, the funnel (views → saves → requests) and similar listings nearby. It is applied only after the host approves it. |
| **User benefit** | New hosts in particular price too high or too low; a suggestion with its reasons ("occupancy 28% next month, similar condos in Sunnyvale average $185") helps them fill nights without giving up control. |
| **Services and technology** | Analytics (occupancy and funnel already computed), a pricing agent on the existing agent framework (Kafka topics `pricing.requests` / `pricing.results`, the same harness: plan, deadlines, output checks), the Property Service's `update` for the approved price, which also bumps the search cache version. |
| **Challenges** | Fairness and stability: no suggestion that undercuts a host's own floor, a cap on the change per step (for example ±15%), and the same approve / edit / reject flow and feedback log as recommendations, so a bad suggestion is visible and can be rolled back. |
| **Feasibility** | Two weeks: the numbers exist in Analytics, the agent harness and the approval flow exist in the AI service; the new parts are one agent, two topics and a host page. |
