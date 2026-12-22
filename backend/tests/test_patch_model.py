"""
Phase 4: the verified repair engine's formal patch exchange format
(PatchHunk), local-context extraction, overlap detection, and the
PatchProposer seam a future LLM-based proposer plugs into.

The core safety property under test: a PatchProposer - deterministic today,
possibly LLM-based later - can return ANYTHING (wrong line numbers, stale
text, a malformed object, None, an exception) and the pipeline must never
crash and must never mark that patch "verified".
"""
from __future__ import annotations

import pytest

from app.analysis.patch_model import (
    PatchHunk, LocalContext, PatchProposer, DeterministicProposer,
    extract_local_context, apply_patch_hunk, find_overlapping, apply_independent_patches,
)
from app.analysis.pipeline import analyze_code
from app.analysis.verify_fix import generate_and_verify


# ------------------------------------------------------------- apply_patch_hunk

def test_apply_patch_hunk_happy_path():
    code = "a = 1\nb = 2\nc = 3\n"
    hunk = PatchHunk(file="f.py", startLine=2, endLine=2, originalText="b = 2",
                     replacementText="b = 99", findingId="X:2")
    patched, reason = apply_patch_hunk(code, hunk)
    assert reason is None
    assert patched == "a = 1\nb = 99\nc = 3\n"


def test_apply_patch_hunk_rejects_out_of_bounds_lines():
    code = "a = 1\nb = 2\n"
    hunk = PatchHunk(file="f.py", startLine=50, endLine=52, originalText="x",
                     replacementText="y", findingId="X:50")
    patched, reason = apply_patch_hunk(code, hunk)
    assert patched is None
    assert "out of bounds" in reason


def test_apply_patch_hunk_rejects_end_before_start():
    code = "a = 1\nb = 2\n"
    hunk = PatchHunk(file="f.py", startLine=2, endLine=1, originalText="x",
                     replacementText="y", findingId="X:2")
    patched, reason = apply_patch_hunk(code, hunk)
    assert patched is None and reason


def test_apply_patch_hunk_rejects_stale_original_text():
    """The file no longer reads what the hunk claims - either it genuinely
    changed, or (in a batch) an earlier patch already touched these lines.
    Must be rejected, never silently applied over the wrong text."""
    code = "a = 1\nb = 2\nc = 3\n"
    hunk = PatchHunk(file="f.py", startLine=2, endLine=2, originalText="b = 999",
                     replacementText="b = 99", findingId="X:2")
    patched, reason = apply_patch_hunk(code, hunk)
    assert patched is None
    assert "no longer matches" in reason


def test_apply_patch_hunk_rejects_non_integer_line_numbers():
    code = "a = 1\n"
    hunk = PatchHunk(file="f.py", startLine="two", endLine=1, originalText="a = 1",
                     replacementText="a = 2", findingId="X:1")
    patched, reason = apply_patch_hunk(code, hunk)
    assert patched is None and "integers" in reason


def test_apply_patch_hunk_never_raises_on_garbage_replacement():
    code = "a = 1\n"
    hunk = PatchHunk(file="f.py", startLine=1, endLine=1, originalText="a = 1",
                     replacementText=None, findingId="X:1")   # malformed: None instead of str
    patched, reason = apply_patch_hunk(code, hunk)
    assert patched is not None and reason is None   # None replacementText -> treated as empty, not a crash


# ------------------------------------------------------------- local context

def test_extract_local_context_caps_size_on_a_huge_file():
    huge = "\n".join(f"x{i} = {i}" for i in range(100_000))
    ctx = extract_local_context(huge, 50_000, "python")
    assert ctx.total_lines == 100_000
    assert ctx.end_line - ctx.start_line + 1 <= 400
    assert len(ctx.text.splitlines()) <= 400


