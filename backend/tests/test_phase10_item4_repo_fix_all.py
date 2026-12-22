"""
Phase 10 item 4 - repo-wide Auto-Fix All: applies every non-overlapping
verified fix across every analyzed file in a stored repo scan, reusing the
EXISTING per-file Phase 4 engine (`_fix_all_for_code`) once per file - no
new fix logic. Re-analyzes every touched file and recalculates the repo
dashboard's totals from the REAL post-fix state. Outputs a downloadable
zip of unified-diff .diff files.

Repo-scale correctness: uses the SAME variable-name-collision pattern that
exposed item 1's real root cause (security_rules.py's CG-S104 taint
tracking) across MANY DIFFERENT FILES, to prove the repo-wide path keys
every file's fix pass by that file's own path/content and never mixes up
which file a finding/fix belongs to.
"""
from __future__ import annotations

import base64
import io
import os
import tempfile
import zipfile

os.environ.setdefault("CG_DB_PATH", os.path.join(tempfile.mkdtemp(), "t.db"))

import app.api.github_scan as gs  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

client = TestClient(app)


def _make_tar(files: dict[str, str]) -> bytes:
    import tarfile
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, content in files.items():
            data = content.encode()
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def _scan_with_files(monkeypatch, files: dict[str, str], owner="repofixall", repo="demo"):
    meta = {"name": repo, "owner": owner, "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    monkeypatch.setattr(gs, "resolve_commit_sha", lambda o, r, ref: "deadbeef0000")
    tar_files = {f"{repo}-main/{path}": content for path, content in files.items()}
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar(tar_files))
    return gs.scan_repository(f"https://github.com/{owner}/{repo}")


def _sql_file(suffix: str) -> str:
    """One function whose SQL-injection finding would (pre-item-1-fix)
    collide with every other file/function that reuses the same `query`
    variable name - a direct repo-scale analog of item 1's real bug,
    across files rather than within one file."""
    return (
        f"def handler_{suffix}(user_input):\n"
        f"    query = \"SELECT * FROM t WHERE id = \" + user_input\n"
        f"    cursor.execute(query)\n"
        f"    return query\n"
    )


def test_repo_fix_all_processes_every_file_with_its_own_identity_not_a_shared_index(monkeypatch):
    """CG-S104 (string-interpolated SQL) DOES have a registered fixer
    (_fix_sql_concat) for exactly this assignment-form pattern, so all N
    files get genuinely, independently fixed here - which is actually a
    STRONGER proof of per-file identity than a no-op would be: each file's
    patched code must reference its OWN function name, not some other
    file's, which would be exactly the cross-file version of item 1's bug
    if the repo-wide orchestration shared any state between files."""
    n = 12   # enough files to make a shared-index bug obvious if it existed
    files = {f"mod_{i}.py": _sql_file(str(i)) for i in range(n)}
    scan = _scan_with_files(monkeypatch, files)
    repo_id = scan["stored_id"]
    assert scan["files_scanned"] == n

    r = client.post(f"/api/repository/{repo_id}/fix-all")
    assert r.status_code == 200
    body = r.json()

    assert body["files_considered"] == n
    # every file must be represented in the per-file breakdown, each with
    # its OWN before/after counts - not one shared/collapsed entry.
    assert len(body["per_file"]) == n
    by_file = {r["file"]: r for r in body["per_file"]}
    assert set(by_file) == set(files)
    for i in range(n):
        entry = by_file[f"mod_{i}.py"]
        assert entry["before_findings"] == 1
        assert entry["fixed"] == 1
        assert entry["after_findings"] == 0

    assert body["files_changed"] == n
    assert body["total_fixed"] == n
    assert body["bundle_b64"] is not None

    # the bundle has N distinct diffs, each patching its OWN function name -
    # the exact cross-file analog of item 1's "every row looks identical" bug.
    zbytes = base64.b64decode(body["bundle_b64"])
    zf = zipfile.ZipFile(io.BytesIO(zbytes))
    assert sorted(zf.namelist()) == sorted(f"mod_{i}.py.diff" for i in range(n))
    for i in range(n):
        diff_text = zf.read(f"mod_{i}.py.diff").decode()
        assert f"handler_{i}" in diff_text
        other_indices = [j for j in range(n) if j != i]
        assert not any(f"handler_{j}(" in diff_text for j in other_indices)


