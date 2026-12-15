"""Smoke-test a running backend over HTTP (no GPU, no training, read-only calls).

    python scripts/smoke_test.py --base-url http://127.0.0.1:8000
"""

from __future__ import annotations

import argparse
import os
import sys

import httpx


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=os.environ.get("API_BASE_URL", "http://127.0.0.1:8000"))
    args = parser.parse_args(argv)
    headers = {"Authorization": f"Bearer {os.environ['API_TOKEN']}"} if os.environ.get("API_TOKEN") else {}
    client = httpx.Client(base_url=args.base_url, headers=headers, timeout=15)
    failures = 0

    def check(method: str, path: str, expect: tuple[int, ...] = (200,), **kwargs) -> httpx.Response | None:
        nonlocal failures
        try:
            response = client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            print(f"FAIL {method} {path}: {type(exc).__name__}")
            failures += 1
            return None
        ok = response.status_code in expect
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'} {method} {path} -> {response.status_code} ({response.elapsed.total_seconds() * 1000:.0f} ms)")
        return response

    for path in ("/health", "/ready", "/capabilities", "/templates", "/jobs/budget"):
        check("GET", path)
    check("GET", "/jobs", (200, 503))
    runs = check("GET", "/runs")
    items = runs.json()["items"] if runs is not None and runs.status_code == 200 else []
    print(f"     {len(items)} run(s) listed")
    if items:
        run_id = items[0]["run_id"]
        for suffix in ("", "/config", "/loss", "/metrics", "/physics", "/benchmark", "/simulation", "/artifacts"):
            check("GET", f"/runs/{run_id}{suffix}")
        completed = [r["run_id"] for r in items if r["status"] == "completed"]
        if completed:
            check("GET", f"/runs/{completed[0]}/replay")
        if len(items) >= 2:
            check("POST", "/runs/compare", json={"run_ids": [items[0]["run_id"], items[1]["run_id"]]})
    # Security probes must be rejected.
    check("GET", "/runs/..%2F..%2Fetc/metrics", (400, 404, 422))
    check("GET", "/runs/x/artifacts/..%2Fsecret", (400, 404, 422))
    check("GET", "/runs/does-not-exist-123", (404,))
    print("Smoke test", "PASSED" if not failures else f"FAILED ({failures})")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
