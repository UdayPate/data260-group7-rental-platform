"""The 50-request benchmark (spec 7.3.1, 7.5.3, 7.5.4-7.5.5).

    python tests/evaluation/run_benchmark.py --config <name>      # one configuration
    python tests/evaluation/run_benchmark.py --config all         # every configuration, in order
    python tests/evaluation/run_benchmark.py --config table       # only rebuild docs/reports/benchmark-results.md

Configurations:
    baseline        Filter-count baseline: rank by how many stated requirements a listing meets (no model, no agents)
    matcher_only    Single-agent matching only        (live: AI_MODE=matcher_only)
    no_auditor      Full debate without Bias Auditor  (live: AI_MODE=no_auditor)
    full            Full debate with Bias Auditor     (live: AI_MODE=full, the active version matcher-v1)
    human           Human label agreement ceiling     (labels_a and labels_b against the adjudicated list)
    matcher_v1      full debate with the matcher-v1 weights sent in the request (spec 7.5.4 "before")
    matcher_v2      full debate with the matcher-v2 weights (review_count 0)    (spec 7.5.4 "after")
    reflection_off  the Matcher's ranking WITHOUT its reflection cycle (spec 7.5.3)
    reflection_on   the Matcher's ranking WITH its reflection cycle

LIVE configurations send every request to the running AI service (POST /ai/requests, the real Kafka debate)
after switching the AI service and its agents to the evaluation pool with docker-compose.eval.yml
(MYSQL_DATABASE=xenia_eval, MONGO_DATABASE=xenia_eval, AI_MODE). The script switches them back to the
normal demo settings when it finishes, also after an error. The demo database is only READ for the guest login.
reflection_off / reflection_on run the Matcher's own code (ai_service.scoring, agent_base.reflect) over the
same pool, because the service has no switch to turn reflection off.

Metrics, per request, with R = the adjudicated list (up to 10 suitable listings, best first) and S = the
system's top 10:
    precision@10 = |S ∩ R| / |S|        recall@10 = |S ∩ R| / |R|
    rank of the top labeled choice = position of R[0] in S (1-10), or 11 when it is not in S.
The system's top 10 = the recommended listing, then the Matcher's ranking (result.matcher_ranking) without it.

The five spec configurations are also written to MongoDB `xenia.evaluation_results` (the AI dashboard's table).
Raw output per configuration: tests/evaluation/results/<config>.json. Needs the Docker stack started with
docker-compose.ports.yml (MySQL 3307, Mongo 27017) and a Python with the shared library and ai-service installed.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean

from ai_service import agent_base, scoring
from ai_service.listings import load_snapshot
from ai_service.versions import seed_versions

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RESULTS = HERE / "results"
TABLE = ROOT / "docs/reports/benchmark-results.md"

# The AI service code reads the pool exactly as the agents do (read-only user, xenia_eval). The database
# settings are read on the first query, so setting them here, after the imports, is enough.
os.environ.update({"MYSQL_HOST": os.environ.get("MYSQL_HOST", "localhost"), "MYSQL_PORT": os.environ.get("MYSQL_PORT", "3307"),
                   "MYSQL_USER": "ai_reader", "MYSQL_PASSWORD": "ai_reader_dev", "MYSQL_DATABASE": "xenia_eval"})

AI = os.environ.get("AI_API", "http://localhost:8007")
USERS = os.environ.get("USER_API", "http://localhost:8001")
MONGO_URL = os.environ.get("MONGO_URL", "mongodb://localhost:27017")
GUEST = ("alex.chen@example.com", "demo1234")  # a demo guest: only used to log in
PARALLEL = 3
AI_SERVICES = ["ai-service", "ai-chair", "ai-parser", "ai-matcher", "ai-risk", "ai-fairness", "ai-explanation"]
WEIGHTS = {v["version_id"]: v["weights"] for v in seed_versions()}

CONFIGS = {
    "baseline": "Filter-count baseline",
    "matcher_only": "Single-agent matching only",
    "no_auditor": "Full debate without Bias Auditor",
    "full": "Full debate with Bias Auditor",
    "human": "Human label agreement ceiling",
    "matcher_v1": "Full debate, matcher-v1 weights",
    "matcher_v2": "Full debate, matcher-v2 weights (no review count)",
    "reflection_off": "Matcher without reflection",
    "reflection_on": "Matcher with reflection",
}
SPEC_FIVE = ["baseline", "matcher_only", "no_auditor", "full", "human"]
LIVE = {"matcher_only": ("matcher_only", None), "no_auditor": ("no_auditor", None), "full": ("full", None),
        "matcher_v1": ("full", WEIGHTS["matcher-v1"]), "matcher_v2": ("full", WEIGHTS["matcher-v2"])}


def load(name: str):
    return json.loads((HERE / name).read_text())


REQUESTS = load("requests.json")


# ------------------------------------------------------------------ metrics
def score(system: list[str], relevant: list[str]) -> dict:
    hits = len(set(system[:10]) & set(relevant))
    top = relevant[0] if relevant else None
    return {
        "hits": hits,
        "precision": hits / len(system[:10]) if system else 0.0,
        "recall": hits / len(relevant) if relevant else 0.0,
        "top_choice_rank": system[:10].index(top) + 1 if top in system[:10] else 11,
    }


def summarize(rows: list[dict]) -> dict:
    out = {
        "precision_at_10": round(mean(r["precision"] for r in rows), 3),
        "recall_at_10": round(mean(r["recall"] for r in rows), 3),
        "mean_rank": round(mean(r["top_choice_rank"] for r in rows), 2),
    }
    latencies = [r["latency_ms"] for r in rows if r.get("latency_ms") is not None]
    if latencies:
        out["avg_latency_ms"] = round(mean(latencies)) if mean(latencies) >= 10 else round(mean(latencies), 2)  # in-process runs take < 1 ms
    return out


def adjudicated() -> dict[str, list[str]]:
    return {rid: [x["property_id"] for x in picks] for rid, picks in load("labels_adjudicated.json")["labels"].items()}


# ------------------------------------------------------------------ offline configurations
def baseline_ranking(snap, text: str) -> list[str]:
    """Rank the city's listings by how many stated requirements they meet; ties: lower price, then id."""
    req = scoring.parse_request(text, snap.cities())
    pool = scoring.candidate_pool(snap, req)

    def met(p) -> int:
        checks = [a in p["amenities"] for a in req["amenities"]]
        if req["guest_count"] is not None:
            checks.append(p["capacity"] >= req["guest_count"])
        if req["max_nightly_price"] is not None:
            checks.append(p["nightly_price"] <= req["max_nightly_price"])
        if req["min_rating"] is not None:
            checks.append(p["rating"] >= req["min_rating"])
        if req["property_types"]:
            checks.append(p["property_type"] in req["property_types"])
        return sum(checks)

    return [p["property_id"] for p in sorted(pool, key=lambda p: (-met(p), p["nightly_price"], p["property_id"]))][:10]


