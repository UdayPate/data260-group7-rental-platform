"""The four dashboards and the spec's top / funnel / geo endpoints.

Where each number comes from (team decision A1a, "hybrid"):
  - STATE is read from the other services' databases, read-only: reservations, listings, hosts and saves
    (Tanya's MySQL, user `analytics_reader`, SELECT only), reviews and AI debates (Himja's MongoDB).
  - ACTIVITY comes from the Kafka messages this service stored (store.py): page views, searches, live
    calendar updates, events per topic, journey steps, dead letters, consumer lag.
Every number is "computed" (the `sources` notes say from what), except the evaluation table until
the 50-request benchmark has written its results (A5a).

Calendar days ("the last 30 days", months) are America/Los_Angeles dates, like every "today" rule.
The formulas are the same as the frontend mock's (frontend/src/mocks/analytics/dashboards.ts).
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from typing import Any

from xenia_shared.db import fetch_all, fetch_one, get_db, number
from xenia_shared.errors import ApiError
from xenia_shared.timeutil import LOCAL_TZ, today_local, utc_now

from . import journeys, store

STATUSES = ["processing", "pending", "approved", "completed", "declined", "cancelled", "failed"]
PAID = ("approved", "completed")
HIDDEN_FROM_HOST = ("processing", "failed")
# The Platform chart shows up to 4 consumer groups (P1a); these first, if they exist.
PREFERRED_GROUPS = ["booking-workers", "ai-chair", "analytics-consumers", "property-service-rating"]
# The benchmark table until Rohini and Shashank's run writes `evaluation_results` (same as the mock's sample).
SAMPLE_EVALUATION = [
    {"configuration": "Filter-count baseline", "precision_at_10": 0.41, "recall_at_10": 0.52, "mean_rank": 6.8},
    {"configuration": "Single-agent matching only", "precision_at_10": 0.53, "recall_at_10": 0.64, "mean_rank": 4.9},
    {"configuration": "Full debate without Bias Auditor", "precision_at_10": 0.57, "recall_at_10": 0.69, "mean_rank": 3.7},
    {"configuration": "Full debate with Bias Auditor", "precision_at_10": 0.59, "recall_at_10": 0.71, "mean_rank": 3.2},
    {"configuration": "Human label agreement ceiling", "precision_at_10": 0.86, "recall_at_10": 0.88, "mean_rank": 1.6},
]
HIDDEN_TIMELINE_EVENTS = ("task.status", "plan.step_updated", "round.started")


def computed(note: str) -> dict[str, str]:
    return {"kind": "computed", "note": note}


def sample(note: str) -> dict[str, str]:
    return {"kind": "sample", "note": note}


# ------------------------------------------------------------------ small helpers
def now_utc() -> datetime:
    return utc_now().replace(tzinfo=None)


def cutoff(days: int) -> datetime:
    return now_utc() - timedelta(days=days)


def local_day(moment: datetime) -> date:
    """A UTC time (as stored by MySQL and store.py) as an America/Los_Angeles calendar date."""
    return moment.replace(tzinfo=timezone.utc).astimezone(LOCAL_TZ).date()


def last_months(n: int) -> list[str]:
    """The last n months as "YYYY-MM", oldest first (local calendar)."""
    first = today_local().replace(day=1)
    months = []
    for back in range(n - 1, -1, -1):
        year, month = first.year, first.month - back
        while month <= 0:
            month += 12
            year -= 1
        months.append(f"{year:04d}-{month:02d}")
    return months


def average(values: list[float]) -> float | None:
    return None if not values else sum(values) / len(values)


def p95(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, math.floor(len(ordered) * 0.95))]


def round2(value: float) -> float:
    return round(value + 0.0, 2)


# ------------------------------------------------------------------ AI debates (Himja's MongoDB, read-only)
def debate_summaries(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One summary per task that has a result: disagreement, challenges, votes, dissent, decision, score."""
    d = store.db()
    ids = [t["task_id"] for t in tasks]
    results = {r["task_id"]: r for r in d.ai_results.find({"task_id": {"$in": ids}})}
    summaries = []
    for task in tasks:
        result = results.get(task["task_id"])
        if result is None:
            continue
        votes = {"keep": 0, "switch": 0, "abstain": 0, "timeout": 0}
        disagreement, challenges, verdict_at = 0.0, 0, None
        for e in d.ai_events.find({"task_id": task["task_id"]}).sort("seq", 1):
            kind, payload = e["event_type"], e.get("payload") or {}
            if kind == "disagreement.detected":
                disagreement = float(payload.get("score", 0))
            elif kind == "challenge.issued":
                challenges += 1
            elif kind == "vote.cast" and payload.get("vote") in votes:
                votes[payload["vote"]] += 1
            elif kind == "agent.timed_out":
                votes["timeout"] += 1
            elif kind == "result.published":
                verdict_at = store.to_ts(e["timestamp"])
        decision = (result.get("human_decision") or {}).get("decision")
        recommended = result.get("recommended") or {}
        summaries.append({
            "task_id": task["task_id"], "trace_id": task["trace_id"], "guest_id": task["guest_id"],
            "disagreement": disagreement, "challenges": challenges, "votes": votes,
            "dissent": result.get("dissent_note") is not None, "decision": decision,
            "match_score": float(recommended.get("score") or 0),
            "verdict_ms": (verdict_at - store.to_ts(task["created_datetime"])).total_seconds() * 1000 if verdict_at else None,
        })
    return summaries