def test_repo_fix_all_actually_fixes_and_recalculates_totals(monkeypatch):
    files = {
        "a.py": _sql_file("a"),                              # real, auto-fixable CG-S104
        "b.py": "def clean():\n    return 1 + 1\n",           # no findings at all -> untouched
    }
    scan = _scan_with_files(monkeypatch, files, owner="repofixall2", repo="demo2")
    repo_id = scan["stored_id"]
    before_total = scan["findings"]["total"]
    assert before_total >= 1

    r = client.post(f"/api/repository/{repo_id}/fix-all")
    assert r.status_code == 200
    body = r.json()

    assert body["files_changed"] == 1
    by_file = {r["file"]: r for r in body["per_file"]}
    assert by_file["a.py"]["fixed"] == 1
    assert by_file["a.py"]["after_findings"] < by_file["a.py"]["before_findings"]
    # b.py had zero findings to begin with - correctly never even attempted,
    # not "attempted and found nothing to fix".
    assert "b.py" not in by_file

    assert body["total_findings_after"] < body["total_findings_before"]
    assert body["repository_totals"]["findings"]["total"] == body["total_findings_after"]

    # the dashboard totals were ACTUALLY recalculated from fresh post-fix
    # analysis, not estimated - re-fetching the stored scan must agree.
    from app import storage
    reloaded = storage.get_repository(repo_id)
    assert reloaded["scan"]["findings"]["total"] == body["total_findings_after"]
    reloaded_a = next(f for f in reloaded["scan"]["files"] if f["file"] == "a.py")
    assert reloaded_a["counts"]["total"] == by_file["a.py"]["after_findings"]

    # downloadable bundle: a real zip with exactly one real unified diff
    # (only the file that actually changed), with the same disclaimer
    # wording the per-file fix UI already uses.
    assert body["bundle_b64"] is not None
    assert "Never written back to any real repository" in body["disclaimer"]
    zbytes = base64.b64decode(body["bundle_b64"])
    zf = zipfile.ZipFile(io.BytesIO(zbytes))
    names = zf.namelist()
    assert names == ["a.py.diff"]
    diff_text = zf.read("a.py.diff").decode()
    assert "@@" in diff_text   # real unified-diff hunk header
    assert "handler_a" in diff_text


def test_repo_fix_all_unknown_repo_id_404():
    r = client.post("/api/repository/999999999/fix-all")
    assert r.status_code == 404


def test_repo_fix_all_untouched_file_keeps_the_stored_baseline(monkeypatch):
    """Phase 13: a repo scan's STORED baseline count for a file can
    legitimately disagree with a fresh re-scan of that file's exact stored
    content - in production this happens because secret redaction changes
    a `_SECRET = "<value>"` line's content between original-scan-time and
    now, so CG-S108 fires on a live re-scan but was never in the stored
    baseline. For a file Fix All does NOT touch (no verified fix applied),
    it must keep reporting the STORED baseline on both sides ("N -> N"),
    never substitute a fresh re-scan's different number - there was nothing
    to drop, so there is nothing to recompute."""
    files = {"a.py": "def clean():\n    return 1 + 1\n"}   # genuinely 0 findings, untouched either way
    scan = _scan_with_files(monkeypatch, files, owner="repofixall4", repo="demo4")
    repo_id = scan["stored_id"]

    from app import storage
    data = storage.get_repository(repo_id)
    stored_scan = data["scan"]
    a_entry = next(f for f in stored_scan["files"] if f["file"] == "a.py")
    # Simulate a stale baseline that claims a (bogus) finding Fix All has
    # no fixer for, so the file is a "candidate" but is never touched.
    a_entry["counts"] = {"critical": 0, "high": 0, "medium": 0, "low": 1, "total": 1}
    a_entry["findings"] = [{"rule_id": "CG-Q302", "line": 1, "title": "stale finding", "severity": "low",
                             "type": "quality", "cwe": "", "confidence": 0.5}]
    stored_scan["findings"] = {"critical": 0, "high": 0, "medium": 0, "low": 1, "total": 1}
    storage.update_repository_summary(repo_id, stored_scan)

    r = client.post(f"/api/repository/{repo_id}/fix-all")
    assert r.status_code == 200
    body = r.json()
    by_file = {e["file"]: e for e in body["per_file"]}
    entry = by_file["a.py"]
    assert entry["fixed"] == 0
    assert entry["before_findings"] == 1   # stored baseline, unchanged - never substituted
    assert entry["after_findings"] == 1