def matcher_ranking(snap, text: str, with_reflection: bool) -> list[str]:
    """The Matcher agent's round-0 order (matcher_agent.round0), with or without its reflection cycle."""
    req = scoring.parse_request(text, snap.cities())
    pool = scoring.candidate_pool(snap, req)
    ranked = scoring.rank_matcher(snap, pool, req, WEIGHTS["matcher-v1"])
    if with_reflection:
        ranked, _records = agent_base.reflect("matcher", snap, req, ranked, "", lambda order: agent_base.check(True, ""))
    return [s["p"]["property_id"] for s in ranked[:10]]


def run_offline(config: str) -> list[dict]:
    snap = load_snapshot()
    rows = []
    for r in REQUESTS:
        began = time.perf_counter()
        system = baseline_ranking(snap, r["text"]) if config == "baseline" else matcher_ranking(snap, r["text"], config == "reflection_on")
        rows.append({"request_id": r["request_id"], "system": system, "latency_ms": round((time.perf_counter() - began) * 1000, 1)})
    return rows


def run_human() -> list[dict]:
    """Each labeler's list against the adjudicated list; the ceiling is the average of the two labelers."""
    rows = []
    for labeler in ("a", "b"):
        labels = load(f"labels_{labeler}.json")["labels"]
        for r in REQUESTS:
            rows.append({"request_id": r["request_id"], "labeler": labeler, "system": [x["property_id"] for x in labels[r["request_id"]]]})
    return rows


