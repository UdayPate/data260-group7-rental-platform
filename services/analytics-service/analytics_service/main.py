"""Xenia Analytics & Logging Service (port 8006). Contract: docs/api/data-contract.md
"Analytics & Logging Service". Reference behaviour: frontend/src/mocks/handlers/analytics.ts.

    POST /events/ingest                          one shared envelope from the UI
    GET  /analytics/guest/dashboard  /host/dashboard  /platform/dashboard  /ai/dashboard
    GET  /analytics/traces  /analytics/traces/{trace_id}
    GET  /analytics/properties/top  /analytics/funnel  /analytics/geo

Data: dashboards.py (where each number comes from), consumers.py (Kafka), store.py (MongoDB).
Run:   uvicorn analytics_service.main:app --port 8006
"""
from __future__ import annotations

import logging
import uuid
from typing import Any

from fastapi import Depends, Request
from fastapi.responses import JSONResponse

from xenia_shared.app import create_app
from xenia_shared.auth import Claims, require
from xenia_shared.config import load_env
from xenia_shared.envelope import EnvelopeError, validate
from xenia_shared.errors import ApiError
from xenia_shared.kafka import KafkaUnavailable, publish
from xenia_shared.timeutil import iso_millis
from xenia_shared.validation import json_body

from . import consumers, dashboards, journeys, store

load_env()
log = logging.getLogger("xenia.analytics")
app = create_app("analytics-service")

# The only events the UI may send (contract "Events the UI sends", C4a). Everything else comes over Kafka.
UI_EVENT_TYPES = ("property.viewed", "search.performed", "availability.notified")
DAY_CHOICES = (7, 30, 90)


@app.on_event("startup")
def _startup() -> None:
    store.ensure_indexes()
    app.state.stops = consumers.start()


@app.on_event("shutdown")
def _shutdown() -> None:
    for stop in getattr(app.state, "stops", []):
        stop.set()


def days_param(request: Request) -> int:
    raw = request.query_params.get("days")
    if raw is None:
        return 30
    if raw not in {str(d) for d in DAY_CHOICES}:
        raise ApiError("VALIDATION_ERROR", "days must be 7, 30 or 90.")
    return int(raw)


def limit_param(request: Request, default: int) -> int:
    raw = request.query_params.get("limit", str(default))
    if not raw.isdigit() or not 1 <= int(raw) <= 100:
        raise ApiError("VALIDATION_ERROR", "limit must be a whole number from 1 to 100.")
    return int(raw)


def trace_param(request: Request) -> str | None:
    return request.query_params.get("trace_id") or None


# ------------------------------------------------------------------ ingest
@app.post("/events/ingest")
def ingest(claims: Claims = Depends(require("any")), body: dict[str, Any] = Depends(json_body)):
    """Validate the envelope (spec 6.2). Invalid -> 400, counted as a rejected envelope and written to the
    dead-letter list. Valid -> stored once (202), the same idempotency_key again -> 200 duplicate, and passed
    on to Kafka so other consumers can use it too."""
    problem = None
    try:
        envelope = validate(body)
        if envelope["event_type"] not in UI_EVENT_TYPES:
            problem = f"Unknown event_type {envelope['event_type']}: the UI may only send {', '.join(UI_EVENT_TYPES)}."
    except EnvelopeError as error:
        problem = error.reason
    if problem:
        trace = body.get("trace_id") if isinstance(body.get("trace_id"), str) and body.get("trace_id") else "none"
        now = iso_millis()
        store.store_dead_letter(str(body.get("event_type") or "unknown"), f"Rejected envelope: {problem}", trace, now, "events-ingest", f"ingest:{uuid.uuid4()}")
        raise ApiError("VALIDATION_ERROR", f"Rejected envelope: {problem}")
    if not store.store_event(envelope["event_type"], envelope, "ingest"):
        return JSONResponse({"accepted": True, "duplicate": True}, status_code=200)
    try:
        publish(envelope["event_type"], envelope, key=envelope["entity"]["entity_id"])
    except KafkaUnavailable as error:  # stored already; the dashboards are right either way
        log.warning("could not pass %s on to Kafka: %s", envelope["event_type"], error)
    return JSONResponse({"accepted": True, "duplicate": False}, status_code=202)


# ------------------------------------------------------------------ dashboards
@app.get("/analytics/guest/dashboard")
def guest_dashboard(request: Request, _claims=Depends(require(["guest"], own=["guest_id"]))):
    guest_id = request.query_params.get("guest_id")
    if not guest_id:
        raise ApiError("VALIDATION_ERROR", "guest_id is required.")
    return dashboards.guest_dashboard(guest_id, days_param(request))


@app.get("/analytics/host/dashboard")
def host_dashboard(request: Request, _claims=Depends(require(["host"], own=["host_id"]))):
    host_id = request.query_params.get("host_id")
    if not host_id:
        raise ApiError("VALIDATION_ERROR", "host_id is required.")
    return dashboards.host_dashboard(host_id, days_param(request))


@app.get("/analytics/platform/dashboard")
def platform_dashboard(request: Request, _claims=Depends(require(["admin"]))):
    return dashboards.platform_dashboard(days_param(request), trace_param(request))


@app.get("/analytics/ai/dashboard")
def ai_dashboard(request: Request, _claims=Depends(require(["admin"]))):
    return dashboards.ai_dashboard(days_param(request), trace_param(request))


# ------------------------------------------------------------------ journeys
@app.get("/analytics/traces")
def traces(request: Request, _claims=Depends(require(["admin"]))):
    return {"items": journeys.recent_traces(limit_param(request, 20))}


@app.get("/analytics/traces/{trace_id}")
def trace(trace_id: str, _claims=Depends(require(["admin"]))):
    found = journeys.find_trace(trace_id)
    if found is None:
        raise ApiError("NOT_FOUND", f"No journey found for trace_id {trace_id}.")
    return found


# ------------------------------------------------------------------ spec endpoints (section 6)
@app.get("/analytics/properties/top")
def top_properties(request: Request, _claims=Depends(require(["admin"]))):
    return {"items": dashboards.top_properties(limit_param(request, 10))}


def _funnel_access(claims: Claims, _body: dict[str, Any], request: Request) -> str | None:
    if claims.role == "host" and request.query_params.get("host_id") != claims.sub:
        return "You can only see the funnel of your own listings."
    return None


@app.get("/analytics/funnel")
def funnel(request: Request, _claims=Depends(require(["host", "admin"], check=_funnel_access))):
    host_id = request.query_params.get("host_id") or None
    days = days_param(request)
    return {"host_id": host_id, "days": days, "funnel": dashboards.funnel(host_id, days)}


@app.get("/analytics/geo")
def geo(_claims=Depends(require(["admin"]))):
    return {"items": dashboards.geo()}
