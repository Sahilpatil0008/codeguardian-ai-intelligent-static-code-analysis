"""
CodeGuardian AI - CI/CD command line interface.

Scans files or whole directories and fails the build when the risk level
crosses a threshold - ready for GitHub Actions, GitLab CI, Jenkins, etc.

Usage:
    python -m app.cli scan src/ --fail-on HIGH
    python -m app.cli scan file1.py file2.c --format json
    python -m app.cli scan . --extensions .py,.js,.c

Exit codes: 0 = pass, 1 = threshold breached, 2 = error.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .analysis.pipeline import analyze_code
from .ml.predictor import Predictor

RANK = {"CRITICAL": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1}
COLOR = {"CRITICAL": "\033[91m", "HIGH": "\033[93m", "MEDIUM": "\033[94m", "LOW": "\033[92m", "OK": "\033[92m"}
RESET = "\033[0m"


def collect_files(targets: list[str], extensions: set[str]) -> list[Path]:
    out: list[Path] = []
    for t in targets:
        p = Path(t)
        if p.is_file():
            out.append(p)
        elif p.is_dir():
            for f in sorted(p.rglob("*")):
                if f.is_file() and f.suffix in extensions and "node_modules" not in f.parts and ".git" not in f.parts:
                    out.append(f)
    return out


def cmd_scan(args: argparse.Namespace) -> int:
    extensions = {e if e.startswith(".") else f".{e}" for e in args.extensions.split(",")}
    files = collect_files(args.paths, extensions)
    if not files:
        print("no matching source files found", file=sys.stderr)
        return 2

    import os
    # thresholds: CLI flags override environment config (no hard-coded limits)
    fail_on = args.fail_on or os.environ.get("CG_FAIL_ON", "CRITICAL")
    min_score = args.min_score if args.min_score is not None else int(os.environ.get("CG_MIN_SCORE", "0"))

    predictor = Predictor()
    threshold = RANK[fail_on.upper()]
    results = []
    sarif_results = []
    breached = False
    passed_files = 0

    for f in files:
        try:
            code = f.read_text(encoding="utf-8", errors="replace")
            report = analyze_code(code, f.name, predictor)
        except Exception as e:  # noqa: BLE001
            print(f"  {f}: analysis error: {e}", file=sys.stderr)
            continue
        risk = report["summary"]["risk_level"]
        c = report["summary"]["counts"]
        results.append({"file": str(f), "risk": risk, "counts": c,
                        "bug_probability": report["summary"]["bug_probability"],
                        "security_score": report["summary"]["security_score"],
                        "quality": report["quality"]["score"]})
        score = report["summary"]["security_score"]
        if RANK[risk] >= threshold or (min_score and score is not None and score < min_score):
            breached = True
        else:
            passed_files += 1
        sev_map = {"critical": "error", "high": "error", "medium": "warning", "low": "note"}
        for fd in report["findings"]:
            sarif_results.append({
                "ruleId": fd["rule_id"],
                "level": sev_map.get(fd["severity"], "note"),
                "message": {"text": f"{fd['title']} [{fd.get('cwe','')}] {fd.get('fix_summary','')}"},
                "locations": [{"physicalLocation": {
                    "artifactLocation": {"uri": str(f)},
                    "region": {"startLine": fd["line"]}}}],
            })

    if args.format == "json":
        print(json.dumps({"files": results, "breached": breached}, indent=2))
    elif args.format == "sarif":
        print(json.dumps({
            "$schema": "https://raw.githubusercontent.com/oasis-tcs/sarif-spec/master/Schemata/sarif-schema-2.1.0.json",
            "version": "2.1.0",
            "runs": [{"tool": {"driver": {"name": "CodeGuardian AI", "version": "2.0"}},
                      "results": sarif_results}],
        }, indent=2))
    else:
        print(f"\n\U0001f6e1  CodeGuardian AI scanned {len(results)} file(s)\n")
        for r in results:
            col = COLOR.get(r["risk"], "")
            findings = r["counts"]["total"]
            bug_p = "N/A" if r["bug_probability"] is None else f"{r['bug_probability']:.0%}"
            score_s = "N/A" if r["security_score"] is None else r["security_score"]
            quality_s = "N/A" if r["quality"] is None else r["quality"]
            print(f"  {col}[{r['risk']:<8}]{RESET} {r['file']:<50} {findings} finding(s)  score={score_s}  quality={quality_s}  P(bug)={bug_p}")
        print(f"\n  gate: fail-on={fail_on.upper()}" + (f", min-score={min_score}" if min_score else ""))
        print(f"  {passed_files}/{len(results)} files passed the gate")
        print(f"  {'\u274c BUILD BLOCKED - risk threshold breached' if breached else '\u2705 BUILD PASSED'}\n")

    return 1 if breached else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="codeguardian", description="CodeGuardian AI static analysis CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="scan files/directories")
    p_scan.add_argument("paths", nargs="+", help="files or directories")
    p_scan.add_argument("--fail-on", default="CRITICAL", choices=["LOW", "MEDIUM", "HIGH", "CRITICAL"],
                        help="fail when any file reaches this risk level (env: CG_FAIL_ON)")
    p_scan.add_argument("--min-score", type=int, default=None,
                        help="fail if any file's security score is below this (env: CG_MIN_SCORE)")
    p_scan.add_argument("--extensions", default=".py,.js,.mjs,.c,.h",
                        help="comma-separated extensions for directory scans")
    p_scan.add_argument("--format", default="table", choices=["table", "json", "sarif"])

    args = parser.parse_args(argv)
    if args.command == "scan":
        return cmd_scan(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
