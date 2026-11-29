"""Every spec-9 performance experiment and the slide-5 comparison, on isolated data (xenia_perf), with one command each.

Needs: Docker Desktop, Apache JMeter 5.6 on PATH (or JMETER=path\\to\\jmeter.bat), Python 3.11+, `pip install pymysql pymongo`
(matplotlib is optional, for the PNG charts). Run from the repo root. The demo data is never touched; `restore` puts the
stack back on the demo settings. Results: tests/performance/results/ (raw .jtl and .json), report: docs/reports/performance.md.

    python tests/performance/run_perf.py setup            # once: xenia_perf (schema + demo seed + 10,000 listings), CSVs for JMeter
    python tests/performance/run_perf.py slide5           # B, B+S, B+S+K, B+S+K+Other: 100 threads, 70/20/10 mix, 120 s each
    python tests/performance/run_perf.py search-sweep     # property search at 10/25/50/100/200 threads
    python tests/performance/run_perf.py indexes          # search with vs without the search indexes
    python tests/performance/run_perf.py search-strategy  # MySQL indexed vs Redis-cached search (13.8): latency, throughput, memory
    python tests/performance/run_perf.py booking-e2e      # 202 -> Kafka -> worker -> MySQL time, from status-history timestamps
    python tests/performance/run_perf.py kafka-scaling    # 1 vs 2 vs 3 workers draining the same backlog
    python tests/performance/run_perf.py recovery         # worker stopped + MySQL paused: retries, duplicates, dead letters, consistency
    python tests/performance/run_perf.py ai-timings       # time to first agent update, challenge, verdict (+ WebSocket if `pip install websockets`)
    python tests/performance/run_perf.py all              # everything above, in order (about 45 minutes)
    python tests/performance/run_perf.py report           # writes docs/reports/performance.md (+ charts)
    python tests/performance/run_perf.py restore          # back to the demo settings (always run when you stop)

Settings: MYSQL_PORT (3307), MONGO_URL (mongodb://localhost:27017), DURATION (120), THREADS (100).
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import os
import platform
import random
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "tests" / "performance"
CFG = HERE / "configs"
DATA = HERE / "data"
RES = HERE / "results"
JMX = HERE / "xenia_load.jmx"
PERF_DB = "xenia_perf"
DURATION = int(os.environ.get("DURATION", "120"))
THREADS = int(os.environ.get("THREADS", "100"))
API = {"user": "http://localhost:8001", "property": "http://localhost:8002", "booking": "http://localhost:8003", "ai": "http://localhost:8007"}
# Booking experiments send at most 10 bookings at once: the booking service's MySQL pool (DB_POOL_SIZE, 20) jams when
# about 20 booking transactions each wait for a second connection (db.next_id inside the transaction). The slide-5 runs
# at 100 threads show that jam; these experiments measure end-to-end time, scaling and recovery below it.
BOOKING_THREADS = int(os.environ.get("BOOKING_THREADS", "10"))
CONFIGS = {"b": "B", "bs": "B+S", "bsk": "B+S+K", "bsko": "B+S+K+Other"}


# ------------------------------------------------------------------ helpers
def sh(*args: str, check: bool = True, capture: bool = False) -> subprocess.CompletedProcess:
    print("  $", " ".join(args))
    return subprocess.run(list(args), cwd=ROOT, check=check, capture_output=capture, text=True)


# AI_POOL=eval: run ai-timings with the AI agents reading the 240-listing evaluation pool (xenia_eval) instead of
# xenia_perf's 10,000 listings. Results go to results/ai_timings_eval_pool.json; the 10,000-listing run keeps ai_timings.json.
AI_POOL = os.environ.get("AI_POOL", "")


def compose_files(config: str | None, scaling: bool = False) -> list[str]:
    files = ["docker-compose.yml", "docker-compose.ports.yml"]
    if config:
        files += [str(CFG / "perf-db.yml"), str(CFG / f"{config}.yml")]
    if scaling:
        files.append(str(CFG / "workers-3.yml"))
    if config and AI_POOL == "eval":
        files.append(str(CFG / "ai-eval-pool.yml"))  # AI agents read the 240-listing pool (see that file)
    return [x for f in files for x in ("-f", f)]


def compose(config: str | None, *args: str, scaling: bool = False, check: bool = True) -> subprocess.CompletedProcess:
    extra = ["--profile", "scaling"] if scaling else []
    return sh("docker", "compose", *compose_files(config, scaling), *extra, *args, check=check)


def http(method: str, url: str, body=None, token=None, timeout=30):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def wait_healthy(timeout: int = 240) -> None:
    end = time.time() + timeout
    for name, base in API.items():
        while True:
            try:
                if http("GET", f"{base}/health", timeout=3)[0] == 200:
                    break
            except OSError:
                pass
            if time.time() > end:
                sys.exit(f"{name} service did not become healthy")
            time.sleep(2)
    time.sleep(8)  # Kafka consumer groups settle after a restart


def mysql(db: str | None = PERF_DB):
    import pymysql
    return pymysql.connect(host=os.environ.get("MYSQL_HOST", "127.0.0.1"), port=int(os.environ.get("MYSQL_PORT", "3307")),
                           user="root", password=os.environ.get("MYSQL_ROOT_PASSWORD", "rootpass"), database=db, autocommit=True)


def mongo():
    from pymongo import MongoClient
    return MongoClient(os.environ.get("MONGO_URL", "mongodb://localhost:27017"))[PERF_DB]


def query(sql: str, args=()) -> list[tuple]:
    conn = mysql()
    with conn.cursor() as cur:
        cur.execute(sql, args)
        rows = cur.fetchall()
    conn.close()
    return list(rows)


def redis_cli(*args: str) -> str:
    return sh("docker", "exec", "xenia-redis", "redis-cli", *args, capture=True).stdout.strip()


def switch(config: str) -> None:
    print(f"\n== configuration {CONFIGS.get(config, config)} ==")
    compose(config, "up", "-d")
    wait_healthy()
    redis_cli("-n", "1", "FLUSHDB")  # every run starts with a cold search cache


def jmeter_bin() -> str:
    found = os.environ.get("JMETER") or shutil.which("jmeter") or shutil.which("jmeter.bat")
    if not found:
        sys.exit("JMeter not found: put its bin folder on PATH, or set JMETER to jmeter (jmeter.bat on Windows).")
    return found


def jmeter(name: str, threads: int, duration: int, search: int, booking: int, ai: int, ramp: int | None = None) -> Path:
    RES.mkdir(parents=True, exist_ok=True)
    out = RES / f"{name}.jtl"
    out.unlink(missing_ok=True)
    sh(jmeter_bin(), "-n", "-t", str(JMX), "-l", str(out), "-j", str(RES / f"{name}.log"),
       f"-Jthreads={threads}", f"-Jduration={duration}", f"-Jramp={ramp if ramp is not None else min(20, max(1, threads // 5))}",
       f"-Jsearch_pct={search}", f"-Jbooking_pct={booking}", f"-Jai_pct={ai}", f"-Jdata_dir={DATA}",
       "-Jjmeter.save.saveservice.output_format=csv")
    return out


def drain(timeout: int = 600) -> float:
    """Seconds until no reservation in xenia_perf is still 'processing' (the worker has caught up)."""
    began = time.time()
    while query("SELECT COUNT(*) FROM reservations WHERE status='processing'")[0][0]:
        if time.time() - began > timeout:
            print("  WARNING: reservations still processing after", timeout, "s")
            break
        time.sleep(1)
    return round(time.time() - began, 1)


def save(name: str, data) -> None:
    RES.mkdir(parents=True, exist_ok=True)
    (RES / f"{name}.json").write_text(json.dumps(data, indent=1, default=str))
    print(f"  saved results/{name}.json")


def machine() -> dict:
    info = {"os": platform.platform(), "python": platform.python_version(), "cpu_count": os.cpu_count()}
    try:
        info["docker"] = sh("docker", "info", "--format", "{{.NCPU}} CPUs, {{.MemTotal}} bytes for Docker", capture=True).stdout.strip()
    except Exception:  # noqa: BLE001
        pass
    return info


# ------------------------------------------------------------------ setup
def setup() -> None:
    compose(None, "up", "-d")
    wait_healthy()
    conn = mysql(None)
    with conn.cursor() as cur:
        cur.execute(f"SHOW DATABASES LIKE '{PERF_DB}'")
        exists = cur.fetchone() is not None
    if exists and "--fresh" not in sys.argv:
        print(f"{PERF_DB} already exists (use `setup --fresh` to rebuild it)")
    else:
        with conn.cursor() as cur:
            cur.execute(f"DROP DATABASE IF EXISTS {PERF_DB}")
            cur.execute(f"CREATE DATABASE {PERF_DB} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
            cur.execute(f"USE {PERF_DB}")
            for sql_file in ("01_schema.sql", "03_seed.sql"):
                text = "\n".join(l for l in (ROOT / "infra" / "mysql" / sql_file).read_text().splitlines() if not l.strip().startswith("--"))
                for stmt in (s.strip() for s in text.split(";\n")):
                    if stmt:
                        cur.execute(stmt)
            cur.execute(f"GRANT ALL ON {PERF_DB}.* TO 'xenia'@'%'")
            for t in ("properties", "hosts", "availability_blocks", "availability_nights", "reservations"):
                cur.execute(f"GRANT SELECT ON {PERF_DB}.{t} TO 'ai_reader'@'%'")
            for t in ("reservations", "reservation_status_history", "properties", "hosts", "guests", "saved_properties"):
                cur.execute(f"GRANT SELECT ON {PERF_DB}.{t} TO 'analytics_reader'@'%'")
            cur.execute("FLUSH PRIVILEGES")
        env = {**os.environ, "MYSQL_HOST": "127.0.0.1", "MYSQL_PORT": os.environ.get("MYSQL_PORT", "3307"), "MYSQL_USER": "root",
               "MYSQL_PASSWORD": os.environ.get("MYSQL_ROOT_PASSWORD", "rootpass"), "MYSQL_DATABASE": PERF_DB}
        print("  generating 10,000 listings, 12,000 reservations (infra/seed/generate_large.py) ...")
        subprocess.run([sys.executable, str(ROOT / "infra" / "seed" / "generate_large.py")], cwd=ROOT, env=env, check=True)
    conn.close()
    write_csvs()
    counts = {t: query(f"SELECT COUNT(*) FROM {t}")[0][0] for t in ("properties", "hosts", "guests", "reservations", "availability_nights")}
    save("dataset", {"database": PERF_DB, "rows": counts, "total_rows": sum(counts.values()), "machine": machine()})


def write_csvs() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    rng = random.Random(9)
    emails = [r[0] for r in query("SELECT email FROM accounts WHERE role='guest' ORDER BY email")]
    (DATA / "accounts.csv").write_text("email\n" + "\n".join(emails) + "\n")
    props = query("SELECT property_id FROM properties WHERE status='active' AND capacity >= 1")
    rng.shuffle(props)
    (DATA / "properties.csv").write_text("property_id\n" + "\n".join(p[0] for p in props[:5000]) + "\n")
    cities = [r[0] for r in query("SELECT DISTINCT city FROM properties")]
    amenities = ["wifi", "kitchen", "parking", "washer", "workspace", "air_conditioning"]
    rows = [f"{rng.choice(cities)},{rng.choice([1, 2, 2, 3, 4])},{rng.choice([150, 200, 250, 300, 400])},{rng.choice(amenities)}" for _ in range(2000)]
    (DATA / "searches.csv").write_text("location,guest_count,max_price,amenity\n" + "\n".join(rows) + "\n")
    print(f"  wrote {DATA.relative_to(ROOT)}/accounts.csv ({len(emails)}), properties.csv, searches.csv")


# ------------------------------------------------------------------ experiments
def slide5() -> None:
    for cfg in CONFIGS:
        switch(cfg)
        jmeter(f"warmup_{cfg}", 20, 30, 70, 20, 10)
        drain()
        jmeter(f"slide5_{cfg}", THREADS, DURATION, 70, 20, 10)
        save(f"slide5_{cfg}_drain", {"config": CONFIGS[cfg], "seconds_to_drain_after_run": drain()})


def search_sweep() -> None:
    switch("bsk")  # search cache off: MySQL with indexes
    jmeter("warmup_sweep", 10, 20, 100, 0, 0)
    for n in (10, 25, 50, 100, 200):
        jmeter(f"search_t{n}", n, 60, 100, 0, 0)


def indexes() -> None:
    switch("bsk")
    jmeter("warmup_idx", 10, 20, 100, 0, 0)
    jmeter("search_idx_on", 50, 60, 100, 0, 0)
    run_sql("drop-search-indexes.sql")
    try:
        jmeter("search_idx_off", 50, 60, 100, 0, 0)
    finally:
        run_sql("create-search-indexes.sql")


def run_sql(name: str) -> None:
    conn = mysql()
    text = "\n".join(l for l in (ROOT / "infra" / "mysql" / "tools" / name).read_text().splitlines() if not l.strip().startswith("--"))
    with conn.cursor() as cur:
        for stmt in (s.strip() for s in text.split(";")):
            if stmt:
                cur.execute(stmt)
    conn.close()
    print(f"  ran infra/mysql/tools/{name} on {PERF_DB}")


def memory_snapshot() -> dict:
    stats = sh("docker", "stats", "--no-stream", "--format", "{{.Name}} {{.MemUsage}}", "xenia-mysql", "xenia-redis", capture=True).stdout
    used = next((l.split(":", 1)[1] for l in redis_cli("INFO", "memory").splitlines() if l.startswith("used_memory_human:")), "?")
    return {"docker_stats": stats.strip().splitlines(), "redis_used_memory": used, "redis_db1_keys": redis_cli("-n", "1", "DBSIZE")}


def search_strategy() -> None:
    out = {}
    for cfg, label in (("bsk", "mysql_indexed"), ("bsko", "redis_cached")):
        switch(cfg)
        before = memory_snapshot()
        jmeter(f"warmup_{label}", 20, 20, 100, 0, 0)
        jmeter(f"search_{label}", 100, 60, 100, 0, 0)
        out[label] = {"memory_before": before, "memory_after": memory_snapshot()}
    save("search_strategy_memory", out)


def booking_e2e() -> None:
    switch("bsk")
    began = query("SELECT UTC_TIMESTAMP(3)")[0][0]
    jmeter("booking_kafka", BOOKING_THREADS, 60, 0, 100, 0)
    drain()
    rows = query("""
        SELECT r.reservation_id, r.status,
               TIMESTAMPDIFF(MICROSECOND, p.changed_at, d.changed_at) / 1000 AS ms
        FROM reservations r
        JOIN reservation_status_history p ON p.reservation_id = r.reservation_id AND p.new_status = 'processing'
        JOIN reservation_status_history d ON d.reservation_id = r.reservation_id AND d.old_status = 'processing'
        WHERE r.booking_datetime >= %s""", (began,))
    ms = sorted(float(r[2]) for r in rows)
    pct = lambda q: ms[min(len(ms) - 1, int(q * (len(ms) - 1)))] if ms else None  # noqa: E731
    save("booking_e2e", {"reservations": len(ms), "pending": sum(r[1] == "pending" for r in rows), "failed_or_other": sum(r[1] != "pending" for r in rows),
                         "processing_to_decided_ms": {"mean": round(sum(ms) / len(ms), 1) if ms else None, "p50": pct(0.5), "p95": pct(0.95), "p99": pct(0.99), "max": ms[-1] if ms else None}})
    switch("b")  # the synchronous path (USE_KAFKA=off) for the API-latency comparison
    jmeter("booking_sync", BOOKING_THREADS, 60, 0, 100, 0)


def backlog(n: int, token: str, guest_id: str, seed: int | None = None) -> list[str]:
    props = (DATA / "properties.csv").read_text().split()[1:]
    rng = random.Random(n if seed is None else seed)

    def one(i: int) -> str | None:
        start = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 86400 * (40 + rng.randrange(1200))))
        end = time.strftime("%Y-%m-%d", time.gmtime(time.mktime(time.strptime(start, "%Y-%m-%d")) + 86400 * 2))
        status, body = http("POST", f"{API['booking']}/bookings/request", {"property_id": props[i % len(props)], "guest_id": guest_id,
                            "check_in": start, "check_out": end, "guest_count": 1, "idempotency_key": str(uuid.uuid4())}, token)
        return body.get("reservation_id") if status in (200, 202) else None

    with cf.ThreadPoolExecutor(BOOKING_THREADS) as pool:
        return [r for r in pool.map(one, range(n)) if r]


def login() -> tuple[str, str]:
    status, body = http("POST", f"{API['user']}/auth/login", {"email": "alex.chen@example.com", "password": "demo1234"})
    if status != 200:
        sys.exit(f"login failed: {status} {body}")
    return body["token"], body["user"]["id"]


def kafka_scaling(n: int = 600) -> None:
    switch("bsk")
    compose("bsk", "up", "-d", "--no-start", "booking-worker-2", "booking-worker-3", scaling=True)
    token, gid = login()
    out = []
    for workers in (1, 2, 3):
        names = ["booking-worker", "booking-worker-2", "booking-worker-3"]
        compose("bsk", "stop", *names, scaling=True)
        ids = backlog(n, token, gid, seed=n * 10 + workers)  # new dates each round: the same dates again would all be conflicts
        # Start the workers with plain `docker start`, and start the clock first. `docker compose start` would first re-run the
        # one-shot kafka-init job (about 45 s) before booking-worker, while booking-worker-2/-3 (no depends_on) start at once and
        # drain the queue unseen: the first run of this experiment measured "0.0 s" for 2 and 3 workers because of that.
        began = time.time()
        sh("docker", "start", *[f"xenia-{x}" for x in names[:workers]])
        drain()
        seconds = round(time.time() - began, 1)
        out.append({"workers": workers, "requests": len(ids), "drain_seconds": seconds, "per_second": round(len(ids) / seconds, 1) if seconds else None})
        print(f"  {workers} worker(s): {len(ids)} requests drained in {seconds} s")
    compose("bsk", "stop", "booking-worker-2", "booking-worker-3", scaling=True)
    sh("docker", "start", "xenia-booking-worker")
    save("kafka_scaling", {"partitions": 3, "runs": out})


def recovery(n: int = 200) -> None:
    switch("bsk")
    token, gid = login()
    compose("bsk", "stop", "booking-worker")
    ids = backlog(n, token, gid)
    stuck = query("SELECT COUNT(*) FROM reservations WHERE status='processing'")[0][0]
    dlq_before = mongo().dead_letters.count_documents({})
    logs_since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    sh("docker", "start", "xenia-booking-worker")  # plain docker start: no 45 s kafka-init re-run before the worker comes back
    time.sleep(3)
    sh("docker", "pause", "xenia-mysql")  # a transient database failure while the worker catches up
    time.sleep(5)
    sh("docker", "unpause", "xenia-mysql")
    seconds = drain()
    marks = ",".join(["%s"] * len(ids)) or "''"
    decided = query(f"SELECT reservation_id, COUNT(*) FROM reservation_status_history WHERE old_status='processing' AND reservation_id IN ({marks}) GROUP BY reservation_id", ids)
    logs = sh("docker", "logs", "--since", logs_since, "xenia-booking-worker", capture=True, check=False)
    text = (logs.stdout or "") + (logs.stderr or "")
    save("recovery", {
        "requests_while_worker_stopped": len(ids), "processing_while_stopped": stuck,
        "seconds_to_drain_after_restart_including_5s_mysql_pause": seconds,
        "decided_exactly_once": sum(1 for _, c in decided if c == 1), "decided_more_than_once": sum(1 for _, c in decided if c > 1),
        "still_processing": query("SELECT COUNT(*) FROM reservations WHERE status='processing'")[0][0],
        "worker_log_retry_lines": sum("retry" in l.lower() for l in text.splitlines()),
        "dead_letters_added": mongo().dead_letters.count_documents({}) - dlq_before,
        "nights_held_twice": query("SELECT COUNT(*) FROM (SELECT property_id, night_date, COUNT(*) c FROM availability_nights GROUP BY 1, 2 HAVING c > 1) x")[0][0],
    })


def ai_timings(n: int = 30) -> None:
    switch("bsk")
    token, gid = login()
    if AI_POOL == "eval":
        cities = ["San Jose", "Sunnyvale", "Santa Clara", "Mountain View", "Campbell"]  # the pool's cities (make_pool.py)
    else:
        cities = [r[0] for r in query("SELECT DISTINCT city FROM properties LIMIT 5")]
    texts = [f"2 nights in {cities[i % len(cities)]} for 2, under ${200 + 20 * (i % 5)}, wifi, kitchen" for i in range(n)]
    ws_lat: list[float] = []

    def run(text: str) -> str:
        status, t = http("POST", f"{API['ai']}/ai/requests", {"guest_id": gid, "request_text": text}, token)
        if status != 202:
            return ""
        try:
            import asyncio
            import websockets  # optional: pip install websockets

            async def listen():
                async with websockets.connect(f"ws://localhost:8007/ai/tasks/{t['task_id']}/stream?token={token}") as ws:
                    while True:
                        msg = json.loads(await asyncio.wait_for(ws.recv(), 60))
                        e = msg.get("event", msg)
                        if "timestamp" in e:
                            sent = time.mktime(time.strptime(e["timestamp"][:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone + float("0." + e["timestamp"][20:23])
                            ws_lat.append((time.time() - sent) * 1000)
                        if e.get("event_type") == "result.published":
                            return
            asyncio.run(listen())
        except Exception:  # noqa: BLE001  (no websockets package, or the stream closed)
            for _ in range(120):
                if http("GET", f"{API['ai']}/ai/results/{t['task_id']}", token=token)[0] == 200:
                    break
                time.sleep(0.5)
        return t["task_id"]

    with cf.ThreadPoolExecutor(5) as pool:
        tasks = [x for x in pool.map(run, texts) if x]
    db = mongo()

    def t(e):
        from datetime import datetime
        return datetime.fromisoformat(e["timestamp"].replace("Z", "+00:00")).timestamp() * 1000

    rows = []
    for task_id in tasks:
        task = db.ai_tasks.find_one({"task_id": task_id}) or {}
        ev = list(db.ai_events.find({"task_id": task_id}).sort("seq", 1))
        if not ev or not task:
            continue
        from datetime import datetime
        start = datetime.fromisoformat(task["created_datetime"].replace("Z", "+00:00")).timestamp() * 1000
        first = lambda kind: next((t(e) - start for e in ev if e["event_type"] == kind), None)  # noqa: E731
        rows.append({"task_id": task_id, "first_agent_update_ms": first("opinion.published"), "challenge_ms": first("challenge.issued"),
                     "verdict_ms": first("result.published")})
    summary = {}
    for k in ("first_agent_update_ms", "challenge_ms", "verdict_ms"):
        v = sorted(r[k] for r in rows if r[k] is not None)
        summary[k] = {"n": len(v), "mean": round(sum(v) / len(v), 1), "p95": round(v[int(0.95 * (len(v) - 1))], 1), "max": round(v[-1], 1)} if v else None
    ws = sorted(ws_lat)
    summary["websocket_delivery_ms"] = {"n": len(ws), "mean": round(sum(ws) / len(ws), 1), "p95": round(ws[int(0.95 * (len(ws) - 1))], 1)} if ws else "not measured (pip install websockets)"
    statuses: dict[str, int] = {}
    for task_id in tasks:
        st = (db.ai_tasks.find_one({"task_id": task_id}) or {}).get("status", "missing")
        statuses[st] = statuses.get(st, 0) + 1
    name = "ai_timings_eval_pool" if AI_POOL == "eval" else "ai_timings"
    save(name, {"listings": "xenia_eval (240)" if AI_POOL == "eval" else "xenia_perf (10,000)", "debates": len(rows),
                "task_status": statuses, "summary": summary, "rows": rows})


def restore() -> None:
    compose(None, "up", "-d")
    print("Back on the demo settings (xenia). xenia_perf is kept for the next run.")


def report() -> None:
    sys.path.insert(0, str(HERE))
    import analyze
    analyze.main()


def all_experiments() -> None:
    try:
        for step in (slide5, search_sweep, indexes, search_strategy, booking_e2e, kafka_scaling, recovery, ai_timings):
            step()
    finally:
        restore()
    report()


if __name__ == "__main__":
    steps = {"setup": setup, "slide5": slide5, "search-sweep": search_sweep, "indexes": indexes, "search-strategy": search_strategy,
             "booking-e2e": booking_e2e, "kafka-scaling": kafka_scaling, "recovery": recovery, "ai-timings": ai_timings,
             "all": all_experiments, "report": report, "restore": restore, "config": lambda: switch(sys.argv[2])}
    if len(sys.argv) < 2 or sys.argv[1] not in steps:
        sys.exit(__doc__)
    steps[sys.argv[1]]()
