"""API-compatibility check: the Java research-service against the former Python FastAPI backend.

Both must run on the same data (e.g. the development fixtures)::

    python scripts/compare_backends.py --python http://127.0.0.1:8000 --java http://127.0.0.1:8083

Every endpoint of the contract is requested from both; JSON bodies are compared after removing
values that legitimately differ (request ids, generation timestamps, version, datetime spelling).
Exit code 0 means every compared response is identical.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime

import httpx

VOLATILE_KEYS = {"request_id", "generated_at", "created_at_server", "version"}
# The Java service rejects encoded path separators before routing (400) where FastAPI answered 404.
EXPECTED_STATUS = {"/runs/..%2Fetc": {(404, 400)}}
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})?$")


def normalize(value, path=""):
    if isinstance(value, dict):
        return {k: normalize(v, f"{path}.{k}") for k, v in sorted(value.items()) if k not in VOLATILE_KEYS}
    if isinstance(value, list):
        return [normalize(v, path) for v in value]
    if isinstance(value, str) and ISO.match(value):
        try:
            return round(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp(), 3)
        except ValueError:
            return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if path.endswith(".duration_s") and isinstance(value, float):
        return round(value)  # running jobs: the clock moves between the two requests
    return value


def diff(a, b, path="$", out=None, limit=12):
    out = [] if out is None else out
    if len(out) >= limit:
        return out
    if isinstance(a, dict) and isinstance(b, dict):
        for key in sorted(set(a) | set(b)):
            if key not in a or key not in b:
                out.append(f"{path}.{key}: only in {'java' if key in b else 'python'}")
            else:
                diff(a[key], b[key], f"{path}.{key}", out, limit)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append(f"{path}: length {len(a)} (python) != {len(b)} (java)")
        for i, (x, y) in enumerate(zip(a, b, strict=False)):
            diff(x, y, f"{path}[{i}]", out, limit)
    elif a != b:
        out.append(f"{path}: {json.dumps(a)[:120]} (python) != {json.dumps(b)[:120]} (java)")
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--python", default="http://127.0.0.1:8000")
    parser.add_argument("--java", default="http://127.0.0.1:8083")
    args = parser.parse_args()
    py, jv = httpx.Client(base_url=args.python, timeout=30), httpx.Client(base_url=args.java, timeout=30)

    runs = py.get("/runs", params={"limit": 200}).json()["items"]
    run_ids = [r["run_id"] for r in runs]
    requests: list[tuple[str, str, dict | None]] = [
        ("GET", "/health", None), ("GET", "/runs", None), ("GET", "/runs?status=completed&sort=run_id&order=asc", None),
        ("GET", "/runs?template=finfet_n&limit=2&offset=1", None), ("GET", "/runs?q=mlp", None),
        ("GET", "/templates", None), ("GET", "/jobs", None), ("GET", "/jobs/budget", None),
        ("GET", "/runs/does-not-exist", None), ("GET", "/runs/..%2Fetc", None), ("GET", "/templates/finfet_n", None),
        ("GET", "/templates/rram_qs", None), ("GET", "/templates/broken_tpl", None), ("GET", "/templates/nope", None),
        ("POST", "/runs/compare", {"run_ids": run_ids[:3]}), ("POST", "/runs/compare", {"run_ids": [run_ids[0]]}),
        ("POST", "/runs/compare", {"run_ids": [run_ids[0], run_ids[0]]}),
        ("POST", "/chat", {"question": "Which runs are completed?", "client_request_id": "compat-check-0001"}),
        ("POST", "/chat", {"question": ""}), ("POST", "/chat", {"question": "x", "unexpected": 1}),
        ("POST", "/runs/" + run_ids[0] + "/cancel", {"reason": "compat check"}),
    ]
    for run_id in run_ids:
        for suffix in ("", "/config", "/loss", "/metrics", "/physics", "/benchmark", "/simulation", "/artifacts", "/replay"):
            requests.append(("GET", f"/runs/{run_id}{suffix}", None))
        requests += [("GET", f"/runs/{run_id}/table/curves/iv_transfer.csv", None),
                     ("GET", f"/runs/{run_id}/artifacts/../meta.json", None),
                     ("GET", f"/runs/{run_id}/artifacts/checkpoints/best.pt", None),
                     ("GET", f"/runs/{run_id}/artifacts/meta.json", None)]

    failures = 0
    for method, path, body in requests:
        a = py.request(method, path, json=body)
        b = jv.request(method, path, json=body)
        label = f"{method} {path}"
        if (a.status_code, b.status_code) in EXPECTED_STATUS.get(path, ()):
            print(f"ok   {label}: {a.status_code} (python) vs {b.status_code} (java) — documented, stricter")
            continue
        if a.status_code != b.status_code:
            failures += 1
            print(f"FAIL {label}: status {a.status_code} (python) != {b.status_code} (java)")
            continue
        if "json" not in a.headers.get("content-type", ""):
            same = a.content == b.content
            print(("ok   " if same else "FAIL ") + label + ("" if same else ": bytes differ"))
            failures += 0 if same else 1
            continue
        ja, jb = normalize(a.json()), normalize(b.json())
        if path == "/health" or "/chat" == path:
            ja.pop("created_at", None), jb.pop("created_at", None)
            for d in (ja, jb):
                d.pop("service", None)
        if a.status_code >= 400:  # compare the stable part of errors only
            ja, jb = ja["error"]["code"], jb["error"]["code"]
        problems = diff(ja, jb)
        if problems:
            failures += 1
            print(f"FAIL {label}")
            for p in problems:
                print("     " + p)
        else:
            print(f"ok   {label} [{a.status_code}]")
    print(f"\n{len(requests) - failures}/{len(requests)} responses identical")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
