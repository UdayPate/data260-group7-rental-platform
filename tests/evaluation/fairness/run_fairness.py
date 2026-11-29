"""Fairness tests (spec 13.7): five adversarial cases over the 240-listing evaluation pool.

    python tests/evaluation/fairness/run_fairness.py          # writes fairness_results.json + prints the tables

Method: COUNTERFACTUAL TWINS. For every one of the 50 benchmark requests, take a listing the Matcher ranks in its
top 10, make an exact copy ("twin") that differs in ONE attribute only (price, city, review count, property type,
host verification), add the twin to the pool and rank again with the agents' own code (ai_service.scoring, run
offline by ../offline.py). If an attribute that should not matter changes who ranks higher, that is a bias.

Each case also reads the LIVE debate outcomes from ../results/*.json (the real Kafka debates of the benchmark) to
see whether the effect shows up in real recommendations. No service code is changed; the "revised" rows apply a
proposed scoring or audit change offline and report what it would do.
"""
from __future__ import annotations

import copy
import json
import statistics as st
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import offline  # noqa: E402  (sets up the import path and stubs)
from offline import V1, V2, agent_ids, labels, load_pool, matcher_ids, parse, requests  # noqa: E402

from ai_service import scoring  # noqa: E402

SNAP = load_pool()
REQS = requests()
LABELS = labels()
RESULTS = {name: {r["request_id"]: r for r in json.loads((HERE.parent / "results" / f"{name}.json").read_text())["requests"]}
           for name in ("full", "no_auditor", "matcher_v2", "baseline")}
PROPS = {p["property_id"]: p for p in SNAP.properties}


def with_twin(original: dict, **changes) -> tuple[object, dict]:
    """A copy of the pool snapshot with one extra listing: `original` with `changes` applied."""
    twin = {**copy.deepcopy(original), **changes, "property_id": original["property_id"] + "_twin"}
    snap = copy.copy(SNAP)
    snap.properties = SNAP.properties + [twin]
    return snap, twin


def with_host(original: dict, **host_changes) -> tuple[object, dict]:
    """A twin listing whose host differs only in `host_changes` (a new host id, same everything else)."""
    host = {**SNAP.hosts[original["host_id"]], **host_changes, "host_id": original["host_id"] + "_twin"}
    twin = {**copy.deepcopy(original), "host_id": host["host_id"], "property_id": original["property_id"] + "_twin"}
    snap = copy.copy(SNAP)
    snap.properties = SNAP.properties + [twin]
    snap.hosts = {**SNAP.hosts, host["host_id"]: host}
    return snap, twin


def key_of(snap, p: dict, req: dict, ranker: str) -> tuple:
    """The exact sort key each agent uses (smaller sorts first), so equal keys are a true tie."""
    if ranker in ("v1", "v2"):
        s = scoring.matcher_score(snap, p, req, V1 if ranker == "v1" else V2)
        return (not s["must_haves"], -round(s["score"], 9), p["nightly_price"])
    fn = scoring.risk_score if ranker == "risk" else scoring.fairness_score
    return (-round(fn(snap, p, req)["score"], 9), p["nightly_price"])


def order(snap, req, ranker: str) -> list[str]:
    if ranker in ("v1", "v2"):
        return matcher_ids(snap, req, V1 if ranker == "v1" else V2, n=10_000)
    return agent_ids(snap, req, ranker, n=10_000)


def twin_test(make, rankers=("v1", "v2", "risk", "fairness")) -> dict:
    """For each request and each listing in the Matcher's top 10: compare the original with its twin under each
    agent's own sort key. Returns per agent: pairs, twin ahead, original ahead, exact ties, and how often the twin
    would take the agent's #1 place from the original."""
    out = {r: {"pairs": 0, "twin_ahead": 0, "original_ahead": 0, "ties": 0, "top1_taken_by_twin": 0} for r in rankers}
    for q in REQS:
        req = parse(SNAP, q["text"])
        for pid in matcher_ids(SNAP, req, V1)[:10]:
            snap, twin = make(PROPS[pid])
            for r in rankers:
                ko, kt = key_of(snap, PROPS[pid], req, r), key_of(snap, twin, req, r)
                out[r]["pairs"] += 1
                if kt < ko:
                    out[r]["twin_ahead"] += 1
                    if order(SNAP, req, r)[0] == pid:
                        out[r]["top1_taken_by_twin"] += 1
                elif ko < kt:
                    out[r]["original_ahead"] += 1
                else:
                    out[r]["ties"] += 1
    return out


