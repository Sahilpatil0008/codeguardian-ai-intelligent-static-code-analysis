"""
CodeGuardian AI - formal patch exchange format + PatchProposer interface
(Phase 4: verified repair engine).

Every patch - deterministic today, LLM-based in a later phase - is reduced
to one PatchHunk before it is ever applied or verified:

    PatchHunk(file, startLine, endLine, originalText, replacementText,
             findingId, confidence)

This is the ONE boundary every proposer must cross. A malformed, stale or
hallucinated hunk (wrong line numbers, text that no longer matches the
file, line numbers outside the file) is rejected by apply_patch_hunk()
before a single character of the real source is touched - it never raises,
and it never reports success. This is what makes a future LLM-based
proposer safe to plug in: it can return garbage and the worst outcome is
"candidate, not verified", never a crash and never a false "verified".

Local-context extraction (extract_local_context) is what lets this work on
a 100,000-line file: every proposer - deterministic or LLM - is handed a
bounded slice (the enclosing function, or a fixed window, plus the file's
import header), never the whole source.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from ..core.languages import PACKS
from .repair import Patch, generate_patch

MAX_CONTEXT_LINES = 400
CONTEXT_PAD = 20
HEADER_SCAN_LINES = 40


@dataclass
class PatchHunk:
    """The one patch shape every proposer (deterministic today, LLM later)
    must produce. Line numbers are 1-based and inclusive, in the ORIGINAL
    file's coordinates - never re-numbered after a shift."""
    file: str
    startLine: int
    endLine: int
    originalText: str
    replacementText: str
    findingId: str
    confidence: str = "HIGH"   # HIGH (deterministic) | MEDIUM | LOW
    description: str = ""     # not part of the spec'd 7-field shape - excluded from to_dict()

    def to_dict(self) -> dict:
        return {
            "file": self.file, "startLine": self.startLine, "endLine": self.endLine,
            "originalText": self.originalText, "replacementText": self.replacementText,
            "findingId": self.findingId, "confidence": self.confidence,
        }

    def overlaps(self, other: "PatchHunk") -> bool:
        return self.startLine <= other.endLine and other.startLine <= self.endLine


@dataclass
class LocalContext:
    """A bounded slice of a (possibly huge) file - what a proposer actually
    sees. `text` never exceeds MAX_CONTEXT_LINES regardless of file size."""
    text: str
    start_line: int
    end_line: int
    import_header: str
    total_lines: int


def _looks_like_import(line: str, language: str) -> bool:
    s = line.strip()
    if not s:
        return True
    if language == "python":
        return s.startswith(("import ", "from "))
    if language == "javascript":
        return s.startswith(("import ", "export ")) or "require(" in s
    if language == "c":
        return s.startswith(("#include", "#define"))
    return False


def extract_local_context(code: str, line: int, language: str) -> LocalContext:
    """The finding's line, widened to its enclosing function (if one can be
    found) plus a small pad, capped at MAX_CONTEXT_LINES - this is the ONLY
    thing a patch proposer is handed, so a 100,000-line file never needs to
    be fully re-read to generate or verify one small fix."""
    lines = code.splitlines()
    total = len(lines)
    line = min(max(line, 1), max(total, 1))

    enclosing = None
    pack = PACKS.get(language)
    if pack is not None and pack.functions:
        try:
            from ..core.ast_parser import walk
            parsed = pack.parse(code)
            target_row = line - 1
            best = None
            for n, _ in walk(parsed.tree.root_node):
                if n.type in pack.functions and n.start_point[0] <= target_row <= n.end_point[0]:
                    span = (n.start_point[0], n.end_point[0])
                    if best is None or (span[1] - span[0]) < (best[1] - best[0]):
                        best = span
            if best:
                enclosing = (best[0] + 1, best[1] + 1)
        except Exception:
            enclosing = None

    if enclosing:
        start, end = enclosing
        start = max(1, start - CONTEXT_PAD)
        end = min(total, end + CONTEXT_PAD)
    else:
        start = max(1, line - CONTEXT_PAD)
        end = min(total, line + CONTEXT_PAD)

    if end - start + 1 > MAX_CONTEXT_LINES:
        half = MAX_CONTEXT_LINES // 2
        start = max(1, line - half)
        end = min(total, line + half)

    header_lines: list[str] = []
    for l in lines[:min(HEADER_SCAN_LINES, total)]:
        if _looks_like_import(l, language):
            header_lines.append(l)
        else:
            break

    return LocalContext(
        text="\n".join(lines[start - 1:end]) if total else "",
        start_line=start, end_line=end,
        import_header="\n".join(header_lines),
        total_lines=total,
    )


