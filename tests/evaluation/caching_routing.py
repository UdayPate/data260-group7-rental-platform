"""Semantic caching and model routing numbers (slide 6, handoff step 6).

    python tests/evaluation/caching_routing.py              # offline: routing split, cache hits, calls avoided, cost
    python tests/evaluation/caching_routing.py --send       # live: send the same workload to the running AI service
    python tests/evaluation/caching_routing.py --live       # live: read model_calls / semantic_cache_stats from MongoDB

OFFLINE (no Docker, no model key): runs the AI service's own routing rule (llm.route), request embedding and semantic
cache (llm.embed / cache_lookup / cache_store, with an in-memory store) over a fixed 175-request workload, exactly as
parser_agent.parse does when a model is available. Everything that does not need a model is measured here: which tier
each request is routed to, cache hits, wrong reuse, and model calls avoided. Cost uses the service's own price table
(llm.COST_PER_1K: frontier = 10x small) and token counts estimated from the prompt length (4 characters per token, 80
output tokens); latency and answer quality need a real model, so they come from --live.

LIVE (needs ANTHROPIC_API_KEY in the stack; about 175 parse calls, mostly to the small model): --send posts the workload
as guest Alex Chen; --live summarises the logs. Run --send once with SEMANTIC_CACHE=on and once with it off
(tests/performance/configs/semantic-cache-off.yml) and compare.
"""
from __future__ import annotations

import json
import random
import re
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import offline  # noqa: E402
from offline import FAKE_MONGO, load_pool, requests  # noqa: E402

from ai_service import llm, parser_agent, scoring  # noqa: E402

OUT = HERE / "results" / "caching_routing.json"
SEED = 260

FREE_FORM = [  # vague, realistic requests the rules only partly read: these are what the frontier model is for
    "Something cozy in San Jose next weekend for my parents, they need parking",
    "Looking for a quiet place near Mountain View in March, just me, not too pricey",
    "We're a family of five visiting Sunnyvale this summer, want a house with a yard and kitchen",
    "Need a work-friendly spot in Santa Clara next week with fast wifi",
    "Cheap room in Campbell for a student this coming weekend",
    "My partner and I want something romantic in Los Gatos for our anniversary in June",
    "Business trip to Sunnyvale, arriving tomorrow, staying 3 nights, need a desk",
    "Somewhere with a pool for the kids in San Jose during spring break",
    "A month-long stay near downtown San Jose starting in April, need laundry",
    "Two friends looking for a budget apartment in Mountain View next month",
    "Pet friendly place in Campbell for the holidays",
    "Can you find me a highly rated condo in Santa Clara for a conference in October",
    "Family reunion in San Jose this July, 8 people, big house",
    "Accessible ground floor place in Sunnyvale for my grandmother next week",
    "Something walkable to restaurants in Mountain View this weekend",
    "I need a place for 2 weeks in Campbell in February with a kitchen",
    "Weekend getaway in Santa Clara, nothing fancy, free parking",
    "Quiet studio in San Jose for a few nights next month, I work from home",
    "Place for a small team offsite in Sunnyvale in May, 4 people, big table",
    "Last minute stay in Mountain View tonight for one",
    "Visiting SJSU for orientation in August, cheap and safe",
    "Looking for an EV charger and wifi in Santa Clara over Thanksgiving",
    "We want a townhouse in Campbell around New Year for 5",
    "Long weekend in San Jose in September with a hot tub",
    "Somewhere near Google in Mountain View for a 10 day internship visit in June",
]


def paraphrase(text: str, rng: random.Random) -> str:
    """Same meaning, different surface: words the parser treats alike, amenity order, filler, case and punctuation."""
    t = text
    t = re.sub(r"\bunder \$", rng.choice(["under $", "max $", "up to $", "below $"]), t)
    t = re.sub(r"\bfor (\d+)\b(?! (guests|people|adults))", lambda m: f"for {m.group(1)} {rng.choice(['guests', 'people'])}" if m.group(1) != "1" else m.group(0), t)
    head, _, tail = t.partition(", ")
    parts = tail.split(", ")
    amen = [p for p in parts if not re.search(r"\$|rating", p)]
    rest = [p for p in parts if p not in amen]
    rng.shuffle(amen)
    t = head + (", " + ", ".join(rest + amen) if parts and tail else "")
    t = rng.choice(["", "Hi, ", "Please find ", "Looking for: "]) + t + rng.choice(["", ".", " please", " thanks"])
    return t.lower() if rng.random() < 0.3 else t


