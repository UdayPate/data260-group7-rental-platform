"""Pull the real debate transcripts of the seven qualitative cases from the benchmark's MongoDB (xenia_eval).

    docker compose -f docker-compose.yml -f docker-compose.ports.yml up -d     # publishes MongoDB on localhost:27017
    pip install pymongo
    python tests/evaluation/cases/extract_cases.py                           # writes transcripts/<request>.md

Each transcript lists every stored event of the debate in order (round 0 opinions, disagreement, challenges, answers,
votes, the result), so docs/reports/qualitative-cases.md can be checked against the real round messages.
The task ids come from tests/evaluation/results/{full,no_auditor}.json (the live benchmark runs).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from pymongo import MongoClient

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "results"
CASES = {"q33": "full", "q43": "full", "q48": "full", "q03": "full", "q24": "full", "q23": "full", "q46": "full"}
ALSO_WITHOUT_AUDITOR = ("q03", "q24", "q23")


def task_of(config: str, request_id: str) -> dict:
    rows = json.loads((RESULTS / f"{config}.json").read_text())["requests"]
    return next(r for r in rows if r["request_id"] == request_id)


def short(e: dict) -> str:
    p = e.get("payload", {})
    t = e["event_type"]
    if t == "opinion.published":
        return f"round 0 opinion: " + ", ".join(f"{x['property_id']} ({x['score']})" for x in p.get("ranked", [])[:3]) + f" · {p.get('reasoning', '')}"
    if t == "disagreement.detected":
        return f"disagreement {p.get('score')}: {p.get('summary')}"
    if t == "challenge.issued":
        return f"challenge {p.get('challenge_id')} to {p.get('to_agent')}: {p.get('question')}"
    if t in ("answer.published", "challenge.answered"):
        return f"answer: {p.get('answer')}"
    if t == "vote.cast":
        return f"vote {p.get('vote')} {p.get('property_id')}: {p.get('reason')}"
    if t == "result.published":
        r = p.get("result", p)
        return f"result: {(r.get('recommended') or {}).get('property_id')} consensus={r.get('consensus')} rule={r.get('decision_rule')} dissent={len(r.get('dissent') or [])}"
    return json.dumps(p)[:300]


def main() -> None:
    db = MongoClient(os.environ.get("MONGO_URL", "mongodb://localhost:27017"))[os.environ.get("MONGO_DATABASE", "xenia_eval")]
    out = HERE / "transcripts"
    out.mkdir(exist_ok=True)
    jobs = [(rid, cfg) for rid, cfg in CASES.items()] + [(rid, "no_auditor") for rid in ALSO_WITHOUT_AUDITOR]
    for rid, cfg in jobs:
        row = task_of(cfg, rid)
        events = list(db.ai_events.find({"task_id": row["task_id"]}).sort("seq", 1))
        lines = [f"# {rid} ({cfg})", "", f"task_id `{row['task_id']}` · trace_id `{row['trace_id']}` · {len(events)} events", ""]
        lines += [f"{e['seq']:>3}. `{e['timestamp']}` **{e['actor_id']}** {e['event_type']}: {short(e)}" for e in events]
        (out / f"{rid}_{cfg}.md").write_text("\n".join(lines) + "\n")
        print(f"{rid} {cfg}: {len(events)} events" + ("  (none found: is MongoDB published and was the benchmark run on this machine?)" if not events else ""))


if __name__ == "__main__":
    main()
