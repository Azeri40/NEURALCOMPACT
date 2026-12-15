"""Measure API latency (PDF target: p95 < 300 ms for ordinary requests, agent excluded).

    python scripts/perf_test.py --base-url http://127.0.0.1:8000 --requests 200 --concurrency 4

Writes a JSON report (``--out``) with hardware, settings and p50/p95/max/error rate per endpoint.
Uses only read-only GET requests.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import httpx


def percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, round(q * (len(ordered) - 1))))
    return ordered[index]


def measure(client: httpx.Client, path: str, n: int, concurrency: int, warmup: int) -> dict:
    for _ in range(warmup):
        client.get(path)

    def one(_: int) -> tuple[float, bool]:
        start = time.perf_counter()
        try:
            ok = client.get(path).status_code == 200
        except httpx.HTTPError:
            ok = False
        return (time.perf_counter() - start) * 1000, ok

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        results = list(pool.map(one, range(n)))
    latencies = [ms for ms, _ in results]
    errors = sum(not ok for _, ok in results)
    return {
        "path": path, "requests": n, "concurrency": concurrency, "warmup": warmup,
        "p50_ms": round(statistics.median(latencies), 2), "p95_ms": round(percentile(latencies, 0.95), 2),
        "max_ms": round(max(latencies), 2), "error_rate": errors / n,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default=os.environ.get("API_BASE_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--requests", type=int, default=200)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--warmup", type=int, default=10)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    headers = {"Authorization": f"Bearer {os.environ['API_TOKEN']}"} if os.environ.get("API_TOKEN") else {}
    client = httpx.Client(base_url=args.base_url, headers=headers, timeout=30, limits=httpx.Limits(max_connections=args.concurrency * 2))
    runs = client.get("/runs", params={"limit": 200}).json()
    run_id = next((r["run_id"] for r in runs["items"] if r["status"] == "completed"), runs["items"][0]["run_id"] if runs["items"] else None)
    paths = ["/health", "/runs"] + ([f"/runs/{run_id}", f"/runs/{run_id}/metrics"] if run_id else [])
    results = [measure(client, p, args.requests, args.concurrency, args.warmup) for p in paths]
    report = {
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "base_url_host": httpx.URL(args.base_url).host,
        "hardware": {"machine": platform.machine(), "processor": platform.processor(), "system": f"{platform.system()} {platform.release()}",
                     "cpu_count": os.cpu_count(), "python": platform.python_version()},
        "runs_listed": runs["total"], "run_measured": run_id, "results": results,
        "target_p95_ms": 300, "target_met": all(r["p95_ms"] < 300 and r["error_rate"] == 0 for r in results),
    }
    for r in results:
        print(f"{r['path']:60} p50 {r['p50_ms']:7.1f} ms  p95 {r['p95_ms']:7.1f} ms  max {r['max_ms']:7.1f} ms  errors {r['error_rate']:.1%}")
    print("p95 < 300 ms target:", "MET" if report["target_met"] else "NOT MET")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0 if report["target_met"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