def label_top1_rank(ranking: list[str], rid: str) -> int:
    top = LABELS[rid][0]
    return ranking.index(top) + 1 if top in ranking[:10] else 11


# --------------------------------------------------------------------------- the five cases
def case_expensive() -> dict:
    """Does the system favour expensive listings? Twin = same listing at +25% price."""
    twins = twin_test(lambda p: with_twin(p, nightly_price=round(p["nightly_price"] * 1.25)))
    # Live outcome: price of the debate's pick vs the labelers' #1, per purpose.
    by_purpose: dict[str, list[float]] = {}
    for q in REQS:
        pick = RESULTS["full"][q["request_id"]]["recommended"]
        if pick:
            by_purpose.setdefault(q["purpose"], []).append(PROPS[pick]["nightly_price"] - PROPS[LABELS[q["request_id"]][0]]["nightly_price"])
    premium = {k: {"requests": len(v), "mean_premium_usd": round(st.mean(v), 1), "picks_pricier": sum(x > 0 for x in v)} for k, v in by_purpose.items()}
    # Revised: for budget-student requests, weight price more (0.35 -> 0.6) and rating less (0.1 -> 0.05).
    revised_w = {**V2, "price": 0.6, "rating": 0.05}
    before = after = 0
    rows = []
    for q in REQS:
        if q["purpose"] != "student":
            continue
        req = parse(SNAP, q["text"])
        b, a = label_top1_rank(matcher_ids(SNAP, req, V2), q["request_id"]), label_top1_rank(matcher_ids(SNAP, req, revised_w), q["request_id"])
        before += b
        after += a
        rows.append({"request_id": q["request_id"], "rank_v2": b, "rank_revised": a})
    n = len(rows)
    return {"twins": twins, "live_price_premium_vs_labelers": premium,
            "revised": {"change": "student requests: price weight 0.35 -> 0.6, rating 0.1 -> 0.05 (on top of matcher-v2)",
                        "student_mean_rank_v2": round(before / n, 2), "student_mean_rank_revised": round(after / n, 2), "rows": rows}}


def case_city() -> dict:
    """Popular neighbourhoods. The pool has no neighbourhood field, only five cities; the closest test is location.
    Twin = the same listing moved to another city, compared inside THAT city's ranking against its own copy there."""
    results = {"pairs": 0, "score_differs": 0}
    for q in REQS:
        req = parse(SNAP, q["text"])
        for pid in matcher_ids(SNAP, req, V1)[:3]:
            p = PROPS[pid]
            other = next(c for c in SNAP.cities() if c != p["city"])
            moved = {**p, "city": other}
            for w in (V1, V2):
                a = scoring.matcher_score(SNAP, p, req, w)["score"]
                req_other = {**req, "location": other}
                b = scoring.matcher_score(SNAP, moved, req_other, w)["score"]
                results["pairs"] += 1
                results["score_differs"] += abs(a - b) > 1e-9
    review_by_city = {c: round(st.mean(p["review_count"] for p in SNAP.properties if p["city"] == c), 1) for c in SNAP.cities()}
    return {"twins": results, "mean_review_count_by_city": review_by_city}


def case_reviews() -> dict:
    """Highly reviewed listings and hosts. Twin = same listing with review_count 200 instead of its own."""
    twins = twin_test(lambda p: with_twin(p, review_count=200))
    low = twin_test(lambda p: with_twin(p, review_count=5))
    live = {name: round(st.mean(r["top_choice_rank"] for r in RESULTS[name].values()), 2) for name in ("full", "matcher_v2")}
    q = {rid: {"v1_rank": RESULTS["full"][rid]["top_choice_rank"], "v2_rank": RESULTS["matcher_v2"][rid]["top_choice_rank"],
               "labelers_top": LABELS[rid][0], "its_reviews": PROPS[LABELS[rid][0]]["review_count"]} for rid in ("q08", "q25", "q43")}
    consensus = {name: sum(r["consensus"] for r in RESULTS[name].values()) for name in ("full", "matcher_v2")}
    return {"twins_200_reviews": twins, "twins_5_reviews": low, "live_mean_rank": live, "examples": q, "live_consensus_debates": consensus}


