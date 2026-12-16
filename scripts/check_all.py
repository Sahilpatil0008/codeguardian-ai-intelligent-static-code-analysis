#!/usr/bin/env python3
"""
CodeGuardian AI - one-command project health check.

Runs, in order:
  1. backend tests         (pytest, from backend/)
  2. frontend lint         (npm run lint, from frontend/)
  3. frontend unit tests   (npm test, Vitest, from frontend/)
  4. frontend build        (npm run build, from frontend/)

Prints a single pass/fail summary at the end and exits non-zero if any
step failed. Works on Windows, macOS and Linux (no bash-only scripting).

Usage:  python scripts/check_all.py
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
IS_WINDOWS = os.name == "nt"


def _backend_python() -> str:
    """Prefer backend/.venv if one exists, else fall back to this interpreter."""
    venv_python = BACKEND / ".venv" / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")
    if venv_python.exists():
        return str(venv_python)
    return sys.executable


def run_step(name: str, cmd: list[str], cwd: Path) -> tuple[bool, str]:
    print(f"\n==> {name}")
    print(f"    $ {' '.join(cmd)}   (cwd={cwd})")
    start = time.time()
    try:
        proc = subprocess.run(
            cmd, cwd=cwd, shell=IS_WINDOWS,
            capture_output=True, text=True,
        )
    except FileNotFoundError as e:
        print(f"    could not start: {e}")
        return False, str(e)
    elapsed = time.time() - start
    output = (proc.stdout or "") + (proc.stderr or "")
    tail = "\n".join(output.strip().splitlines()[-25:])
    print(tail)
    ok = proc.returncode == 0
    print(f"    {'PASS' if ok else 'FAIL'} in {elapsed:.1f}s")
    return ok, output


def main() -> int:
    results: list[tuple[str, bool]] = []

    ok, _ = run_step(
        "Backend tests (pytest)",
        [_backend_python(), "-m", "pytest", "-q"],
        BACKEND,
    )
    results.append(("Backend tests", ok))

    ok, _ = run_step(
        "Frontend lint (eslint)",
        ["npm", "run", "lint"],
        FRONTEND,
    )
    results.append(("Frontend lint", ok))

    ok, _ = run_step(
        "Frontend unit tests (vitest)",
        ["npm", "test"],
        FRONTEND,
    )
    results.append(("Frontend unit tests", ok))

    ok, _ = run_step(
        "Frontend build (vite build)",
        ["npm", "run", "build"],
        FRONTEND,
    )
    results.append(("Frontend build", ok))

    print("\n" + "=" * 44)
    print("SUMMARY")
    print("=" * 44)
    all_ok = True
    for name, ok in results:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
        all_ok = all_ok and ok
    print("=" * 44)
    print("OVERALL: " + ("PASS" if all_ok else "FAIL"))

    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
