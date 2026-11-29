"""Replay a benchmark debate offline with the agents' own code (no Kafka, no Docker).

The debate is deterministic: each agent's round-0 ranking (ai_service.scoring + agent_base.reflect), the chair's
disagreement score and challenges, and the round-2 votes (matcher/risk keep their pick; the Fairness Auditor
switches to the Risk agent's pick when its own pick has risk flags), tallied with chair.finalize's decision rule
(most votes; ties -> fewer risk flags, then lower price). debate_offline.verify() checks the replay against the
live results in ../results/*.json.

    python tests/evaluation/cases/debate_offline.py          # verify against full, no_auditor, matcher_v2
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import offline  # noqa: E402
from offline import V1, V2, load_pool, parse, requests  # noqa: E402

from ai_service import agent_base, scoring  # noqa: E402

SNAP = load_pool()


def round0(snap, req, weights, agents):
    pool = scoring.candidate_pool(snap, req)
    out = {}
    for a in agents:
        if a == "matcher":
            ranked = scoring.rank_matcher(snap, pool, req, weights)
        elif a == "risk":
            ranked = scoring.rank_by([scoring.risk_score(snap, p, req) for p in pool])
        else:
            ranked = scoring.rank_by([scoring.fairness_score(snap, p, req) for p in pool])
        ranked, _ = agent_base.reflect(a, snap, req, ranked, "", lambda order: agent_base.check(True, ""))
        out[a] = ranked
    return out, pool


def debate(text: str, weights=V1, mode: str = "full", snap=SNAP) -> dict:
    req = parse(snap, text)
    agents = {"full": ["matcher", "risk", "fairness"], "no_auditor": ["matcher", "risk"], "matcher_only": ["matcher"]}[mode]
    ranked, pool = round0(snap, req, weights, agents)
    picks = {a: r[0]["p"]["property_id"] for a, r in ranked.items()}
    counts = Counter(picks.values())
    disagreement = round(1 - max(counts.values()) / len(picks), 2)
    votes = []
    if mode == "matcher_only":
        votes.append(("matcher", picks["matcher"], 1.0, "single-agent mode"))
    else:
        votes.append(("matcher", picks["matcher"], 1.0, "keep"))
        votes.append(("risk", picks["risk"], 1.0, "keep"))
        if "fairness" in picks:
            mine = snap.property(picks["fairness"])
            if scoring.risk_flags(snap, mine) and picks["risk"] != picks["fairness"]:
                votes.append(("fairness", picks["risk"], 1.0, "switch to the Risk agent's pick (own pick has risk flags)"))
            else:
                votes.append(("fairness", picks["fairness"], 1.0, "keep"))
    tally = defaultdict(float)
    for _, pid, w, _r in votes:
        tally[pid] += w
    by_id = {p["property_id"]: p for p in pool}
    ordered = sorted(tally.items(), key=lambda kv: (-kv[1], len(scoring.risk_flags(snap, by_id[kv[0]])), by_id[kv[0]]["nightly_price"]))
    winner = ordered[0][0]
    winner_full = sum(1 for _, pid, w, _r in votes if w == 1 and pid == winner)
    consensus = mode != "matcher_only" and winner_full >= 2
    return {"requirements": req, "picks": picks, "disagreement": disagreement, "votes": votes, "tally": dict(tally),
            "ordered": ordered, "recommended": winner, "consensus": consensus,
            "decided_by_rule": (not consensus) and mode != "matcher_only" and len(ordered) > 1 and ordered[0][1] == ordered[1][1],
            "round0_top3": {a: [(s["p"]["property_id"], round(s["score"], 3)) for s in r[:3]] for a, r in ranked.items()}}


def verify() -> dict:
    res = {}
    for name, weights, mode in (("full", V1, "full"), ("no_auditor", V1, "no_auditor"), ("matcher_v2", V2, "full"), ("matcher_only", V1, "matcher_only")):
        live = {r["request_id"]: r for r in json.loads((HERE.parent / "results" / f"{name}.json").read_text())["requests"]}
        same_pick = same_consensus = 0
        for q in requests():
            d = debate(q["text"], weights, mode)
            same_pick += d["recommended"] == live[q["request_id"]]["recommended"]
            same_consensus += d["consensus"] == live[q["request_id"]].get("consensus", d["consensus"])
        res[name] = {"recommended_matches": same_pick, "consensus_matches": same_consensus, "of": len(live)}
    return res


if __name__ == "__main__":
    print(json.dumps(verify(), indent=1))