def tasks_since(days: int, query: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    start = cutoff(days)
    tasks = list(store.db().ai_tasks.find(query or {}).sort("created_datetime", 1))
    return [t for t in tasks if store.to_ts(t.get("created_datetime")) >= start]


def approvals_of(debates: list[dict[str, Any]]) -> dict[str, int]:
    counts = {"approved": 0, "edited": 0, "rejected": 0}
    for debate in debates:
        if debate["decision"] in counts:
            counts[debate["decision"]] += 1
    return counts


# ------------------------------------------------------------------ Guest
def guest_dashboard(guest_id: str, days: int) -> dict[str, Any]:
    with get_db().connection() as conn:
        if fetch_one(conn, "SELECT guest_id FROM guests WHERE guest_id = %s", (guest_id,)) is None:
            raise ApiError("NOT_FOUND", f"No guest found with id {guest_id}.")
        mine = fetch_all(conn, "SELECT status, booking_datetime FROM reservations WHERE guest_id = %s", (guest_id,))
        saves = fetch_all(conn, "SELECT saved_datetime FROM saved_properties WHERE guest_id = %s", (guest_id,))
    today = today_local()
    booked_days = [local_day(r["booking_datetime"]) for r in mine]
    bookings_per_day = []
    for i in range(days):
        day = today - timedelta(days=days - 1 - i)
        bookings_per_day.append({"date": day.isoformat(), "count": booked_days.count(day)})
    saved_days = [local_day(s["saved_datetime"]) for s in saves]
    weeks = math.ceil(days / 7)
    saved_per_week = []
    for i in range(weeks):
        back = weeks - 1 - i
        start, end = today - timedelta(days=back * 7 + 6), today - timedelta(days=back * 7)
        saved_per_week.append({"week_start": start.isoformat(), "saves": sum(1 for d in saved_days if start <= d <= end)})

    debates = debate_summaries(tasks_since(days, {"guest_id": guest_id}))
    score = average([d["match_score"] for d in debates if d["match_score"] > 0])
    return {
        "guest_id": guest_id,
        "days": days,
        "bookings_per_day": bookings_per_day,
        "status_summary": [{"status": s, "count": sum(1 for r in mine if r["status"] == s)} for s in STATUSES],
        "saved_per_week": saved_per_week,
        "average_match_score": None if score is None else round2(score),
        "recommendation_approvals": approvals_of(debates),
        "sources": {
            "bookings": computed("From this guest’s reservations"),
            "saved": computed("From saved stays"),
            "recommendations": computed(f"From this guest’s {len(debates)} AI debate(s) in the range"),
        },
    }


# ------------------------------------------------------------------ Host
def host_dashboard(host_id: str, days: int) -> dict[str, Any]:
    start = cutoff(days)
    with get_db().connection() as conn:
        host = fetch_one(conn, "SELECT host_id, response_rate, response_time FROM hosts WHERE host_id = %s", (host_id,))
        if host is None:
            raise ApiError("NOT_FOUND", f"No host found with id {host_id}.")
        listings = fetch_all(conn, "SELECT property_id, status, nightly_price FROM properties WHERE host_id = %s", (host_id,))
        ids = [p["property_id"] for p in listings]
        marks = ", ".join(["%s"] * len(ids)) or "NULL"
        theirs = fetch_all(
            conn,
            f"SELECT property_id, status, check_in, check_out, booking_datetime, total FROM reservations "
            f"WHERE property_id IN ({marks}) AND status NOT IN ('processing','failed')",
            tuple(ids),
        ) if ids else []
        saves = fetch_one(conn, f"SELECT COUNT(*) AS n FROM saved_properties WHERE property_id IN ({marks}) AND saved_datetime >= %s", (*ids, start))["n"] if ids else 0
    active = [p for p in listings if p["status"] == "active"]

    views = store.db().events.count_documents({"topic": "property.viewed", "entity.entity_id": {"$in": ids}, "ts": {"$gte": start}}) if ids else 0
    requests = [r for r in theirs if r["booking_datetime"] >= start]
    funnel = [
        {"step": "views", "count": views},
        {"step": "saves", "count": int(saves)},
        {"step": "requests", "count": len(requests)},
        {"step": "approved", "count": sum(1 for r in requests if r["status"] in PAID)},
    ]

    # Occupancy: share of the next `days` nights of the active listings that are booked (approved stays).
    today = today_local()
    booked = 0
    for listing in active:
        stays = [r for r in theirs if r["property_id"] == listing["property_id"] and r["status"] in PAID]
        for i in range(days):
            night = today + timedelta(days=i)
            if any(r["check_in"] <= night < r["check_out"] for r in stays):
                booked += 1
    occupancy = 0 if not active else booked / (len(active) * days)

    months = last_months(12)
    paid = [r for r in theirs if r["status"] in PAID]
    reviews = list(store.db().reviews.find({"host_id": host_id}, {"rating": 1, "created_datetime": 1}))

    def review_month(v: dict[str, Any]) -> str:
        return local_day(store.to_ts(v.get("created_datetime"))).isoformat()[:7]

    rating_by_month = []
    for month in months:
        ratings = [v["rating"] for v in reviews if review_month(v) == month]
        avg = average(ratings)
        rating_by_month.append({"month": month, "average_rating": None if avg is None else round2(avg), "reviews": len(ratings)})
    first_view = store.db().events.find_one({"topic": "property.viewed"}, sort=[("ts", 1)])
    return {
        "host_id": host_id,
        "days": days,
        "funnel": funnel,
        "occupancy_rate": round2(occupancy),
        "average_nightly_price": round(average([number(p["nightly_price"]) for p in active]) or 0),
        "average_response_minutes": number(host["response_time"]),
        "response_rate": number(host["response_rate"]),
        "revenue_by_month": [{"month": m, "revenue": number(sum(r["total"] for r in paid if r["check_in"].isoformat()[:7] == m))} for m in months],
        "cancellations_by_month": [
            {"month": m, "cancellations": sum(1 for r in theirs if r["status"] in ("cancelled", "declined") and local_day(r["booking_datetime"]).isoformat()[:7] == m)}
            for m in months
        ],
        "rating_by_month": rating_by_month,
        "sources": {
            # A6a: real page views only, counted since the first one this service received.
            "funnel": computed("Views: property.viewed events" + (f" since {first_view['timestamp'][:10]}" if first_view else " (none yet)") + "; saves, requests and approvals from the database"),
            "bookings": computed("From reservations"),
            "reviews": computed("From reviews of your listings"),
            "response": computed("From your host profile"),
        },
    }


# ------------------------------------------------------------------ Platform
def _buckets(days: int) -> list[tuple[date, date]]:
    """One point per day (every 3 days for 90 days), oldest first: (first day, last day) of each."""
    step = 1 if days <= 30 else 3
    points = math.ceil(days / step)
    today = today_local()
    out = []
    for i in range(points):
        end = today - timedelta(days=(points - 1 - i) * step)
        out.append((end - timedelta(days=step - 1), end))
    return out


def workflow_latency(days: int) -> tuple[list[dict[str, Any]], list[str]]:
    """The measured end-to-end times (avg and p95, ms) and the names of rows that have no sample yet."""
    d = store.db()
    start = cutoff(days)
    rows: list[tuple[str, list[float]]] = []

    # 1. Property search: measured by the search page, sent in search.performed (A2a).
    searches = [e["payload"].get("latency_ms") for e in d.events.find({"topic": "search.performed", "ts": {"$gte": start}}, {"payload": 1})]
    rows.append(("Property search", [max(float(x), 0) for x in searches if isinstance(x, (int, float))]))

    # 2. Booking request -> stored: the API's booking.requested message -> the worker's journey step for it.
    booking: list[float] = []
    for e in d.events.find({"topic": "booking.requested", "ts": {"$gte": start}}, {"trace_id": 1, "ts": 1}):
        held = d.trace_steps.find_one({"trace_id": e["trace_id"], "service": "booking-worker", "event_type": "booking.requested"})
        if held:
            booking.append(max((held["ts"] - e["ts"]).total_seconds() * 1000, 0))
    rows.append(("Booking request → stored", booking))

    # 3. AI request -> verdict: the task's creation -> the chair's result.published (from the debate record).
    ai = [s["verdict_ms"] for s in debate_summaries(tasks_since(days)) if s["verdict_ms"] is not None]
    rows.append(("AI request → verdict", [max(x, 0) for x in ai]))

    # 4. Dates taken -> other viewers' pages: measured by the property page, sent in availability.notified (spec 13.4).
    pushes = [e["payload"].get("latency_ms") for e in d.events.find({"topic": "availability.notified", "ts": {"$gte": start}}, {"payload": 1})]
    rows.append(("Dates taken → other viewers’ pages", [max(float(x), 0) for x in pushes if isinstance(x, (int, float))]))

    out, empty = [], []
    for name, values in rows:
        if values:
            out.append({"workflow": name, "avg_ms": round(average(values) or 0), "p95_ms": round(p95(values))})
        else:
            out.append({"workflow": name, "avg_ms": 0, "p95_ms": 0})
            empty.append(name)
    return out, empty


def platform_dashboard(days: int, trace_id: str | None) -> dict[str, Any]:
    d = store.db()
    start = cutoff(days)
    buckets = _buckets(days)

    # Consumer lag (A7a): the highest sample per group in each bucket.
    samples = list(d.consumer_lag.find({"ts": {"$gte": start}}, {"group": 1, "lag": 1, "ts": 1}))
    seen = {s["group"] for s in samples}
    groups = [g for g in PREFERRED_GROUPS if g in seen]
    groups += sorted(seen - set(groups), key=lambda g: -max(s["lag"] for s in samples if s["group"] == g))
    groups = groups[:4]
    consumer_lag = []
    for first, last in buckets:
        row: dict[str, Any] = {"time": last.isoformat()}
        for g in groups:
            lags = [s["lag"] for s in samples if s["group"] == g and first <= local_day(s["ts"]) <= last]
            row[g] = max(lags) if lags else 0
        consumer_lag.append(row)

    # Throughput: the busiest minute of each bucket, as events per second.
    per_minute: dict[str, int] = {}
    for e in d.events.find({"ts": {"$gte": start}}, {"ts": 1}):
        key = e["ts"].strftime("%Y-%m-%d %H:%M")
        per_minute[key] = per_minute.get(key, 0) + 1
    throughput = []
    for first, last in buckets:
        busiest = max((n for key, n in per_minute.items() if first <= local_day(datetime.strptime(key, "%Y-%m-%d %H:%M")) <= last), default=0)
        throughput.append({"time": last.isoformat(), "events_per_sec": round(busiest / 60, 3)})

    # Events per topic (for one journey: its steps per event type).
    trace = journeys.find_trace(trace_id) if trace_id else None
    if trace:
        counts: dict[str, int] = {}
        for step in trace["steps"]:
            counts[step["event_type"]] = counts.get(step["event_type"], 0) + 1
    else:
        counts = {}
        for e in d.events.find({"ts": {"$gte": start}}, {"topic": 1}):
            counts[e["topic"]] = counts.get(e["topic"], 0) + 1
        steps_count = d.trace_steps.count_documents({"ts": {"$gte": start}})
        if steps_count:
            counts["trace.steps"] = steps_count
        dead_count = d.dead_letters.count_documents({"ts": {"$gte": start}, "consumer_group": {"$ne": "events-ingest"}})
        if dead_count:
            counts["dead.letter"] = dead_count
    events_by_topic = sorted(({"topic": t, "count": n} for t, n in counts.items()), key=lambda x: (-x["count"], x["topic"]))

    # Errors and retries per service (A4a): journey steps that were not "ok".
    per_service: dict[str, dict[str, int]] = {}
    for s in d.trace_steps.find({"ts": {"$gte": start}}, {"service": 1, "status": 1}):
        row = per_service.setdefault(s["service"], {"errors": 0, "retries": 0})
        if s["status"] == "retried":
            row["retries"] += 1
        elif s["status"] in ("failed", "timed_out", "dead_lettered"):
            row["errors"] += 1
    errors_retries = [{"service": name, **row} for name, row in sorted(per_service.items())]

    dead = list(d.dead_letters.find({"ts": {"$gte": start}}).sort("ts", -1).limit(50))
    dead_letters = [{"topic": x["topic"], "reason": x["reason"], "trace_id": x["trace_id"], "timestamp": x["timestamp"]} for x in dead]
    rejected = d.dead_letters.count_documents({"ts": {"$gte": start}, "reason": {"$regex": "^Rejected envelope"}})
    latency, empty = workflow_latency(days)

    first_event = d.events.find_one({}, sort=[("ts", 1)])
    first_lag = d.consumer_lag.find_one({}, sort=[("ts", 1)])
    return {
        "days": days,
        "trace_id": trace["trace_id"] if trace else None,
        "events_by_topic": events_by_topic,
        "consumer_lag": consumer_lag,
        "consumer_groups": groups,
        "throughput": throughput,
        "errors_retries": errors_retries,
        "dead_letters": dead_letters,
        "rejected_envelopes": rejected,
        "workflow_latency": latency,
        "sources": {
            "events": computed("Steps of this journey") if trace else computed(
                "Kafka messages this service consumed" + (f" since {first_event['timestamp'][:10]}" if first_event else " (none yet)")
            ),
            "kafka": computed("Lag sampled every minute" + (f" since {first_lag['timestamp'][:10]}" if first_lag else " (no sample yet)") + "; throughput = busiest minute per day, from consumed messages"),
            "errors": computed("Journey steps with status retried, failed, timed out or dead-lettered"),
            "dead_letters": computed("The dead.letter topic and envelopes rejected by /events/ingest"),
            "latency": computed("Measured end to end" + (f"; no samples yet for {', '.join(empty)}" if empty else "")),
        },
    }


# ------------------------------------------------------------------ AI
def timeline_of(task: dict[str, Any]) -> dict[str, Any]:
    start = store.to_ts(task["created_datetime"])
    points = []
    for e in store.db().ai_events.find({"task_id": task["task_id"]}).sort("seq", 1):
        if e["event_type"] in HIDDEN_TIMELINE_EVENTS:
            continue
        payload = e.get("payload") or {}
        # Timeouts and rejected outputs are reported by the harness but belong to an agent.
        agent = payload.get("agent", "harness") if e["actor_id"] == "harness" else e["actor_id"]
        points.append({"agent": agent, "event_type": e["event_type"], "offset_ms": round((store.to_ts(e["timestamp"]) - start).total_seconds() * 1000), "round": payload.get("round")})
    return {"trace_id": task["trace_id"], "task_id": task["task_id"], "request_text": task["request_text"], "points": points}


def ai_dashboard(days: int, trace_id: str | None) -> dict[str, Any]:
    d = store.db()
    traced = list(d.ai_tasks.find({"trace_id": trace_id})) if trace_id else []
    tasks = traced or tasks_since(days)
    debates = debate_summaries(tasks)
    latest = traced[0] if traced else (tasks[-1] if tasks else None)

    votes = {"keep": 0, "switch": 0, "abstain": 0, "timeout": 0}
    for debate in debates:
        for key in votes:
            votes[key] += debate["votes"][key]
    results = list(d.evaluation_results.find({}, {"_id": 0}))
    order = {row["configuration"]: i for i, row in enumerate(SAMPLE_EVALUATION)}
    evaluation = sorted(
        ({"configuration": r["configuration"], "precision_at_10": r["precision_at_10"], "recall_at_10": r["recall_at_10"], "mean_rank": r["mean_rank"]} for r in results),
        key=lambda r: order.get(r["configuration"], 99),
    ) if results else SAMPLE_EVALUATION
    return {
        "days": days,
        "trace_id": trace_id if traced else None,
        "debates": len(debates),
        "timeline": timeline_of(latest) if latest else None,
        # With three agents the score is 0, 1/3 or 2/3, so score x 3 (rounded) picks the bucket.
        "disagreement_histogram": [{"bucket": b, "debates": sum(1 for x in debates if round(x["disagreement"] * 3) == i)} for i, b in enumerate(["0", "0.33", "0.67"])],
        "average_challenges": round2(average([x["challenges"] for x in debates]) or 0),
        "dissent_rate": round2(0 if not debates else sum(1 for x in debates if x["dissent"]) / len(debates)),
        "votes": [{"vote": k, "count": v} for k, v in votes.items()],
        "evaluation": evaluation,
        "approvals": approvals_of(debates),
        "sources": {
            "debates": computed("This debate only" if traced else f"The {len(debates)} AI debate(s) in the range"),
            "evaluation": computed("50-request benchmark results") if results else sample("50-request benchmark results (sample until the evaluation run)"),
            "approvals": computed("Guests’ approve / edit / reject decisions"),
        },
    }


# ------------------------------------------------------------------ spec endpoints (section 6)
def top_properties(limit: int) -> list[dict[str, Any]]:
    with get_db().connection() as conn:
        rows = fetch_all(
            conn,
            "SELECT p.property_id, p.title, p.city, "
            "COUNT(r.reservation_id) AS bookings, COALESCE(SUM(r.total), 0) AS revenue "
            "FROM properties p LEFT JOIN reservations r ON r.property_id = p.property_id AND r.status IN ('approved','completed') "
            "GROUP BY p.property_id, p.title, p.city ORDER BY bookings DESC, revenue DESC, p.property_id LIMIT %s",
            (limit,),
        )
    return [{"property_id": r["property_id"], "title": r["title"], "city": r["city"], "bookings": int(r["bookings"]), "revenue": number(r["revenue"])} for r in rows]


def funnel(host_id: str | None, days: int) -> list[dict[str, Any]]:
    with get_db().connection() as conn:
        hosts = [host_id] if host_id else [h["host_id"] for h in fetch_all(conn, "SELECT host_id FROM hosts ORDER BY host_id")]
    totals = {"views": 0, "saves": 0, "requests": 0, "approved": 0}
    for h in hosts:
        for step in host_dashboard(h, days)["funnel"]:
            totals[step["step"]] += step["count"]
    return [{"step": k, "count": v} for k, v in totals.items()]


def geo() -> list[dict[str, Any]]:
    with get_db().connection() as conn:
        rows = fetch_all(
            conn,
            "SELECT p.city, COUNT(DISTINCT p.property_id) AS listings, COUNT(r.reservation_id) AS bookings "
            "FROM properties p LEFT JOIN reservations r ON r.property_id = p.property_id AND r.status IN ('approved','completed') "
            "GROUP BY p.city ORDER BY p.city",
        )
    return [{"city": r["city"], "listings": int(r["listings"]), "bookings": int(r["bookings"])} for r in rows]
