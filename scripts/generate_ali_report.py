"""Run Ali's verification checks and write an evidence report.

    python scripts/generate_ali_report.py            # tests + coverage + ruff + OpenAPI check
    python scripts/generate_ali_report.py --quick    # skip coverage

Writes ``docs/ali/evidence/ali_report_<UTC timestamp>.md``. Every number in the report is parsed from
the output of the commands it ran; nothing is filled in by hand. Exit code 1 if any check failed.
"""

from __future__ import annotations

import argparse
import json
import platform
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs" / "ali" / "evidence"


def run(cmd: list[str], timeout: int = 1800) -> tuple[int, str]:
    proc = subprocess.run(cmd, check=False, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return proc.returncode, proc.stdout + proc.stderr


def coverage_summary(path: Path) -> dict[str, float]:
    data = json.loads(path.read_text(encoding="utf-8"))
    groups: dict[str, list[int]] = {}
    for name, info in data["files"].items():
        top = name.replace("\\", "/").split("/")[0]
        key = "backend/app" if top == "backend" else top
        bucket = groups.setdefault(key, [0, 0])
        bucket[0] += info["summary"]["num_statements"]
        bucket[1] += info["summary"]["covered_lines"]
    result = {k: round(100 * c / n, 1) for k, (n, c) in groups.items() if n}
    result["total"] = round(data["totals"]["percent_covered"], 1)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--quick", action="store_true")
    args = parser.parse_args(argv)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    py = sys.executable
    checks: list[tuple[str, bool, str]] = []

    cov_json = EVIDENCE / "coverage.json"
    test_cmd = [py, "-m", "pytest", "-q"] + ([] if args.quick else ["--cov", f"--cov-report=json:{cov_json}"])
    code, out = run(test_cmd)
    summary = next((line for line in reversed(out.splitlines()) if re.search(r"\d+ (passed|failed)", line)), "no summary")
    checks.append(("pytest", code == 0, summary.strip("= ")))

    coverage = coverage_summary(cov_json) if not args.quick and code in (0, 1) and cov_json.exists() else None

    code, out = run([py, "-m", "ruff", "check", "backend/app", "frontend", "scripts", "tests"])
    checks.append(("ruff", code == 0, out.strip().splitlines()[-1] if out.strip() else ""))

    code, out = run([py, "scripts/generate_openapi.py", "--check"])
    checks.append(("openapi up to date", code == 0, out.strip()))

    perf = sorted(EVIDENCE.glob("perf*.json"))
    lines = [
        f"# Ali verification report — {stamp}",
        "",
        f"Machine: {platform.system()} {platform.release()} · Python {platform.python_version()} · CPUs {__import__('os').cpu_count()}",
        "",
        "| Check | Result | Detail |",
        "|-------|--------|--------|",
        *[f"| {name} | {'PASS' if ok else 'FAIL'} | {detail.replace('|', '/')} |" for name, ok, detail in checks],
        "",
    ]
    if coverage:
        lines += ["## Coverage (measured)", "", *[f"- {k}: {v}%" for k, v in coverage.items()], ""]
    if perf:
        report = json.loads(perf[-1].read_text(encoding="utf-8"))
        lines += [f"## Latest performance measurement ({perf[-1].name}, {report['measured_at']})", ""]
        lines += [f"- `{r['path']}` p50 {r['p50_ms']} ms · p95 {r['p95_ms']} ms · max {r['max_ms']} ms · errors {r['error_rate']:.1%}" for r in report["results"]]
        lines += ["", f"Target p95 < 300 ms met: {report['target_met']} (data: runs listed = {report['runs_listed']})", ""]
    lines += ["External verifications (real agent, real runs, real backup, F-07) are tracked in docs/ali/implementation_status.md."]
    out_path = EVIDENCE / f"ali_report_{stamp}.md"
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {out_path.relative_to(ROOT)}")
    for name, ok, detail in checks:
        print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}")
    return 0 if all(ok for _, ok, _ in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
