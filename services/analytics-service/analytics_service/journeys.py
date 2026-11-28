"""Journeys: everything that happened under one trace_id (spec 8, "filter by trace_id"), for
GET /analytics/traces and GET /analytics/traces/{trace_id}.

A BOOKING journey merges, in time order:
  - the reservation's status history (Tanya's MySQL table reservation_status_history: who changed
    the status, when; seed reservations have one "seed data" row),
  - every Kafka message that carried the reservation's trace_id (booking.*, availability.*), and
  - the journey steps services published for it on `trace.steps` (the worker's hold, with its latency).
An AI journey is the debate's own event record (Himja's ai_events), like the mock.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from xenia_shared.db import fetch_all, fetch_one, get_db
from xenia_shared.timeutil import iso_millis

from . import store

BOOKING_SOURCE = {"kind": "computed", "note": "Status history, Kafka messages and journey steps for this trace_id"}
AI_SOURCE = {"kind": "computed", "note": "The debate’s own stream events"}


def _iso(moment: datetime) -> str:
    return iso_millis(moment)


def _service_of(actor: str) -> str:
    """Who made a status change, as a service name."""
    if actor in ("booking-worker", "seed"):
        return "booking-worker" if actor == "booking-worker" else "seed data"
    if actor == "booking-job":
        return "booking-service (daily job)"
    return "booking-service"


def booking_steps(reservation: dict[str, Any], history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    trace_id = reservation["trace_id"]
    steps: list[tuple[datetime, dict[str, Any]]] = []
    for h in history:
        change = f"status → {h['new_status']}" if h["old_status"] is None else f"status {h['old_status']} → {h['new_status']}"
        failed = h["new_status"] == "failed"
        steps.append((h["changed_at"], {
            "trace_id": trace_id, "event_type": change, "service": _service_of(h["actor_id"]), "timestamp": _iso(h["changed_at"]),
            "latency_ms": 0, "status": "failed" if failed else "ok", "error": h["note"] if failed else None,
        }))
    d = store.db()
    for e in d.events.find({"trace_id": trace_id}):
        steps.append((e["ts"], {
            "trace_id": trace_id, "event_type": e["topic"], "service": "kafka", "timestamp": e["timestamp"],
            "latency_ms": 0, "status": "ok", "error": None,
        }))
    for s in d.trace_steps.find({"trace_id": trace_id}):
        steps.append((s["ts"], {
            "trace_id": trace_id, "event_type": f"{s['event_type']} ({s['service']})", "service": s["service"], "timestamp": s["timestamp"],
            "latency_ms": s["latency_ms"], "status": s["status"], "error": s["error"],
        }))
    steps.sort(key=lambda pair: pair[0])
    return [step for _, step in steps]


def ai_steps(task: dict[str, Any]) -> list[dict[str, Any]]:
    previous = store.to_ts(task["created_datetime"])
    steps = []
    for e in store.db().ai_events.find({"task_id": task["task_id"]}).sort("seq", 1):
        moment = store.to_ts(e["timestamp"])
        payload = e.get("payload") or {}
        kind = e["event_type"]
        status = "retried" if kind == "agent.output_rejected" else "timed_out" if kind == "agent.timed_out" else "ok"
        steps.append({
            "trace_id": e["trace_id"], "event_type": kind,
            "service": "ai-service (harness)" if e["actor_id"] == "harness" else f"ai-service ({e['actor_id']})",
            "timestamp": e["timestamp"], "latency_ms": max(round((moment - previous).total_seconds() * 1000), 0),
            "status": status, "error": payload.get("reason") if status != "ok" else None,
        })
        previous = moment
    return steps


def summarize(kind: str, entity_id: str, trace_id: str, title: str, started: str, steps: list[dict[str, Any]]) -> dict[str, Any]:
    total = 0
    if steps:
        total = max(round((store.to_ts(steps[-1]["timestamp"]) - store.to_ts(started)).total_seconds() * 1000), 0)
    return {
        "trace_id": trace_id, "kind": kind, "entity_id": entity_id, "title": title, "started": started,
        "total_ms": total, "step_count": len(steps), "has_problem": any(s["status"] != "ok" for s in steps),
    }


def _ai_title(task: dict[str, Any]) -> str:
    return f"AI debate {task['task_id']} · “{task['request_text'][:40]}…”"


def _booking(conn, reservation: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    history = fetch_all(conn, "SELECT old_status, new_status, actor_id, note, changed_at FROM reservation_status_history WHERE reservation_id = %s ORDER BY history_id", (reservation["reservation_id"],))
    steps = booking_steps(reservation, history)
    title = f"Booking {reservation['reservation_id']} · {reservation['title']}"
    return summarize("booking", reservation["reservation_id"], reservation["trace_id"], title, _iso(reservation["booking_datetime"]), steps), steps


RESERVATION_SQL = (
    "SELECT r.reservation_id, r.trace_id, r.booking_datetime, COALESCE(p.title, r.property_id) AS title "
    "FROM reservations r LEFT JOIN properties p ON p.property_id = r.property_id "
)


def recent_traces(limit: int) -> list[dict[str, Any]]:
    """Newest first: AI debates and bookings together."""
    with get_db().connection() as conn:
        bookings = [_booking(conn, r)[0] for r in fetch_all(conn, RESERVATION_SQL + "ORDER BY r.booking_datetime DESC, r.reservation_id DESC LIMIT %s", (limit,))]
    tasks = list(store.db().ai_tasks.find({}).sort("created_datetime", -1).limit(limit))
    ai = [summarize("ai", t["task_id"], t["trace_id"], _ai_title(t), t["created_datetime"], ai_steps(t)) for t in tasks]
    both = sorted(bookings + ai, key=lambda s: store.to_ts(s["started"]), reverse=True)
    return both[:limit]


def find_trace(trace_id: str) -> dict[str, Any] | None:
    task = store.db().ai_tasks.find_one({"trace_id": trace_id})
    if task is not None:
        steps = ai_steps(task)
        return {**summarize("ai", task["task_id"], task["trace_id"], _ai_title(task), task["created_datetime"], steps), "steps": steps, "source": AI_SOURCE}
    with get_db().connection() as conn:
        reservation = fetch_one(conn, RESERVATION_SQL + "WHERE r.trace_id = %s", (trace_id,))
        if reservation is None:
            return None
        summary, steps = _booking(conn, reservation)
    return {**summary, "steps": steps, "source": BOOKING_SOURCE}