# ------------------------------------------------------------------ live configurations (the running AI service)
def http(method: str, url: str, body=None, token=None) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def compose(*files: str, env: dict | None = None) -> None:
    args = ["docker", "compose"] + [x for f in files for x in ("-f", str(ROOT / f))] + ["up", "-d", "--no-deps", *AI_SERVICES]
    subprocess.run(args, cwd=ROOT, check=True, capture_output=True, env={**os.environ, **(env or {})})
    for _ in range(60):
        try:
            if http("GET", f"{AI}/health")[0] == 200:
                break
        except OSError:
            pass
        time.sleep(2)
    time.sleep(10)  # let the agents' Kafka consumer groups settle before the first debate


def switch_to_eval(mode: str) -> None:
    print(f"  switching the AI service to xenia_eval, AI_MODE={mode}")
    compose("docker-compose.yml", "docker-compose.eval.yml", env={"AI_MODE": mode})
    env = subprocess.run(["docker", "inspect", "-f", "{{join .Config.Env \" \"}}", "xenia-ai-chair"], capture_output=True, text=True, check=True).stdout
    if "MYSQL_DATABASE=xenia_eval" not in env or f"AI_MODE={mode}" not in env:
        sys.exit("The AI chair did not switch to the evaluation settings; stopping.")


def restore_demo() -> None:
    print("  switching the AI service back to the demo settings (xenia, AI_MODE=full)")
    compose("docker-compose.yml")


def ask(token: str, guest_id: str, text: str, weights) -> dict:
    began = time.time()
    body = {"guest_id": guest_id, "request_text": text, **({"weights": weights} if weights else {})}
    status, created = http("POST", f"{AI}/ai/requests", body, token)
    if status != 202:
        raise RuntimeError(f"POST /ai/requests answered {status}: {created}")
    task_id = created["task_id"]
    for _ in range(240):
        status, result = http("GET", f"{AI}/ai/results/{task_id}", token=token)
        if status == 200:
            return {"task_id": task_id, "trace_id": created["trace_id"], "latency_ms": round((time.time() - began) * 1000), "result": result}
        if http("GET", f"{AI}/ai/tasks/{task_id}", token=token)[1].get("task", {}).get("status") == "failed":
            raise RuntimeError(f"{task_id} failed")
        time.sleep(0.5)
    raise RuntimeError(f"{task_id}: no result after 120 s")


def system_top10(result: dict) -> list[str]:
    ids = [result["recommended"]["property_id"]] if result.get("recommended") else []
    ids += [x["property_id"] for x in result.get("matcher_ranking", []) if x["property_id"] not in ids]
    return ids[:10]


def run_live(config: str) -> list[dict]:
    mode, weights = LIVE[config]
    status, login = http("POST", f"{USERS}/auth/login", {"email": GUEST[0], "password": GUEST[1]})
    if status != 200:
        sys.exit(f"Login failed ({status}): is the Docker stack running?")
    token, guest_id = login["token"], login["user"]["id"]
    switch_to_eval(mode)
    try:
        ask(token, guest_id, "Warm-up request: 2 nights in San Jose for 2, wifi", weights)  # not counted
        with ThreadPoolExecutor(PARALLEL) as pool:
            answers = list(pool.map(lambda r: ask(token, guest_id, r["text"], weights), REQUESTS))
    finally:
        restore_demo()
    rows = []
    for r, a in zip(REQUESTS, answers):
        system = system_top10(a["result"])
        if any(not pid.startswith("pe_") for pid in system):
            sys.exit(f"{r['request_id']}: a listing outside the evaluation pool came back; the AI service was not on xenia_eval.")
        rows.append({"request_id": r["request_id"], "task_id": a["task_id"], "trace_id": a["trace_id"], "latency_ms": a["latency_ms"],
                     "recommended": system[0] if system else None, "consensus": a["result"].get("consensus"),
                     "missing_agents": [m["agent"] for m in a["result"].get("missing_agents", [])], "system": system})
    return rows