def near_miss(text: str, rng: random.Random, cities: list[str]) -> str:
    """One number or the city changed: a correct cache must NOT reuse the original."""
    if rng.random() < 0.5 and re.search(r"\$\d+", text):
        return re.sub(r"\$(\d+)", lambda m: f"${int(m.group(1)) + rng.choice([-40, -20, 20, 40])}", text, count=1)
    city = next(c for c in cities if c in text)
    return text.replace(city, rng.choice([c for c in cities if c != city]))


def workload() -> list[dict]:
    rng = random.Random(SEED)
    base = requests()
    cities = load_pool().cities()
    items = [{"kind": "original", "text": r["text"]} for r in base]
    items += [{"kind": "paraphrase", "text": paraphrase(r["text"], rng)} for r in base]
    items += [{"kind": "repeat", "text": r["text"]} for r in rng.sample(base, 25)]
    items += [{"kind": "near_miss", "text": near_miss(r["text"], rng, cities)} for r in rng.sample(base, 25)]
    items += [{"kind": "free_form", "text": t} for t in FREE_FORM]
    first, later = items[:50], items[50:]
    rng.shuffle(later)  # originals first, then the rest arrive mixed, as returning guests would
    return first + later


def tokens_in(text: str) -> int:
    prompt = parser_agent.PROMPT.format(today="2026-11-28", amenities=json.dumps(scoring.AMENITIES), types=json.dumps(scoring.PROPERTY_TYPES), text=text)
    return round((len(prompt) + len("You turn travel requests into JSON.")) / 4)


OUT_TOKENS = 80


def cost(tier: str, text: str) -> float:
    return (tokens_in(text) + OUT_TOKENS) / 1000 * llm.COST_PER_1K[tier]


def simulate(cache_on: bool) -> dict:
    FAKE_MONGO.reset()
    llm.cache_enabled = lambda: cache_on  # the service reads SEMANTIC_CACHE through this function
    cities = load_pool().cities()
    rows = []
    for i, item in enumerate(workload()):
        req = scoring.parse_request(item["text"], cities)
        tier = llm.route(item["text"], parser_agent._rules_found(req))
        guard = parser_agent._guard(req)
        trace = f"t{i}"
        fields = llm.cache_lookup(trace, item["text"], guard)
        hit = fields is not None
        reused = None
        if hit:
            stats = FAKE_MONGO.semantic_cache_stats.rows[-1]
            best = max(FAKE_MONGO.semantic_cache.find({"guard": guard}), key=lambda e: llm.cosine(llm.embed(item["text"]), e["embedding"]))
            reused = best["fields"]["_source"]
        else:
            llm.cache_store(item["text"], guard, {"_source": item["text"]})
        wrong = False
        if hit:
            a, b = scoring.parse_request(item["text"], cities), scoring.parse_request(reused, cities)
            keys = ("location", "guest_count", "max_nightly_price", "min_rating", "property_types")
            wrong = any(a[k] != b[k] for k in keys) or sorted(a["amenities"]) != sorted(b["amenities"])
        rows.append({"kind": item["kind"], "tier": tier, "hit": hit, "wrong_reuse": wrong, "model_call": not hit,
                     "cost": 0.0 if hit else cost(tier, item["text"]), "frontier_cost": cost("frontier", item["text"])})
    llm.cache_enabled = lambda: True
    return {"rows": rows}


def summarise(rows: list[dict]) -> dict:
    n = len(rows)
    calls = [r for r in rows if r["model_call"]]
    hits = [r for r in rows if r["hit"]]
    by_kind = {k: {"requests": sum(r["kind"] == k for r in rows), "hits": sum(r["hit"] and r["kind"] == k for r in rows),
                   "wrong_reuse": sum(r["wrong_reuse"] and r["kind"] == k for r in rows)} for k in ("original", "paraphrase", "repeat", "near_miss", "free_form")}
    tiers_all = Counter(r["tier"] for r in rows)
    tiers_calls = Counter(r["tier"] for r in calls)
    by_kind_tier = {k: dict(Counter(r["tier"] for r in rows if r["kind"] == k)) for k in by_kind}
    return {
        "requests": n, "cache_hits": len(hits), "hit_rate": round(len(hits) / n, 3),
        "wrong_reuse": sum(r["wrong_reuse"] for r in rows), "model_calls": len(calls),
        "routing_all_requests": dict(tiers_all), "routing_model_calls": dict(tiers_calls), "routing_by_kind": by_kind_tier,
        "by_kind": by_kind,
        "cost_units": round(sum(r["cost"] for r in rows), 5),
    }


