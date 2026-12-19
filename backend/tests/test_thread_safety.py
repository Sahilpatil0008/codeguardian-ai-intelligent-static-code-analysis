"""
Regression test for a latent thread-safety bug: tree-sitter's Parser was not
safe for concurrent parse() calls on one shared instance on the tree-sitter
version this project originally shipped against, and the module-level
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

Note (2026-12): `test_shared_parser_no_longer_crashes_but_sharing_is_still_wrong`
below has, over time, seen tree-sitter's own concurrency guard behave
DIFFERENTLY across versions resolved by `requirements.txt`'s unbounded
`tree-sitter>=0.23` pin - 0.26.0 silently serialized concurrent calls on a
shared Parser (no exception, correct results, just slower); 0.27.0 (current,
re-verified during Phase 8) went back to raising `RuntimeError('the parser
is already in use')` immediately. Both are safe, non-corrupting outcomes
for an adversarial probe that shares a Parser on purpose - this project's
OWN code never shares a parser across threads (PACKS[lang].parser is
thread-local), so neither behaviour affects production. The test below
asserts the actual invariant that matters (no silent, wrong result) rather
than pinning to whichever of the two safe behaviours one specific
tree-sitter release happens to exhibit, so a future tree-sitter release
flipping this again won't need this test rewritten a third time.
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


def test_shared_parser_no_longer_crashes_but_sharing_is_still_wrong():
    """Proof that sharing ONE Parser instance across threads is not a safe
    pattern - which is exactly why production code never does it
    (PACKS[lang].parser is thread-local; see the next test).

    tree-sitter's OWN concurrency guard has behaved differently across the
    versions this project's unbounded `tree-sitter>=0.23` pin has resolved
    to over time: observed raising `RuntimeError('the parser is already in
    use')` immediately (older and current/0.27.0 behaviour, re-verified
    during Phase 8), and separately observed silently serializing calls
    instead (0.26.0, no exception, correct but slower) - both equally
    "safe" from a correctness standpoint, in the sense that neither
    produces a silently WRONG result. This test accepts either, because
    pinning the assertion to whichever one a specific tree-sitter release
    happens to do would make this test flaky across routine dependency
    updates for a behaviour this project's own code doesn't rely on either
    way. The one thing that would be a genuine regression - 8 threads
    sharing a parser producing DIFFERENT (silently corrupted) results with
    no error at all - is what's actually asserted below."""
    big = _make_big_c(20_000)
    shared_parser = type(PACKS["c"].parser)(PACKS["c"].language)   # one Parser, used by all threads on purpose
    errors = []
    child_counts = []

    def _parse_with_shared(_):
        try:
            tree = shared_parser.parse(big.encode())
            child_counts.append(tree.root_node.child_count)
        except RuntimeError as e:
            errors.append(e)

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(_parse_with_shared, range(8)))

    assert len(errors) + len(child_counts) == 8, "every call must either raise or return - none silently lost"
    assert len(set(child_counts)) <= 1, (
        f"a non-crashing but silently WRONG result from sharing one parser would be worse than a "
        f"loud RuntimeError - got {len(set(child_counts))} distinct child_counts across "
        f"{len(child_counts)} non-raising calls: {child_counts}"
    )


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