# ------------------------------------------------------------------ output
def run(config: str) -> dict:
    print(f"{config}: {CONFIGS[config]}")
    rows = run_human() if config == "human" else run_live(config) if config in LIVE else run_offline(config)
    labels = adjudicated()
    for row in rows:
        row.update(score(row["system"], labels[row["request_id"]]))
    out = {"config": config, "configuration": CONFIGS[config], "summary": summarize(rows), "requests": rows}
    if config == "human":
        out["per_labeler"] = {x: summarize([r for r in rows if r["labeler"] == x]) for x in ("a", "b")}
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"{config}.json").write_text(json.dumps(out, indent=1) + "\n")
    print(f"  {out['summary']}")
    if config in SPEC_FIVE:
        from pymongo import MongoClient
        s = out["summary"]
        row = {"configuration": CONFIGS[config], "precision_at_10": s["precision_at_10"], "recall_at_10": s["recall_at_10"], "mean_rank": s["mean_rank"]}
        MongoClient(MONGO_URL)["xenia"].evaluation_results.replace_one({"configuration": row["configuration"]}, row, upsert=True)
        print("  written to xenia.evaluation_results")
    return out


def write_table() -> None:
    lines = [
        "# Benchmark results (generated by `tests/evaluation/run_benchmark.py`)", "",
        "50 requests, 240-property pool (`xenia_eval`), relevance = the adjudicated labels. Raw output: `tests/evaluation/results/`.",
        "Method, explanations and limitations: [benchmark.md](benchmark.md).", "",
        "| Configuration | precision@10 | recall@10 | mean rank of top labeled choice | avg latency |",
        "|---|---|---|---|---|",
    ]
    for config, name in CONFIGS.items():
        path = RESULTS / f"{config}.json"
        if not path.exists():
            continue
        s = json.loads(path.read_text())["summary"]
        latency = "–" if "avg_latency_ms" not in s else f"{s['avg_latency_ms'] / 1000:.1f} s" if config in LIVE else f"{s['avg_latency_ms']} ms (in-process)"
        lines.append(f"| {name} | {s['precision_at_10']:.3f} | {s['recall_at_10']:.3f} | {s['mean_rank']:.2f} | {latency} |")
    lines += ["", "Rank 11 = the top labeled choice is not in the top 10. Latency = request sent to result ready, 3 requests at a time."]
    TABLE.write_text("\n".join(lines) + "\n")
    # The five dashboard rows in one file, for the `benchmark-rows` one-shot (restores them after docker compose down -v).
    rows = []
    for config in SPEC_FIVE:
        if (RESULTS / f"{config}.json").exists():
            s = json.loads((RESULTS / f"{config}.json").read_text())["summary"]
            rows.append({"configuration": CONFIGS[config], "precision_at_10": s["precision_at_10"], "recall_at_10": s["recall_at_10"], "mean_rank": s["mean_rank"]})
    (RESULTS / "evaluation_results.json").write_text(json.dumps(rows, indent=1) + "\n")
    print(f"table -> {TABLE.relative_to(ROOT)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", required=True, choices=[*CONFIGS, "all", "table"])
    config = parser.parse_args().config
    for name in (CONFIGS if config == "all" else [] if config == "table" else [config]):
        run(name)
    write_table()


if __name__ == "__main__":
    main()
