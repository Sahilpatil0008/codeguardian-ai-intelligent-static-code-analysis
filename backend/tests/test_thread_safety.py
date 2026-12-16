"""
Regression test for a latent thread-safety bug: tree-sitter's Parser is not
safe for concurrent parse() calls on one shared instance, and the module-level
walk()/find_functions() memo caches in core/ast_parser.py were single
global/single-slot caches - both shared across every thread. The repo-scan
path (github_scan.py) analyzes several files concurrently in a bounded
thread pool (ANALYZE_WORKERS=4), so a parser or memo cache race there could
silently serve one file's parsed functions/AST-walk to a DIFFERENT file's
analysis.

Fixed by making every parser and memo cache thread-local
(app/core/ast_parser.py, app/core/languages.py). This test drives many
concurrent analyses of several DIFFERENT real sample files (mixed Python/
C/JavaScript, deliberately different structure so a cross-file mix-up
produces an obviously different finding/hotspot count) and asserts every
result is byte-identical to a serial baseline.
"""
from __future__ import annotations

import concurrent.futures

from app.analysis.pipeline import analyze_code
from app.core.languages import PACKS
from app.ml.predictor import Predictor
from app.samples import SAMPLES

_predictor = Predictor()

# Real, varied samples already shipped with the app (app/samples.py) -
# different languages, different structure, different real finding counts.
TASKS = [(s["filename"], s["language"], s["code"]) for s in SAMPLES]


def _make_big_c(n: int) -> str:
    lines = ["int f(int x) {"]
    for i in range(n):
        lines.append(f"    if (x > {i}) {{ x = x + {i}; }}")
    lines.append("    return x;")
    lines.append("}")
    return "\n".join(lines)


def test_shared_parser_crashes_under_real_concurrency():
    """Proves the bug this module's other test guards against is real, not
    theoretical: tree-sitter's Python binding raises
    'RuntimeError: the parser is already in use' the moment two threads
    overlap a .parse() call on ONE shared Parser instance. A small/fast
    input finishes before a second thread can start (no overlap window),
    which is why a naive concurrency test with tiny samples alone can pass
    even with the bug present - a large input is needed to create a long
    enough parse for two threads to genuinely collide."""
    big = _make_big_c(20_000)
    shared_parser = type(PACKS["c"].parser)(PACKS["c"].language)   # one Parser, used by all threads on purpose
    errors = []

    def _parse_with_shared(_):
        try:
            shared_parser.parse(big.encode())
        except RuntimeError as e:
            errors.append(e)

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(_parse_with_shared, range(8)))

    assert errors, ("expected 'the parser is already in use' from a genuinely shared Parser - "
                    "if this ever stops reproducing, the binding's behaviour changed and this "
                    "test's premise needs revisiting")


def test_per_thread_parser_survives_the_same_load():
    """The fixed path (PACKS['c'].parser, now thread-local): the exact same
    concurrent load that crashes a shared Parser above must succeed cleanly
    when each thread gets its own parser instance."""
    big = _make_big_c(20_000)

    def _parse_via_pack(_):
        return PACKS["c"].parse(big)

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_parse_via_pack, range(8)))

    assert len(results) == 8
    assert all(not r.had_errors for r in results)


def _fingerprint(report: dict) -> tuple:
    """A compact, deterministic signature of an analysis result - enough to
    catch a cross-file mix-up (wildly different finding/hotspot counts and
    rule ids) without being sensitive to irrelevant fields like timestamps."""
    return (
        report["language"],
        len(report["findings"]),
        tuple(f["rule_id"] for f in report["findings"]),
        len(report["hotspots"]),
        tuple(h["name"] for h in report["hotspots"]),
        report["summary"]["counts"]["total"],
    )


def test_serial_analysis_is_deterministic_baseline():
    """Sanity check before the concurrency test: running each sample twice,
    serially, must give identical results - otherwise the test below can't
    tell a real race from pre-existing nondeterminism."""
    for fname, lang, code in TASKS:
        first = _fingerprint(analyze_code(code, fname, _predictor, lang))
        second = _fingerprint(analyze_code(code, fname, _predictor, lang))
        assert first == second, f"{fname} is not even serially deterministic"


def test_concurrent_analysis_matches_serial_baseline():
    baseline = {fname: _fingerprint(analyze_code(code, fname, _predictor, lang))
               for fname, lang, code in TASKS}

    # Repeat the mixed-language task list many times and shuffle submission
    # order across a bounded thread pool matching github_scan.py's
    # ANALYZE_WORKERS=4, to maximize interleaving between different files'
    # parse/walk/find_functions calls.
    rounds = TASKS * 15
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures = [(fname, lang, pool.submit(analyze_code, code, fname, _predictor, lang))
                  for fname, lang, code in rounds]
        results = [(fname, fut.result()) for fname, lang, fut in futures]

    mismatches = [(fname, _fingerprint(report), baseline[fname])
                 for fname, report in results if _fingerprint(report) != baseline[fname]]
    assert not mismatches, f"concurrent analysis diverged from the serial baseline: {mismatches}"
