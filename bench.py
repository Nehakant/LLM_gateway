import argparse, asyncio, os, subprocess, time, uuid
from collections import Counter
import httpx

BASE = os.getenv("GATEWAY_URL", "http://localhost:8000")
URL = BASE + "/v1/chat/completions"


def compose(*args):
    return subprocess.run(["docker", "compose", *args], capture_output=True, text=True)


async def call(client, key, model, content, temp=0.7, max_tokens=16):
    t = time.perf_counter()
    try:
        r = await client.post(
            URL,
            json={"model": model, "temperature": temp, "max_tokens": max_tokens,
                  "messages": [{"role": "user", "content": content}]},
            headers={"Authorization": f"Bearer {key}"},
        )
        try:
            data = r.json()
        except Exception:
            data = {}
        return r.status_code, (time.perf_counter() - t) * 1000, data, r.headers.get("x-request-id")
    except Exception:
        return "exc", (time.perf_counter() - t) * 1000, {}, None


async def burst(key, model, total, conc, temp=0.7, max_tokens=16, short=False):
    sem = asyncio.Semaphore(conc)
    async with httpx.AsyncClient(timeout=60, limits=httpx.Limits(max_connections=conc)) as c:
        async def one(i):
            async with sem:
                text = f"hi {i}" if short else f"hello {i} {uuid.uuid4().hex[:6]}"
                return await call(c, key, model, text, temp, max_tokens)
        t0 = time.perf_counter()
        res = await asyncio.gather(*(one(i) for i in range(total)))
        return res, time.perf_counter() - t0


def stats(res, dt=None):
    lat = sorted(r[1] for r in res)
    q = lambda p: lat[min(len(lat) - 1, int(len(lat) * p))]
    codes = Counter(r[0] for r in res)
    line = f"p50={q(.5):.0f}ms p95={q(.95):.0f}ms p99={q(.99):.0f}ms codes={dict(codes)}"
    if dt:
        line = f"rps={len(res)/dt:.0f} " + line
    return codes, q(.5), line


def verdict(ok, text):
    print(("PASS  " if ok else "FAIL  ") + text)


def warn_429(codes):
    if codes.get(429):
        print("  note: got 429s. Restart the gateway with RATE_LIMIT_PER_MINUTE=100000 for this test.")


# 1. Provider outage and fallback
async def t_fallback(a):
    n = a.total
    direct, dt1 = await burst(a.key, "fake/echo", n, 20)
    fb, dt2 = await burst(a.key, "fake/error-backup", n, 20)
    c1, p1, l1 = stats(direct, dt1)
    c2, p2, l2 = stats(fb, dt2)
    served = Counter(r[2].get("model") for r in fb if r[0] == 200)
    print("direct  fake/echo        :", l1)
    print("fallback fake/error-backup:", l2)
    print("answered by:", dict(served))
    warn_429(c2)
    verdict(c2.get(200, 0) == n and set(served) == {"fake/echo"},
            f"success {c2.get(200,0)}/{n} with the primary always failing")
    print(f"extra latency from retries and fallback (p50): {p2 - p1:.0f} ms")


# 2. Multi-tenant isolation
def redis_keys():
    out = compose("exec", "-T", "redis", "redis-cli", "--scan", "--pattern", "cache:*")
    return set(out.stdout.split())


async def t_isolation(a):
    prompt = f"isolation test {uuid.uuid4().hex}"
    before = redis_keys()
    async with httpx.AsyncClient(timeout=30) as c:
        ra = await call(c, a.key, "fake/echo", prompt, temp=0)
        rb = await call(c, a.key_b, "fake/echo", prompt, temp=0)
    new = redis_keys() - before
    print("cache keys created by the same prompt from two users:", sorted(new))
    verdict(ra[0] == 200 and rb[0] == 200 and len(new) == 2,
            "each user got their own cache entry (2 keys, different user ids)")

    res, _ = await burst(a.key, "fake/echo", 90, 30)
    ca = Counter(r[0] for r in res)
    async with httpx.AsyncClient(timeout=30) as c:
        rb2 = await call(c, a.key_b, "fake/echo", "after A is limited")
    print("user A burst of 90:", dict(ca))
    verdict(ca.get(429, 0) > 0 and rb2[0] == 200,
            f"A was rate limited ({ca.get(429,0)} x 429) but B still got {rb2[0]}")
    if ca.get(429, 0) == 0:
        print("  note: A never hit 429. Run this test with RATE_LIMIT_PER_MINUTE=60.")


