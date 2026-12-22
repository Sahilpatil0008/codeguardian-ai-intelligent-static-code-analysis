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


def test_repo_fix_all_modal_totals_never_claim_a_drop_the_dashboard_cant_show(monkeypatch):
    """Phase 13: a repo scan's STORED baseline count for a file can
    legitimately disagree with a fresh re-scan of that file's exact stored
    content - in production this happens because secret redaction changes
    a `_SECRET = "<value>"` line's content between original-scan-time and
    now, so CG-S108 fires on a live re-scan but was never in the stored
    baseline. Reproduced directly here (without needing real secret
    redaction): after a normal scan, the stored baseline count for a file
    with a genuinely fixable bare-except is overwritten to 0, without
    touching the real stored file content, which is still genuinely
    fixable. Fix All must report "0 -> 0" (matching the stored dashboard
    total, which can't drop a thing it never counted), never the
    fresh-re-scan-based "2 -> 0" that used to be reported here - that
    number implied a dashboard drop one bigger than the dashboard's real
    total ever had to give."""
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
    scan = _scan_with_files(monkeypatch, files, owner="repofixall4", repo="demo4")
    repo_id = scan["stored_id"]

    from app import storage
    data = storage.get_repository(repo_id)
    stored_scan = data["scan"]
    a_entry = next(f for f in stored_scan["files"] if f["file"] == "a.py")
    assert a_entry["counts"]["total"] == 2   # sanity: both bare-excepts genuinely found at scan time
    # Simulate the mismatch: the stored baseline now says only 1 finding for
    # this file (as if the other had been invisible to the original scan,
    # e.g. because secret redaction changed that line's content afterward)
    # - the real stored file content (data["files"]["a.py"]) is left
    # untouched, so BOTH are still genuinely present and fixable.
    a_entry["counts"] = {"critical": 0, "high": 1, "medium": 0, "low": 0, "total": 1}
    a_entry["findings"] = a_entry["findings"][:1]
    stored_scan["findings"] = {"critical": 0, "high": 1, "medium": 0, "low": 0, "total": 1}
    storage.update_repository_summary(repo_id, stored_scan)

    r = client.post(f"/api/repository/{repo_id}/fix-all")
    assert r.status_code == 200
    body = r.json()

    by_file = {e["file"]: e for e in body["per_file"]}
    entry = by_file["a.py"]
    assert entry["fixed"] == 2               # BOTH real bare-excepts get fixed
    assert entry["before_findings"] == 1     # matches the STORED (tampered) baseline, not the real "2" a fresh re-scan sees
    assert entry["after_findings"] == 0      # genuinely 0 findings left after fixing both
    assert body["total_findings_before"] == 1
    assert body["total_findings_after"] == 0
    # the dashboard's own aggregate total must match "after", not drop
    # further than the baseline it started from.
    assert body["repository_totals"]["findings"]["total"] == 0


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