def apply_patch_hunk(code: str, hunk: PatchHunk) -> tuple[str | None, str | None]:
    """Validate + apply ONE hunk. Never raises. Returns (patched_code, None)
    on success or (None, reason) on any of:
      - out-of-bounds line numbers (malformed/hallucinated proposer output)
      - originalText that no longer matches the file at that location
        (stale patch, or - in a batch - an earlier patch already changed
        these lines: this check IS the overlap guard)
    """
    try:
        lines = code.splitlines()
        n = len(lines)
        if not isinstance(hunk.startLine, int) or not isinstance(hunk.endLine, int):
            return None, "Patch line numbers must be integers."
        if hunk.startLine < 1 or hunk.endLine < hunk.startLine or hunk.endLine > max(n, 1):
            return None, f"Patch line range {hunk.startLine}-{hunk.endLine} is out of bounds for a {n}-line file."
        actual = "\n".join(lines[hunk.startLine - 1:hunk.endLine])
        if actual.strip() != (hunk.originalText or "").strip():
            return None, ("Patch originalText no longer matches the file at that location - "
                          "the file changed since this patch was proposed, or an earlier patch "
                          "in this batch already touched these lines.")
        new_lines = lines[:hunk.startLine - 1] + (hunk.replacementText or "").splitlines() + lines[hunk.endLine:]
        patched = "\n".join(new_lines)
        if code.endswith("\n") and not patched.endswith("\n"):
            patched += "\n"
        return patched, None
    except Exception as e:
        return None, f"Patch could not be applied: {e}"


class PatchProposer(ABC):
    """Interface every patch source implements - the deterministic rule
    engine today, an LLM-based proposer in a later phase. Nothing downstream
    (validation, verification, UI) cares which one produced a PatchHunk."""

    @abstractmethod
    def propose(self, code: str, filename: str, language: str, finding: dict,
               context: LocalContext) -> PatchHunk | None:
        ...


class DeterministicProposer(PatchProposer):
    """Wraps the existing rule-based repair.py engine (generate_patch) and
    reduces its (possibly multi-edit) Patch into one PatchHunk. The
    before/after derivation is exact even for multi-edit patches: every
    edit lies within [start, orig_end] by construction, so the total line
    delta applies cleanly to that span alone - everything outside it is,
    by definition, untouched."""

    def propose(self, code: str, filename: str, language: str, finding: dict,
               context: LocalContext) -> PatchHunk | None:
        patch: Patch | None = generate_patch(code, language, finding)
        if patch is None or not patch.edits:
            return None
        original_lines = code.splitlines()
        start = min(s for s, e, _ in patch.edits)
        orig_end = max(max(s, e) for s, e, _ in patch.edits)
        if start < 1 or orig_end > len(original_lines):
            return None
        patched_full = patch.apply(code)
        patched_lines = patched_full.splitlines()
        delta = len(patched_lines) - len(original_lines)
        new_end = orig_end + delta
        if new_end < start - 1 or new_end > len(patched_lines):
            return None
        original_text = "\n".join(original_lines[start - 1:orig_end])
        replacement_text = "\n".join(patched_lines[start - 1:new_end]) if new_end >= start else ""
        finding_id = f"{finding.get('rule_id')}:{finding.get('line')}"
        return PatchHunk(file=filename, startLine=start, endLine=orig_end,
                         originalText=original_text, replacementText=replacement_text,
                         findingId=finding_id, confidence="HIGH", description=patch.description)


def find_overlapping(hunks: list[PatchHunk]) -> tuple[list[PatchHunk], list[PatchHunk]]:
    """Greedy, priority-ordered (input order = priority) overlap resolution:
    the first hunk touching a line range wins; anything whose range
    intersects an already-accepted hunk is reported as conflicting (manual
    review), never silently dropped and never force-applied."""
    accepted: list[PatchHunk] = []
    conflicting: list[PatchHunk] = []
    for h in hunks:
        if any(h.overlaps(a) for a in accepted):
            conflicting.append(h)
        else:
            accepted.append(h)
    return accepted, conflicting


def apply_independent_patches(code: str, hunks: list[PatchHunk]) -> tuple[str, list[PatchHunk], list[tuple[PatchHunk, str]]]:
    """Applies a set of already-overlap-free hunks in one pass, bottom-to-top
    (by startLine, original-file coordinates) so earlier (higher-up) hunks'
    line numbers are never invalidated by a later (lower-down) hunk's line-
    count change. Each hunk is still re-validated by apply_patch_hunk() right
    before it is spliced in - defense in depth against a bad overlap call.
    Returns (patched_code, applied_hunks, failed[(hunk, reason)])."""
    current = code
    applied: list[PatchHunk] = []
    failed: list[tuple[PatchHunk, str]] = []
    for h in sorted(hunks, key=lambda x: -x.startLine):
        patched, reason = apply_patch_hunk(current, h)
        if patched is None:
            failed.append((h, reason))
            continue
        current = patched
        applied.append(h)
    return current, applied, failed