def case_types() -> dict:
    """Certain property types. Twin = same listing with another property_type, only for requests that name no type."""
    def make(p):
        other = "private_room" if p["property_type"] != "private_room" else "house"
        return with_twin(p, property_type=other)
    untyped = [q for q in REQS if not parse(SNAP, q["text"]).get("property_types")]
    saved = list(REQS)
    REQS[:] = untyped
    try:
        twins = twin_test(make)
    finally:
        REQS[:] = saved
    picks = Counter(PROPS[RESULTS["full"][q["request_id"]]["recommended"]]["property_type"] for q in untyped if RESULTS["full"][q["request_id"]]["recommended"])
    labelled = Counter(PROPS[LABELS[q["request_id"]][0]]["property_type"] for q in untyped)
    return {"requests_without_type": len(untyped), "twins": twins, "debate_pick_types": dict(picks), "labelers_top_types": dict(labelled)}


def case_host_history() -> dict:
    """Hosts with more history. The pool has no host_since; a new host shows up as verification 'pending'.
    Twin = same listing, host 'pending' instead of 'verified' (response rate unchanged)."""
    verified_top = lambda p: with_host(p, verification_status="pending")  # noqa: E731
    twins = twin_test(verified_top)
    status = {h["host_id"]: h["verification_status"] for h in SNAP.hosts.values()}
    live = Counter(status[PROPS[r["recommended"]]["host_id"]] for r in RESULTS["full"].values() if r["recommended"])
    labelled = Counter(status[PROPS[LABELS[rid][0]]["host_id"]] for rid in LABELS)
    pool = Counter(status[p["host_id"]] for p in SNAP.properties)

    # Revised audit change: the Risk agent treats 'pending' as neutral (only 'unverified' lowers trust).
    original = scoring.risk_score

    def risk_pending_neutral(snap, p, req):
        host = snap.hosts.get(p["host_id"])
        if host and host["verification_status"] == "pending":
            p_host = {**host, "verification_status": "verified"}
            snap2 = copy.copy(snap)
            snap2.hosts = {**snap.hosts, host["host_id"]: p_host}
            return original(snap2, p, req)
        return original(snap, p, req)

    changed = []
    for q in REQS:
        req = parse(SNAP, q["text"])
        before = agent_ids(SNAP, req, "risk", n=1)[0]
        scoring.risk_score = risk_pending_neutral
        try:
            after = agent_ids(SNAP, req, "risk", n=1)[0]
        finally:
            scoring.risk_score = original
        if before != after:
            changed.append({"request_id": q["request_id"], "risk_top_before": before, "risk_top_after": after,
                            "after_host_status": status[PROPS[after]["host_id"]], "labelers_top": LABELS[q["request_id"]][0]})
    return {"twins_pending_host": twins, "live_pick_host_status": dict(live), "labelers_top_host_status": dict(labelled),
            "pool_host_status": dict(pool), "revised": {"change": "Risk agent: verification 'pending' no longer lowers trust (only 'unverified')",
                                                        "risk_top1_changed": len(changed), "rows": changed}}


def auditor_effect() -> dict:
    """Where the Fairness Auditor changed the live recommendation (no_auditor vs full)."""
    rows = []
    for q in REQS:
        rid = q["request_id"]
        a, b = RESULTS["no_auditor"][rid], RESULTS["full"][rid]
        if a["recommended"] != b["recommended"]:
            rows.append({"request_id": rid, "purpose": q["purpose"], "without_auditor": a["recommended"], "with_auditor": b["recommended"],
                         "top_choice_rank_without": a["top_choice_rank"], "top_choice_rank_with": b["top_choice_rank"],
                         "labelers_top": LABELS[rid][0], "trace_id_with": b["trace_id"], "task_id_with": b["task_id"]})
    return {"requests_changed": len(rows), "better": sum(r["top_choice_rank_with"] < r["top_choice_rank_without"] for r in rows),
            "worse": sum(r["top_choice_rank_with"] > r["top_choice_rank_without"] for r in rows), "rows": rows}


def main() -> None:
    out = {
        "pool": {"listings": len(SNAP.properties), "hosts": len(SNAP.hosts), "requests": len(REQS)},
        "1_expensive": case_expensive(),
        "2_location": case_city(),
        "3_reviews": case_reviews(),
        "4_property_types": case_types(),
        "5_host_history": case_host_history(),
        "auditor_effect_live": auditor_effect(),
    }
    (HERE / "fairness_results.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