def test_repo_fix_all_touched_file_shows_the_true_delta_even_against_a_stale_baseline(monkeypatch):
    """Phase 13b: a REAL, observed self-contradiction - "Fixed: 1, Before: 3,
    After: 3" (identical) - happened because a file's STORED baseline was
    already undercounting (missing a real finding a live re-scan would
    find), and that undercounted baseline happened to coincidentally equal
    the CORRECT post-fix count once the fix removed a different finding.
    Reproduced directly: after a normal scan, the stored baseline for a
    file with TWO genuinely fixable bare-excepts is overwritten down to 1
    (as if one had been invisible to the original scan), without touching
    the real stored file content - both are still genuinely present and
    fixable. For a file Fix All DOES touch, "before" must now be a FRESH
    re-analysis of the pre-fix content (2 - the true count), never the
    stale baseline (1) - so "Fixed: 2" always shows a real, honest "2 -> 0"
    delta, never a self-contradictory tie."""
    files = {
        "a.py": (
            "def f():\n"
            "    try:\n"
            "        print(1)\n"
            "    except Exception:\n"
            "        pass\n"
            "\n"
            "def g():\n"
            "    try:\n"
            "        print(2)\n"
            "    except Exception:\n"
            "        pass\n"
        ),
    }
    scan = _scan_with_files(monkeypatch, files, owner="repofixall5", repo="demo5")
    repo_id = scan["stored_id"]

    from app import storage
    data = storage.get_repository(repo_id)
    stored_scan = data["scan"]
    a_entry = next(f for f in stored_scan["files"] if f["file"] == "a.py")
    assert a_entry["counts"]["total"] == 2   # sanity: both bare-excepts genuinely found at scan time
    # Simulate the mismatch: the stored baseline now says only 1 finding for
    # this file (as if the other had been invisible to the original scan) -
    # the real stored file content is left untouched, so BOTH are still
    # genuinely present and fixable.
    a_entry["counts"] = {"critical": 0, "high": 1, "medium": 0, "low": 0, "total": 1}
    a_entry["findings"] = a_entry["findings"][:1]
    stored_scan["findings"] = {"critical": 0, "high": 1, "medium": 0, "low": 0, "total": 1}
    storage.update_repository_summary(repo_id, stored_scan)

    r = client.post(f"/api/repository/{repo_id}/fix-all")
    assert r.status_code == 200
    body = r.json()

    by_file = {e["file"]: e for e in body["per_file"]}
    entry = by_file["a.py"]
    assert entry["fixed"] == 2              # BOTH real bare-excepts get fixed
    assert entry["before_findings"] == 2    # TRUE fresh pre-fix count, NOT the stale baseline (1)
    assert entry["after_findings"] == 0     # genuinely 0 findings left after fixing both
    assert entry["before_findings"] > entry["after_findings"]   # never again a self-contradictory tie
    assert body["total_findings_before"] == 2
    assert body["total_findings_after"] == 0

    # the dashboard's own aggregate total reflects the TRUE post-fix state,
    # re-fetching the stored scan must agree (never estimated).
    assert body["repository_totals"]["findings"]["total"] == 0
    reloaded = storage.get_repository(repo_id)
    assert reloaded["scan"]["findings"]["total"] == 0
    reloaded_a = next(f for f in reloaded["scan"]["files"] if f["file"] == "a.py")
    assert reloaded_a["counts"]["total"] == 0


def test_repo_fix_all_persists_patched_content_and_is_idempotent(monkeypatch):
    """Phase 13c: Fix All's own disclaimer says "only this stored scan's
    content changes" - that was never actually true. Only the summary/
    counts were persisted (storage.update_repository_summary never touches
    files_json), so the REAL stored file content stayed at its pre-fix text
    forever. Confirmed live as a real bug, not a hypothetical: running Fix
    All twice in a row on the same real repo reported the IDENTICAL "2
    fixes applied" both times, because the second run was still patching
    the never-actually-saved original text. Now files_json is updated too,
    so (a) the stored content genuinely contains the fix afterward and (b)
    a second run finds nothing left to do."""
    files = {"a.py": _sql_file("a")}   # CG-S104 (string-interpolated SQL) - deterministically fixable
    scan = _scan_with_files(monkeypatch, files, owner="repofixall6", repo="demo6")
    repo_id = scan["stored_id"]

    from app import storage
    before = storage.get_repository(repo_id)
    assert '" + user_input' in before["files"]["a.py"]

    r1 = client.post(f"/api/repository/{repo_id}/fix-all")
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["files_changed"] == 1

    after = storage.get_repository(repo_id)
    assert '" + user_input' not in after["files"]["a.py"]   # the REAL stored content is now patched

    # Idempotent: a second run on the (now genuinely fixed) content finds nothing left to fix.
    r2 = client.post(f"/api/repository/{repo_id}/fix-all")
    assert r2.status_code == 200
    body2 = r2.json()
    assert body2["files_changed"] == 0
    assert body2["total_fixed"] == 0


def test_repo_fix_all_skips_unsupported_languages_and_error_files(monkeypatch):
    files = {
        "a.py": "import os\n\ndef f():\n    return 1\n",  # fixable
        "readme.md": "# just docs\n",                       # unsupported language - must not crash, must not appear
    }
    scan = _scan_with_files(monkeypatch, files, owner="repofixall3", repo="demo3")
    repo_id = scan["stored_id"]
    r = client.post(f"/api/repository/{repo_id}/fix-all")
    assert r.status_code == 200
    body = r.json()
    assert "readme.md" not in {e["file"] for e in body["per_file"]}