def threshold_sweep() -> list[dict]:
    """Hits and wrong reuse at other similarity thresholds (the service reads SEMANTIC_CACHE_THRESHOLD, default 0.95)."""
    import os
    out = []
    for t in (0.95, 0.9, 0.85, 0.8, 0.75, 0.7):
        os.environ["SEMANTIC_CACHE_THRESHOLD"] = str(t)
        s = summarise(simulate(True)["rows"])
        out.append({"threshold": t, "hits": s["cache_hits"], "paraphrase_hits": s["by_kind"]["paraphrase"]["hits"],
                    "near_miss_hits": s["by_kind"]["near_miss"]["hits"], "wrong_reuse": s["wrong_reuse"], "model_calls": s["model_calls"]})
    os.environ.pop("SEMANTIC_CACHE_THRESHOLD", None)
    return out


def offline_report() -> dict:
    off, on = simulate(False), simulate(True)
    s_off, s_on = summarise(off["rows"]), summarise(on["rows"])
    all_frontier = sum(r["frontier_cost"] for r in off["rows"])
    out = {
        "workload": {"requests": s_off["requests"], "seed": SEED, "mix": {k: v["requests"] for k, v in s_off["by_kind"].items()}},
        "cache_off": s_off, "cache_on": s_on,
        "cost": {
            "all_frontier_no_cache": round(all_frontier, 5),
            "routed_no_cache": s_off["cost_units"],
            "routed_with_cache": s_on["cost_units"],
            "saving_routing_pct": round(100 * (1 - s_off["cost_units"] / all_frontier), 1),
            "saving_routing_and_cache_pct": round(100 * (1 - s_on["cost_units"] / all_frontier), 1),
            "model_call_reduction_pct": round(100 * (1 - s_on["model_calls"] / s_off["model_calls"]), 1),
            "assumptions": "tokens = prompt characters / 4 + 80 output tokens; units from llm.COST_PER_1K (small 0.001, frontier 0.01 per 1K tokens)",
        },
        "threshold_sweep": threshold_sweep(),
    }
    OUT.write_text(json.dumps(out, indent=1))
    return out


# ------------------------------------------------------------------ live (needs the stack with a model key)
def send() -> None:
    import urllib.request
    def http(method, url, body=None, token=None):
        req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, method=method,
                                     headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or b"{}")
    login = http("POST", "http://localhost:8001/auth/login", {"email": "alex.chen@example.com", "password": "demo1234"})
    token, gid = login["token"], login["user"]["id"]
    for i, item in enumerate(workload()):
        t = http("POST", "http://localhost:8007/ai/requests", {"guest_id": gid, "request_text": item["text"]}, token)
        print(f"{i:3} {item['kind']:10} {t['task_id']}")
        time.sleep(0.3)


def live() -> None:
    from pymongo import MongoClient
    import os
    db = MongoClient(os.environ.get("MONGO_URL", "mongodb://localhost:27017"))[os.environ.get("MONGO_DATABASE", "xenia")]
    calls = list(db.model_calls.find({"purpose": "parse"}))
    stats = list(db.semantic_cache_stats.find())
    real = [c for c in calls if c["tier"] != "rules-only"]
    if not real:
        sys.exit("Only rules-only calls are logged: the stack has no ANTHROPIC_API_KEY, so there is nothing live to measure.")
    def lat(xs):
        xs = sorted(x["latency_ms"] for x in xs)
        return {"n": len(xs), "mean_ms": round(sum(xs) / len(xs), 1), "p95_ms": xs[int(0.95 * (len(xs) - 1))]} if xs else None
    print(json.dumps({
        "calls_by_tier": dict(Counter(c["tier"] for c in real)),
        "cached_calls": sum(c["cached"] for c in real), "errors": sum(not c["ok"] for c in real),
        "latency_model_call": {t: lat([c for c in real if c["tier"] == t and not c["cached"]]) for t in ("small", "frontier")},
        "latency_cache_hit": lat([c for c in real if c["cached"]]),
        "cache_hit_rate": round(sum(s["hit"] for s in stats) / len(stats), 3) if stats else None,
        "cost_estimate_units": round(sum(c["cost_estimate"] for c in real), 5),
    }, indent=1))


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg == "--send":
        send()
    elif arg == "--live":
        live()
    else:
        print(json.dumps(offline_report(), indent=1))