def test_extract_local_context_finds_the_enclosing_function():
    # Functions far enough apart that CONTEXT_PAD (20 lines) can't reach them -
    # otherwise a small fixture can't distinguish "found the enclosing
    # function" from "the pad happened to cover the whole tiny file".
    filler_before = "\n".join(f"# filler {i}" for i in range(40))
    filler_after = "\n".join(f"# filler {i}" for i in range(40))
    code = (
        f"import os\n\n"
        f"def helper():\n    pass\n\n{filler_before}\n\n"
        f"def target():\n    x = 1\n    y = 2   # the finding line\n    return x + y\n\n"
        f"{filler_after}\n\ndef other():\n    pass\n"
    )
    finding_line = code.splitlines().index("    y = 2   # the finding line") + 1
    ctx = extract_local_context(code, finding_line, "python")
    assert "def target():" in ctx.text
    assert "def helper():" not in ctx.text   # a different function, far away - not needed
    assert "def other():" not in ctx.text
    assert "import os" in ctx.import_header


# ------------------------------------------------------------- overlap detection

def test_find_overlapping_separates_independent_from_conflicting():
    a = PatchHunk(file="f.py", startLine=1, endLine=2, originalText="", replacementText="", findingId="A")
    b = PatchHunk(file="f.py", startLine=5, endLine=6, originalText="", replacementText="", findingId="B")
    c = PatchHunk(file="f.py", startLine=2, endLine=3, originalText="", replacementText="", findingId="C")  # overlaps a
    independent, conflicting = find_overlapping([a, b, c])
    assert independent == [a, b]
    assert conflicting == [c]


def test_apply_independent_patches_applies_bottom_to_top_without_coordinate_drift():
    code = "\n".join(f"line{i}" for i in range(1, 11))   # line1..line10
    top = PatchHunk(file="f.py", startLine=2, endLine=2, originalText="line2",
                    replacementText="line2\nline2b\nline2c", findingId="TOP")   # grows by 2 lines
    bottom = PatchHunk(file="f.py", startLine=8, endLine=8, originalText="line8",
                       replacementText="line8-fixed", findingId="BOTTOM")
    patched, applied, failed = apply_independent_patches(code, [top, bottom])
    assert not failed
    assert {h.findingId for h in applied} == {"TOP", "BOTTOM"}
    assert "line2b" in patched and "line2c" in patched
    assert "line8-fixed" in patched
    assert "line8\n" not in patched.replace("line8-fixed", "")  # original line8 text is gone, not duplicated


# ------------------------------------------------------------- DeterministicProposer

def test_deterministic_proposer_matches_the_legacy_apply_result():
    code = "import pickle\nx = pickle.loads(data)\n"
    report = analyze_code(code, "a.py")
    finding = next(f for f in report["findings"] if f["rule_id"] == "CG-S102")
    ctx = extract_local_context(code, finding["line"], "python")
    hunk = DeterministicProposer().propose(code, "a.py", "python", finding, ctx)
    assert hunk is not None
    patched, reason = apply_patch_hunk(code, hunk)
    assert reason is None
    assert "json.loads" in patched


def test_deterministic_proposer_returns_none_for_unfixable_rules():
    # division by the literal zero (CG-C101) has no registered fixer and
    # isn't expected to grow one - a reliable "still unfixable" anchor for
    # this test even as more rules (like CG-Q304/CG-Q305, Phase 10) gain
    # real fixers over time.
    code = "x = 1\nunused_variable = 2\ny = 5 / 0\n"
    report = analyze_code(code, "a.py")
    unfixable = [f for f in report["findings"] if f["rule_id"] not in
                ("CG-C110", "CG-S101", "CG-S102", "CG-S103", "CG-S104", "CG-S105",
                 "CG-S106", "CG-S107", "CG-S108", "CG-B201", "CG-B202", "CG-B203",
                 "CG-B204", "CG-B205", "CG-Q301", "CG-Q304", "CG-Q305")]
    if not unfixable:
        pytest.skip("no unfixable finding produced by this sample")
    finding = unfixable[0]
    ctx = extract_local_context(code, finding["line"], "python")
    hunk = DeterministicProposer().propose(code, "a.py", "python", finding, ctx)
    assert hunk is None