def _unfixable_undefined_var(i: int) -> str:
    """CG-C110 (severity "high") with no plausible near-miss anywhere in
    the file - _fix_undefined_variable's substring/edit-distance passes
    both legitimately find nothing, so this is a genuine NEEDS_REVIEW, not
    a bug in the test fixture. Its "high" severity sorts BEFORE the
    "medium"-severity bare-except below, matching the real starvation
    order observed live (CG-S104/CG-C110 ahead of the fixable CG-B201)."""
    return f"def guard_{i}():\n    return totally_undefined_name_{i}_zz\n"


def test_repo_fix_all_default_budget_reaches_a_real_fix_past_many_unfixable_findings(monkeypatch):
    """Reproduces a real, live-repo-observed starvation bug: a file whose
    EARLIER findings (by severity/analysis order) all decline with
    NEEDS_REVIEW ("no deterministic repair for this finding type") used to
    exhaust the old max_fixes_per_file default of 10 before
    _fix_all_for_code's loop ever reached a LATER, lower-severity finding
    that verifies cleanly - reporting "0 of N files changed" even though a
    real, auto-fixable bug existed in that exact file. Only the ATTEMPT
    budget (max_fixes_per_file, which bounds fixed+skipped, not just
    fixed) decides this; the fix is a genuinely fixable `except Exception:
    pass` placed after 12 genuinely-unfixable undefined-variable findings,
    using the endpoint's own DEFAULT (no override), exactly how the UI's
    "Fix All (repo-wide)" button calls it."""
    body_lines = "".join(_unfixable_undefined_var(i) for i in range(12))
    code = body_lines + (
        "def real_bug():\n"
        "    try:\n"
        "        return 1\n"
        "    except Exception:\n"
        "        pass\n"
    )
    files = {"a.py": code}
    scan = _scan_with_files(monkeypatch, files, owner="repofixall7", repo="demo7")
    repo_id = scan["stored_id"]

    r = client.post(f"/api/repository/{repo_id}/fix-all")   # no max_fixes_per_file override
    assert r.status_code == 200
    body = r.json()
    entry = body["per_file"][0]
    assert entry["fixed"] > 0, (
        "the one genuinely fixable bare `except:` was never reached - "
        "the default attempt budget is starved by unfixable findings again"
    )
    assert entry["after_findings"] < entry["before_findings"]
    assert body["files_changed"] == 1
    assert body["total_fixed"] > 0


def test_fix_all_reaches_a_second_real_fix_after_the_first_fix_shifts_unfixable_padding():
    """Reproduces a real, live-repo-observed multi-run-required bug: once a
    fix is applied, every finding BELOW it shifts to a new line number -
    including already-skipped, still-unfixable ones, which then look
    "new" again and get RE-attempted, burning through the attempt budget
    before ever reaching a SECOND genuinely fixable finding further down.
    Observed live: a 34-finding file with 8 real fixable bare-except
    findings needed 3 separate "Fix All" clicks to fix all 8, because each
    run's budget was mostly consumed re-deciding things already known to
    be unfixable.

    Fixture: 6 unfixable (high-severity, sorted FIRST) undefined-variable
    findings sit, by LINE, physically AFTER the first fixable bare-except
    - so fixing it shifts all 6 of them. A second fixable bare-except sits
    after them. With max_fixes=10: the old line-only dedup needed 6 + 1 +
    6 (re-attempted, now-shifted padding) = 13 attempts just to re-reach
    the second fix - never gets there within 10. The fix (dedup also by
    distance-from-end-of-file, invariant under this exact shift) only
    needs 6 + 1 + 1 = 8 attempts, comfortably within 10, so BOTH real
    fixes land in a single call."""
    code = (
        "def real_bug_1():\n"
        "    try:\n"
        "        return 1\n"
        "    except Exception:\n"
        "        pass\n"
        "\n"
        + "".join(f"def guard_{i}():\n    return undefined_zz_{i}\n" for i in range(6))
        + "\n"
        "def real_bug_2():\n"
        "    try:\n"
        "        return 2\n"
        "    except Exception:\n"
        "        pass\n"
    )
    resp = client.post("/api/fix/all", json={
        "code": code, "filename": "a.py", "language": "python", "max_fixes": 10,
    })
    assert resp.status_code == 200
    data = resp.json()
    fixed_rule_lines = [(r["rule_id"], r["status"]) for r in data["results"] if r["status"] == "VERIFIED"]
    assert len([x for x in fixed_rule_lines if x[0] == "CG-B201"]) == 2, (
        "both real bare-except findings must be fixed within budget - only one means a fix "
        "shifted the other unfixable findings back into the budget as if they were new"
    )
    assert data["fixed"] == 2