# 3. Budget race condition
async def t_budget(a):
    res, _ = await burst(a.key, "fake/priced", a.total, a.total, max_tokens=2, short=True)
    codes = Counter(r[0] for r in res)
    spent = 0.0
    for status, _, data, _ in res:
        if status == 200:
            u = data.get("usage", {})
            spent += (u.get("input_tokens", 0) + u.get("output_tokens", 0)) * 10000 / 1e6
    print("status codes:", dict(codes))
    print(f"spent (from response usage): ${spent:.4f}   budget: ${a.budget:.4f}")
    verdict(spent <= a.budget + 1e-9, "total spend never exceeded the budget")
    verdict(codes.get(402, 0) > 0, f"requests over the budget were refused ({codes.get(402,0)} x 402)")
    print("also check Postgres:  SELECT sum(cost_usd) FROM requests WHERE status='ok' AND user_id=<that user>;")


# 4. Dependency failure matrix
async def t_deps(a):
    rows = []
    for svc in ("redis", "postgres", "jaeger"):
        compose("stop", svc)
        time.sleep(2)
        res, _ = await burst(a.key, "fake/echo", 20, 5)
        codes, _, line = stats(res)
        rows.append((svc, dict(codes)))
        compose("start", svc)
        time.sleep(8)
    print("\nDependency down -> status codes of 20 requests")
    for svc, codes in rows:
        print(f"  {svc:9} {codes}")
    print("\nExpected: redis -> 200 (fail open) | postgres -> 503 (fail closed) | jaeger -> 200")
    d = dict(rows)
    verdict(set(d["redis"]) == {200}, "Redis down: requests still served")
    verdict(set(d["postgres"]) == {503}, "Postgres down: refused with 503, never let through")
    verdict(set(d["jaeger"]) == {200}, "Jaeger down: no effect on requests")


# 5. End-to-end debugging
async def t_debug(a):
    async with httpx.AsyncClient(timeout=30) as c:
        status, ms, data, hdr = await call(c, a.key, "fake/error", "debug me")
    rid = (data.get("error") or {}).get("request_id") or hdr
    print("status:", status, " body:", data, " X-Request-ID:", hdr)
    time.sleep(2)
    sql = f"SELECT request_id, model, status, attempts, latency_ms FROM requests WHERE request_id='{rid}';"
    out = compose("exec", "-T", "postgres", "psql", "-U", "gateway", "-d", "gateway", "-c", sql)
    print(out.stdout or out.stderr)
    m = httpx.get(BASE + "/metrics").text
    print("metrics lines:")
    for line in m.splitlines():
        if line.startswith("gateway_provider_failures_total") or line.startswith("gateway_http_responses_total"):
            print("  ", line)
    print(f"Now open http://localhost:16686 (Jaeger), pick the gateway service, search for {rid}.")
    verdict(rid is not None and rid in out.stdout, "the same request id appears in the response, the DB row and (check) Jaeger")


# 6. Load testing
async def t_load(a):
    print(f"model={a.model}  requests per level={a.total}")
    for conc in (10, 50, 100, 200):
        res, dt = await burst(a.key, a.model, a.total, conc)
        codes, _, line = stats(res, dt)
        print(f"concurrency={conc:<4}", line)
        warn_429(codes)


TESTS = {"fallback": t_fallback, "isolation": t_isolation, "budget": t_budget,
         "deps": t_deps, "debug": t_debug, "load": t_load}

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("test", choices=TESTS)
    p.add_argument("--key", required=True)
    p.add_argument("--key-b")
    p.add_argument("--budget", type=float, default=0.20)
    p.add_argument("--total", type=int, default=500)
    p.add_argument("--model", default="fake/echo")
    args = p.parse_args()
    asyncio.run(TESTS[args.test](args))