# ------------------------------------------------------------- malformed-proposer safety (the key Phase 4 guarantee)

class _FakeProposer(PatchProposer):
    def __init__(self, hunk_or_raiser):
        self._v = hunk_or_raiser

    def propose(self, code, filename, language, finding, context):
        if callable(self._v):
            return self._v(code, filename, language, finding, context)
        return self._v


def _sample():
    code = "import pickle\nx = pickle.loads(data)\n"
    report = analyze_code(code, "a.py")
    finding = next(f for f in report["findings"] if f["rule_id"] == "CG-S102")
    return code, finding


def test_fake_proposer_wrong_line_numbers_never_crashes_never_verifies():
    code, finding = _sample()
    bad_hunk = PatchHunk(file="a.py", startLine=9999, endLine=10000, originalText="whatever",
                         replacementText="whatever", findingId="CG-S102:2")
    result = generate_and_verify(code, "a.py", finding, "python", proposer=_FakeProposer(bad_hunk))
    assert result.status in ("REJECTED", "NEEDS_REVIEW")
    assert result.status != "VERIFIED" and result.status != "VERIFIED_WITH_WARNINGS"


def test_fake_proposer_text_that_does_not_match_never_crashes_never_verifies():
    code, finding = _sample()
    bad_hunk = PatchHunk(file="a.py", startLine=2, endLine=2, originalText="this is not the real line",
                         replacementText="x = json.loads(data)", findingId="CG-S102:2")
    result = generate_and_verify(code, "a.py", finding, "python", proposer=_FakeProposer(bad_hunk))
    assert result.status == "REJECTED"
    assert "could not be applied" in result.reasons[0].lower() or "could not be applied" in result.reasons[0]


def test_fake_proposer_returning_none_is_needs_review_not_a_crash():
    code, finding = _sample()
    result = generate_and_verify(code, "a.py", finding, "python", proposer=_FakeProposer(None))
    assert result.status == "NEEDS_REVIEW"


def test_fake_proposer_returning_a_malformed_object_never_crashes():
    """Not even a PatchHunk - some other garbage object entirely. The
    verification pipeline must catch this, not propagate an AttributeError
    up through the API."""
    code, finding = _sample()
    result = generate_and_verify(code, "a.py", finding, "python", proposer=_FakeProposer("not a patch hunk at all"))
    assert result.status in ("REJECTED", "NEEDS_REVIEW")


def test_fake_proposer_that_raises_is_handled_as_needs_review():
    code, finding = _sample()
    def boom(*a, **k):
        raise RuntimeError("proposer exploded")
    result = generate_and_verify(code, "a.py", finding, "python", proposer=_FakeProposer(boom))
    assert result.status == "NEEDS_REVIEW"


def test_fake_proposer_that_introduces_a_regression_is_rejected_not_verified():
    """A hunk that applies fine and matches text, but makes things WORSE
    (introduces a new high-severity finding) must be REJECTED, not VERIFIED -
    this is the regression-detection guarantee, exercised via an adversarial
    proposer instead of the deterministic engine."""
    code = "import pickle\nx = pickle.loads(data)\n"
    report = analyze_code(code, "a.py")
    finding = next(f for f in report["findings"] if f["rule_id"] == "CG-S102")
    # "fixes" the pickle call by introducing eval() - trades one critical
    # finding for another, must never be accepted
    regressive = PatchHunk(file="a.py", startLine=2, endLine=2, originalText="x = pickle.loads(data)",
                           replacementText="x = eval(data)", findingId="CG-S102:2")
    result = generate_and_verify(code, "a.py", finding, "python", proposer=_FakeProposer(regressive))
    assert result.status == "REJECTED"
    assert any("new" in r.lower() for r in result.reasons)
