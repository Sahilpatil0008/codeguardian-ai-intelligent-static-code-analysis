"""GitHub ingestion failure modes + correctness engine + hotspot separation tests."""
import io
import json
import os
import tarfile
import tempfile
import urllib.error

os.environ["CG_DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.api.github_scan as gs  # noqa: E402
import app.api.repo_security as repo_security  # noqa: E402
from app import storage  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)
_REAL_RESOLVE_COMMIT_SHA = gs.resolve_commit_sha   # captured before the autouse fixture below stubs it


@pytest.fixture(autouse=True)
def _no_network_commit_sha(monkeypatch):
    """Every scan now resolves a commit SHA via one extra GitHub API call
    (gs.resolve_commit_sha). Stub it globally so tests that only mock
    repository_metadata/download_tarball never hit the real network for
    this - tests that care about the actual SHA override it explicitly."""
    monkeypatch.setattr(gs, "resolve_commit_sha", lambda owner, repo, ref: "deadbeef0000")


# ------------------------------------------------------------- URL validation

@pytest.mark.parametrize("url,ok", [
    ("https://github.com/user/repo", True),
    ("github.com/user/repo", True),
    ("https://github.com/user/repo.git", True),
    ("https://github.com/user/repo/tree/main", True),
    ("https://github.com/user/repo/tree/feature/x", True),
    ("https://github.com/user/repo/", True),
    ("https://gitlab.com/user/repo", False),          # non-github host
    ("ftp://github.com/user/repo", False),
    ("https://github.com/../etc/passwd", False),       # traversal
    ("https://evil.com/github.com/x", False),
    ("not a url", False),
    ("", False),
])
def test_url_validation(url, ok):
    if ok:
        n = gs.normalize_url(url)
        assert n["owner"] == "user" and n["repo"] == "repo"
    else:
        with pytest.raises(gs.GithubError) as e:
            gs.normalize_url(url)
        assert e.value.error_type in ("INVALID_URL", "BLOCKED_HOST")


def test_validate_endpoint_ok_and_bad():
    r = client.post("/api/repository/validate", json={"url": "https://github.com/a/b"})
    assert r.json()["success"] is True
    r = client.post("/api/repository/validate", json={"url": "https://gitlab.com/a/b"})
    assert r.json()["success"] is False and r.json()["error_type"] == "BLOCKED_HOST"


# ------------------------------------------------------------- failure modes

def _raise(exc):
    def _f(*a, **k):
        raise exc
    return _f


def _fetch_error(monkeypatch, exc):
    """Patch urlopen (so the REAL _fetch conversion layer runs)."""
    monkeypatch.setattr(gs.urllib.request, "urlopen", _raise(exc))
    try:
        gs._fetch("https://api.github.com/x", timeout=5)
        return {}
    except gs.GithubError as e:
        return e.payload()
    except Exception as e:
        pytest.fail(f"unconverted exception: {e!r}")


def test_404_not_found(monkeypatch):
    p = _fetch_error(monkeypatch, urllib.error.HTTPError("u", 404, "Not Found", {}, io.BytesIO(b"")))
    assert p["error_type"] == "NOT_FOUND" and "not found" in p["message"].lower()


def test_401_auth_failed(monkeypatch):
    p = _fetch_error(monkeypatch, urllib.error.HTTPError("u", 401, "Unauthorized", {}, io.BytesIO(b"")))
    assert p["error_type"] == "AUTH_FAILED"


def test_rate_limit(monkeypatch):
    e = urllib.error.HTTPError("u", 403, "Forbidden", {"X-RateLimit-Remaining": "0"}, io.BytesIO(b""))
    p = _fetch_error(monkeypatch, e)
    assert p["error_type"] == "RATE_LIMIT" and p["retryable"] is True


def test_timeout(monkeypatch):
    p = _fetch_error(monkeypatch, urllib.error.URLError("timed out"))
    assert p["error_type"] == "CLONE_TIMEOUT" and p["retryable"] is True


def test_network_failure(monkeypatch):
    p = _fetch_error(monkeypatch, urllib.error.URLError("connection refused"))
    assert p["error_type"] == "NETWORK" and p["retryable"] is True


def test_scan_surfaces_structured_error(monkeypatch):
    """End-to-end: a download failure reaches the caller as GithubError, never raw."""
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: {
        "name": r, "owner": o, "private": False, "default_branch": "main",
        "description": "", "stars": 0, "kb_size": 1, "archived": False})
    monkeypatch.setattr(gs, "download_tarball", _raise(gs.GithubError("CLONE_TIMEOUT")))
    with pytest.raises(gs.GithubError) as e:
        gs.scan_repository("https://github.com/a/b")
    assert e.value.payload()["error_type"] == "CLONE_TIMEOUT"


def test_private_repo_requires_auth(monkeypatch):
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: {
        "name": r, "owner": o, "private": True, "default_branch": "main",
        "description": "", "stars": 0, "kb_size": 1, "archived": False})
    monkeypatch.setattr(gs, "download_tarball", _raise(gs.GithubError("NOT_FOUND")))
    with pytest.raises(gs.GithubError) as e:
        gs.scan_repository("https://github.com/a/private-repo")
    assert e.value.error_type == "NOT_FOUND"


def test_too_large_repository(monkeypatch):
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: {
        "name": r, "owner": o, "private": False, "default_branch": "main",
        "description": "", "stars": 0, "kb_size": 999999, "archived": False})
    monkeypatch.setattr(gs, "download_tarball", _raise(gs.GithubError("TOO_LARGE")))
    with pytest.raises(gs.GithubError) as e:
        gs.scan_repository("https://github.com/a/huge")
    assert e.value.error_type == "TOO_LARGE"


def test_docs_only_repo_is_valid_scan(monkeypatch):
    """Docs-only repo: valid scan, 0 analyzed, all files visible (v12 semantics)."""
    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar({"a-b-main/README.md": "hi", "a-b-main/img.png": "\x89PNG"}))
    scan = gs.scan_repository("https://github.com/a/b")
    assert scan["success"] is True
    assert scan["files_scanned"] == 0
    assert scan["file_classification"]["README.md"] == "documentation"


def test_binary_and_generated_skipped(monkeypatch):
    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    files = {
        "a-b-main/app.py": "x = 1\n",
        "a-b-main/node_modules/dep.js": "var x\n",
        "a-b-main/img.png": "\x89PNG\r\n\x1a\n" + "A" * 100,
        "a-b-main/dist/bundle.js": "var y\n",
    }
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar(files))
    scan = gs.scan_repository("https://github.com/a/b")
    assert scan["success"] is True
    assert scan["files_scanned"] == 1
    assert [f["file"] for f in scan["files"]] == ["app.py"]
    assert scan["skipped_binary"] >= 1


def test_partial_scan_on_file_cap(monkeypatch):
    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    files = {f"a-b-main/f{i}.py": f"x = {i}\n" for i in range(10)}
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar(files))
    scan = gs.scan_repository("https://github.com/a/b", max_files=3)
    assert scan["partial"] is True
    assert scan["files_scanned"] == 3
    # v17: leftovers are QUEUED + resumable, never "limit reached"
    assert scan["resumable"] is True
    assert scan["queued_files"] == 7
    assert "queued" in scan["partial_reason"].lower()
    assert scan["resume_after"] == "f2.py"


def test_resume_after_actually_continues_past_scanned_files(monkeypatch):
    """Regression: scan_repository_stream accepted resume_after but never
    forwarded it to _analyze_tarball, so every "Resume" click silently
    re-scanned from the beginning instead of continuing. This calls the
    scan twice, like the real resume flow, and checks the SECOND call's
    scanned files are the ones AFTER resume_after, not a repeat of f0-f2."""
    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    files = {f"a-b-main/f{i}.py": f"x = {i}\n" for i in range(10)}
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar(files))

    first = gs.scan_repository("https://github.com/a/b", max_files=3)
    assert first["resume_after"] == "f2.py"
    first_files = {f["file"].rsplit("/", 1)[-1] for f in first["files"]}
    assert first_files == {"f0.py", "f1.py", "f2.py"}

    second = gs.scan_repository("https://github.com/a/b", max_files=3, resume_after=first["resume_after"])
    second_files = {f["file"].rsplit("/", 1)[-1] for f in second["files"]}
    assert second_files == {"f3.py", "f4.py", "f5.py"}, (
        "resume_after was not honoured - the second scan repeated already-scanned files "
        f"instead of continuing: got {second_files}"
    )


def test_repository_history_lists_past_scans_of_the_same_url(monkeypatch):
    """GET /api/repository/history?url=... powers the compare-scans picker -
    must list multiple stored scans of the same repo URL, newest first, and
    must be reachable at all (registered before /repository/{repo_id}, which
    would otherwise 422 trying to parse "history" as an int)."""
    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    files = {"a-b-main/f0.py": "x = 1\n"}
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar(files))

    first = gs.scan_repository("https://github.com/a/b")
    second = gs.scan_repository("https://github.com/a/b")

    r = client.get("/api/repository/history", params={"url": "https://github.com/a/b"})
    assert r.status_code == 200
    history = r.json()["history"]
    assert len(history) >= 2
    ids = [row["id"] for row in history]
    assert ids == sorted(ids, reverse=True)
    assert first["stored_id"] in ids and second["stored_id"] in ids
    assert history[0]["repo"] == "a/b"
    assert "risk_level" in history[0] and "security_score" in history[0]


def test_default_branch_detected(monkeypatch):
    """Must NOT assume main/master - uses the API-reported default branch."""
    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "develop",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    captured = {}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    def fake_dl(o, r, ref):
        captured["ref"] = ref
        return _make_tar({"a-b-main/app.py": "x = 1\n"})
    monkeypatch.setattr(gs, "download_tarball", fake_dl)
    gs.scan_repository("https://github.com/a/b")
    assert captured["ref"] == "develop"


def test_explicit_branch_wins(monkeypatch):
    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    captured = {}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    def fake_dl(o, r, ref):
        captured["ref"] = ref
        return _make_tar({"a-b-main/app.py": "x = 1\n"})
    monkeypatch.setattr(gs, "download_tarball", fake_dl)
    gs.scan_repository("https://github.com/a/b/tree/experimental")
    assert captured["ref"] == "experimental"


# ------------------------------------------------------------- Part B: tree/blob subpath resolution

def test_tree_url_with_subpath_resolves_branch_and_path(monkeypatch):
    """A branch name containing '/' (e.g. "feature/x") plus a /tree/ subpath
    is ambiguous from the URL text alone - must resolve via the branches
    API, picking the LONGEST matching branch name first."""
    def fake_fetch(url, timeout=8, accept=None):
        if url.endswith("/branches/feature/x/src"):
            raise gs.GithubError("NOT_FOUND")
        if url.endswith("/branches/feature/x"):
            return b"{}"
        raise gs.GithubError("NOT_FOUND")
    monkeypatch.setattr(gs, "_fetch", fake_fetch)
    ref, subpath = gs.resolve_ref_and_subpath("o", "r", "feature/x/src")
    assert ref == "feature/x" and subpath == "src"


def test_blob_url_parses_file_path_as_subpath(monkeypatch):
    def fake_fetch(url, timeout=8, accept=None):
        if url.endswith("/branches/main/src/app.py") or url.endswith("/branches/main/src"):
            raise gs.GithubError("NOT_FOUND")
        if url.endswith("/branches/main"):
            return b"{}"
        raise gs.GithubError("NOT_FOUND")
    monkeypatch.setattr(gs, "_fetch", fake_fetch)
    norm = gs.normalize_url("https://github.com/o/r/blob/main/src/app.py")
    assert norm["kind"] == "blob"
    ref, subpath = gs.resolve_ref_and_subpath(norm["owner"], norm["repo"], norm["ref_and_path"])
    assert ref == "main" and subpath == "src/app.py"


def test_resolve_ref_and_subpath_falls_back_on_rate_limit(monkeypatch):
    """A rate limit (or any non-404) during branch probing must stop
    immediately and fall back to treating the whole string as the ref -
    never keep burning API quota, never raise out of this best-effort step."""
    monkeypatch.setattr(gs, "_fetch", lambda *a, **k: (_ for _ in ()).throw(gs.GithubError("RATE_LIMIT")))
    ref, subpath = gs.resolve_ref_and_subpath("o", "r", "feature/x")
    assert ref == "feature/x" and subpath is None


def test_single_segment_branch_needs_no_lookup(monkeypatch):
    """No '/' in the captured ref - resolved with zero API calls."""
    def boom(*a, **k):
        raise AssertionError("should not probe the branches API for a plain branch name")
    monkeypatch.setattr(gs, "_fetch", boom)
    ref, subpath = gs.resolve_ref_and_subpath("o", "r", "experimental")
    assert ref == "experimental" and subpath is None


# ------------------------------------------------------------- Part B: lock/minified/test-path skip

def test_lock_files_and_minified_are_ignored(monkeypatch):
    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    files = {
        "a-b-main/app.py": "x = 1\n",
        "a-b-main/package-lock.json": "{}\n",
        "a-b-main/bundle.min.js": "var x=1;" * 50,
        "a-b-main/yarn.lock": "# yarn lockfile v1\n",
    }
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar(files))
    scan = gs.scan_repository("https://github.com/a/b")
    assert [f["file"] for f in scan["files"]] == ["app.py"]
    assert scan["file_classification"]["package-lock.json"] == "ignored (lock file)"
    assert scan["file_classification"]["bundle.min.js"] == "ignored (minified/generated)"
    assert scan["file_classification"]["yarn.lock"] == "ignored (lock file)"


def test_include_tests_toggle_excludes_test_files(monkeypatch):
    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    files = {
        "a-b-main/app.py": "x = 1\n",
        "a-b-main/tests/test_app.py": "def test_x():\n    assert True\n",
    }
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar(files))

    with_tests = gs.scan_repository("https://github.com/a/b")
    assert {f["file"] for f in with_tests["files"]} == {"app.py", "tests/test_app.py"}

    events = list(gs.scan_repository_stream("https://github.com/a/b", include_tests=False))
    scan = next(e["data"] for e in events if e["stage"] == "done")
    assert {f["file"] for f in scan["files"]} == {"app.py"}


def test_max_file_size_kb_overrides_default_limit(monkeypatch):
    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    files = {"a-b-main/big.py": "x = 1\n" * 500}   # a few KB
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar(files))

    events = list(gs.scan_repository_stream("https://github.com/a/b", max_file_size_kb=1))
    scan = next(e["data"] for e in events if e["stage"] == "done")
    assert scan["files_scanned"] == 0
    assert scan["file_classification"]["big.py"].startswith("large file")


# ------------------------------------------------------------- Part B: commit SHA

def test_commit_sha_stored_and_surfaced(monkeypatch):
    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    monkeypatch.setattr(gs, "resolve_commit_sha", lambda o, r, ref: "abc1234567890")
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar({"a-b-main/app.py": "x = 1\n"}))

    scan = gs.scan_repository("https://github.com/a/b")
    assert scan["commit_sha"] == "abc1234567890"
    stored = storage.get_repository(scan["stored_id"])
    assert stored["commit_sha"] == "abc1234567890"


def test_commit_sha_resolution_failure_does_not_fail_scan(monkeypatch):
    """A rate-limited / unreachable commit-sha lookup must degrade to None,
    never raise. Tests the real resolve_commit_sha directly (not through a
    full scan) since the module-wide autouse fixture stubs it for every
    other test in this file."""
    monkeypatch.setattr(gs, "_fetch", lambda *a, **k: (_ for _ in ()).throw(gs.GithubError("RATE_LIMIT")))
    assert _REAL_RESOLVE_COMMIT_SHA("a", "b", "main") is None


# ------------------------------------------------------------- Part B: concurrency, cache, resilience

def test_concurrent_chunking_preserves_order_and_resume(monkeypatch):
    """cap (6) spans more than one ANALYZE_WORKERS-sized chunk (4) - the
    thread pool must still produce the same deterministic, path-ordered
    resume boundary as the old sequential loop."""
    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    files = {f"a-b-main/f{i:02d}.py": f"x = {i}\n" for i in range(12)}
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar(files))

    scan = gs.scan_repository("https://github.com/a/b", max_files=6)
    assert {f["file"] for f in scan["files"]} == {f"f{i:02d}.py" for i in range(6)}
    assert scan["partial"] is True and scan["resumable"] is True
    assert scan["resume_after"] == "f05.py"


def test_cache_hit_reuses_prior_result(monkeypatch):
    """Second scan of the same (repo, commit_sha, file_hash) must reuse the
    cached report instead of re-running analyze_code."""
    meta = {"name": "repo", "owner": "cache-test", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    files = {"cache-test-repo-main/unique_cache_probe.py": "def unique_cache_probe_fn():\n    return 42\n"}
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar(files))

    calls = {"n": 0}
    real_analyze = gs.analyze_code
    def counting_analyze(*a, **k):
        calls["n"] += 1
        return real_analyze(*a, **k)
    monkeypatch.setattr(gs, "analyze_code", counting_analyze)

    first = gs.scan_repository("https://github.com/cache-test/repo")
    assert first["files_scanned"] == 1 and first["cached_files"] == 0 and calls["n"] == 1

    second = gs.scan_repository("https://github.com/cache-test/repo")
    assert second["files_scanned"] == 1
    assert second["cached_files"] == 1
    assert calls["n"] == 1, "analyze_code must not re-run for a cache hit"
    assert second["files"][0]["cached"] is True


def test_one_corrupt_file_does_not_fail_whole_scan(monkeypatch):
    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    files = {
        "a-b-main/good1.py": "x = 1\n",
        "a-b-main/corrupt.py": "y = 2\n",
        "a-b-main/good2.py": "z = 3\n",
    }
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar(files))

    real_analyze = gs.analyze_code
    def flaky_analyze(content, filename, predictor):
        if filename == "corrupt.py":
            raise ValueError("simulated parser crash")
        return real_analyze(content, filename, predictor)
    monkeypatch.setattr(gs, "analyze_code", flaky_analyze)

    scan = gs.scan_repository("https://github.com/a/b")
    assert scan["success"] is True
    assert {f["file"] for f in scan["files"]} == {"good1.py", "good2.py"}
    assert scan["files_scanned"] == 2


def test_cancel_scan_marks_partial_and_resumable(monkeypatch):
    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    files = {f"a-b-main/f{i}.py": f"x = {i}\n" for i in range(5)}
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar(files))

    scan_id = "test-cancel-id"
    gs.cancel_scan(scan_id)
    events = list(gs.scan_repository_stream("https://github.com/a/b", scan_id=scan_id))
    scan = next(e["data"] for e in events if e["stage"] == "done")
    assert scan["partial"] is True
    assert "cancelled" in scan["partial_reason"].lower()
    assert scan["resumable"] is True
    assert scan["files_scanned"] == 0
    assert not gs._is_cancelled(scan_id)   # cleared after the scan finishes


def test_cancel_endpoint_registers_cancellation():
    r = client.post("/api/repository/cancel", json={"scan_id": "endpoint-test-id"})
    assert r.status_code == 200 and r.json()["success"] is True
    assert gs._is_cancelled("endpoint-test-id")
    gs._clear_cancel("endpoint-test-id")


# ------------------------------------------------------------- Part B: secrets + OSV dependency check

def test_secrets_scan_covers_non_source_files(monkeypatch):
    """A secret in README.md must be caught even though analyze_code() never
    looks at non-source files - and the raw value must never be returned."""
    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    files = {
        "a-b-main/app.py": "x = 1\n",
        "a-b-main/README.md": 'api_key = "sk_live_1234567890abcdef1234"\n',
    }
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar(files))
    scan = gs.scan_repository("https://github.com/a/b")
    assert scan["secrets"]["count"] >= 1
    assert any(f["file"] == "README.md" for f in scan["secrets"]["findings"])
    assert "sk_live_1234567890abcdef1234" not in json.dumps(scan["secrets"])


def test_dependency_check_mocked_osv(monkeypatch):
    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    files = {"a-b-main/requirements.txt": "flask==0.1\n"}
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar(files))

    def fake_check_dependencies(viewable):
        assert "requirements.txt" in viewable
        return {"source": "osv.dev", "checked": 1,
                "vulnerable": [{"file": "requirements.txt", "name": "flask", "version": "0.1",
                                "vulns": [{"id": "GHSA-FAKE", "summary": "fake vuln"}]}]}
    monkeypatch.setattr(gs, "check_dependencies", fake_check_dependencies)

    scan = gs.scan_repository("https://github.com/a/b")
    assert scan["dependencies"]["source"] == "osv.dev"
    assert scan["dependencies"]["vulnerable"][0]["name"] == "flask"


def test_dependency_check_offline_fallback(monkeypatch):
    """OSV.dev unreachable - must degrade to a clearly-labelled offline
    result, never raise and never fail the scan."""
    def boom(*a, **k):
        raise urllib.error.URLError("simulated network failure")
    monkeypatch.setattr(repo_security.urllib.request, "urlopen", boom)
    result = repo_security.check_dependencies({"requirements.txt": "flask==0.1\n"})
    assert result["source"] == "offline"
    assert result["vulnerable"] == []


def test_dependency_check_no_manifest_short_circuits_without_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("must not touch the network with no manifest present")
    monkeypatch.setattr(repo_security.urllib.request, "urlopen", boom)
    result = repo_security.check_dependencies({"app.py": "x = 1\n"})
    assert result["checked"] == 0 and result["vulnerable"] == []


# ------------------------------------------------------------- Part B: SARIF export validity

def test_export_sarif_shape_is_valid():
    code = 'def q(cursor, user_id):\n    query = "SELECT * FROM users WHERE id = " + user_id\n    cursor.execute(query)\n'
    analyzed = client.post("/api/analyze", json={"code": code, "filename": "d.py"}).json()
    r = client.post("/api/export/sarif", json={"report": analyzed})
    assert r.status_code == 200
    sarif = r.json()
    assert sarif["version"] == "2.1.0"
    assert sarif["$schema"].endswith("sarif-schema-2.1.0.json")
    run = sarif["runs"][0]
    assert run["tool"]["driver"]["name"] == "CodeGuardian AI"
    assert len(run["results"]) >= 1
    result = run["results"][0]
    assert result["ruleId"] and result["level"] in ("error", "warning", "note")
    loc = result["locations"][0]["physicalLocation"]
    assert "artifactLocation" in loc and "region" in loc
    assert isinstance(loc["region"]["startLine"], int)


# ------------------------------------------------------------- Part B: optional live network test

@pytest.mark.network
def test_live_scan_of_tiny_real_repo():
    """Real end-to-end scan against a real public repo. Skipped by default
    (pytest.ini excludes the 'network' marker) - run explicitly with:
    pytest -m network tests/test_github_v3.py"""
    scan = gs.scan_repository("https://github.com/jonschlinkert/is-number", max_files=10)
    assert scan["success"] is True
    assert scan["commit_sha"]
    assert scan["files_scanned"] > 0


def test_malicious_filenames_safe(monkeypatch):
    """Traversal/命令-like archive member names never touch the filesystem."""
    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    files = {
        "a-b-main/ok.py": "x = 1\n",
        "a-b-main/../../evil.py": "pwn\n",
        "a-b-main/; rm -rf.js": "x\n",
        "a-b-main/$(whoami).c": "int main(){}\n",
    }
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar(files))
    scan = gs.scan_repository("https://github.com/a/b")
    assert all("/" not in f["file"] and ".." not in f["file"] for f in scan["files"])
    assert len(scan["files"]) == 1


def test_token_never_exposed(monkeypatch):
    os.environ["GITHUB_TOKEN"] = "ghp_supersecret123"
    try:
        h = gs._headers()
        assert h["Authorization"] == "Bearer ghp_supersecret123"
        # error payloads never embed the token
        err = gs.GithubError("NOT_FOUND")
        assert "ghp_supersecret123" not in err.payload()["message"]
    finally:
        del os.environ["GITHUB_TOKEN"]


def test_tree_builder():
    t = gs.build_tree(["src/App.jsx", "src/api.js", "pkg.go"])
    kids = t["children"]           # sorted list of nodes
    names = {c["name"]: c for c in kids}
    assert "src" in names and "pkg.go" in names
    assert names["src"].get("children") is not None and names["pkg.go"].get("file") is True
    src_names = {c["name"] for c in names["src"]["children"]}
    assert src_names == {"App.jsx", "api.js"}


def _make_tar(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, content in files.items():
            data = content.encode()
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


# ------------------------------------------------------------- correctness engine

def test_division_by_zero_detected_and_guard_clean():
    from app.analysis.pipeline import analyze_code
    bad = analyze_code("def avg(n):\n    return sum(n) / len(n)\n")
    assert any(f["rule_id"] == "CG-C101" for f in bad["findings"])
    good = analyze_code("def avg(n):\n    if not n:\n        return 0.0\n    return sum(n) / len(n)\n")
    assert not any(f["rule_id"] == "CG-C101" for f in good["findings"])


def test_unreachable_code():
    from app.analysis.pipeline import analyze_code
    r = analyze_code("def f(x):\n    return x\n    y = 2\n")
    assert any(f["rule_id"] == "CG-C102" for f in r["findings"])


# ------------------------------------------------------------- hotspot separation

def test_ml_vs_security_separation():
    from app.analysis.pipeline import analyze_code
    code = (
        "import os\n"
        "def run_command(cmd):\n"
        "    return os.system(cmd)\n"
        "\n"
        "def helper(a, b):\n"
        "    return a + b\n"
    )
    r = analyze_code(code)
    hot = next(h for h in r["hotspots"] if h["name"] == "run_command()")
    assert hot["security_risk"] == "HIGH"
    assert "ml_risk" in hot and "model_confidence" in hot
    assert set(hot) >= {"probability", "model_confidence", "security_risk", "ml_risk", "risk_level"}
    # findings carry WHERE
    f0 = r["findings"][0]
    assert "run_command()" in f0["where"]


def test_risk_reasons_present():
    from app.analysis.pipeline import analyze_code
    r = analyze_code("def f():\n    return eval('1')\n")
    assert r["risk"]["reasons"] and isinstance(r["risk"]["reasons"], list)


# ------------------------------------------------------------- new chat agents

def test_chat_hotspot_agent():
    r = client.post("/api/analyze", json={"code": "import os\ndef run_command(c):\n    return os.system(c)\n"})
    out = client.post("/api/chat", json={"message": "what is the riskiest function?",
                                         "context": {"report": r.json()}}).json()
    assert out["agent"] == "hotspot"
    assert "run_command" in out["reply"]


def test_chat_bug_probability_concept_question():
    """Regression: 'what does bug probability mean' used to be caught by the
    'risk' route (which matches 'probab') and get a dump of the CURRENT
    file's risk breakdown instead of an actual explanation of the concept -
    not wrong information, but not an answer to the question asked."""
    code = "def get_user(cursor, user_id):\n    return cursor.execute(user_id)\n"
    r = client.post("/api/analyze", json={"code": code})
    out = client.post("/api/chat", json={"message": "what does the bug probability mean",
                                         "context": {"report": r.json()}}).json()
    assert out["agent"] == "concept"
    assert "signal, not a certainty" in out["reply"]
    assert "not a verdict on security" in out["reply"]


def test_chat_risk_agent_still_handles_score_questions():
    """The 'risk' route must still own diagnostic questions about THIS
    file's score - only the conceptual 'what does X mean' phrasing should
    be intercepted."""
    code = "def get_user(cursor, user_id):\n    return cursor.execute(user_id)\n"
    r = client.post("/api/analyze", json={"code": code})
    out = client.post("/api/chat", json={"message": "why is my score low",
                                         "context": {"report": r.json()}}).json()
    assert out["agent"] == "risk"


def test_chat_verify_agent():
    code = 'def g(c, u):\n    q = "SELECT * FROM t WHERE id = " + u\n    c.execute(q)\n'
    r = client.post("/api/analyze", json={"code": code})
    out = client.post("/api/chat", json={"message": "verify the fix",
                                         "context": {"report": r.json(), "code": code, "filename": "d.py"}}).json()
    assert out["agent"] == "verify"
    assert "VERIFIED" in out["reply"] or "REJECTED" in out["reply"]


def test_fix_history_tracked():
    code = 'def g(c, u):\n    q = "SELECT * FROM t WHERE id = " + u\n    c.execute(q)\n'
    r = client.post("/api/analyze", json={"code": code, "filename": "d.py"})
    f = r.json()["findings"][0]
    client.post("/api/fix/generate", json={"code": code, "filename": "d.py",
                                           "rule_id": f["rule_id"], "line": f["line"]})
    hist = client.get("/api/history").json()["history"]
    assert any(h["kind"] == "fix" for h in hist)


# ------------------------------------------------------------- Phase 3: explicit per-file status

def test_file_status_covers_every_discovered_file_with_the_seven_statuses(monkeypatch):
    """Every file the spec requires an explicit status for: ANALYZED, AVAILABLE
    (viewable but not analyzed), UNSUPPORTED, BINARY, TOO_LARGE, IGNORED. A
    separate test below covers ERROR. 'Not analyzed' must never collapse into
    one meaning - each case has a distinct, correct status."""
    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    files = {
        "a-b-main/app.py": "x = 1\n",                                   # ANALYZED
        "a-b-main/README.md": "docs",                                   # AVAILABLE (doc)
        "a-b-main/config.yaml": "k: v",                                  # AVAILABLE (data)
        "a-b-main/data.weird": "some unrecognised text format\n",        # UNSUPPORTED
        "a-b-main/img.png": "\x89PNG\r\n\x1a\n" + "A" * 50,              # BINARY
        "a-b-main/huge.py": "x = 1\n" * 200_000,                        # TOO_LARGE
        "a-b-main/node_modules/dep.js": "var x\n",                       # IGNORED
    }
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar(files))
    scan = gs.scan_repository("https://github.com/a/b", max_files=1000)

    fs = scan["file_status"]
    assert fs["app.py"]["status"] == "ANALYZED"
    assert fs["app.py"]["content_available"] is True
    assert fs["README.md"]["status"] == "AVAILABLE"
    assert fs["README.md"]["content_available"] is True
    assert fs["config.yaml"]["status"] == "AVAILABLE"
    assert fs["data.weird"]["status"] == "UNSUPPORTED"
    assert fs["data.weird"]["content_available"] is True, "unsupported-format files must still be viewable"
    assert fs["img.png"]["status"] == "BINARY"
    assert fs["img.png"]["content_available"] is False
    assert fs["huge.py"]["status"] == "TOO_LARGE"
    assert fs["huge.py"]["content_available"] is False
    assert fs["node_modules/dep.js"]["status"] == "IGNORED"
    assert fs["node_modules/dep.js"]["content_available"] is False


def test_file_status_is_a_real_closed_enum_exactly_seven_values(monkeypatch):
    """Phase 9b: classify_file()'s free-text label is a human-readable
    'reason', never the status itself - the actual per-file `status` is
    github_scan.FileStatus, a real Python Enum (not loose string
    constants), and every status returned by a real scan - across every
    kind of file this fixture can produce - must be one of EXACTLY its
    seven members. A future code change that returns some eighth string by
    accident fails this test, not just the handful of per-file assertions
    in the test above."""
    assert {m.value for m in gs.FileStatus} == {
        "ANALYZED", "AVAILABLE", "UNSUPPORTED", "BINARY", "TOO_LARGE", "IGNORED", "ERROR",
    }
    assert all(isinstance(m, str) for m in gs.FileStatus), "must serialize as a plain JSON string, not a custom object"

    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    files = {
        "a-b-main/app.py": "x = 1\n",
        "a-b-main/README.md": "docs",
        "a-b-main/config.yaml": "k: v",
        "a-b-main/data.weird": "some unrecognised text format\n",
        "a-b-main/img.png": "\x89PNG\r\n\x1a\n" + "A" * 50,
        "a-b-main/huge.py": "x = 1\n" * 200_000,
        "a-b-main/node_modules/dep.js": "var x\n",
    }
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar(files))
    scan = gs.scan_repository("https://github.com/a/b", max_files=1000)

    allowed = {m.value for m in gs.FileStatus}
    seen = {entry["status"] for entry in scan["file_status"].values()}
    assert seen, "the fixture must actually produce file_status entries, or this assertion is vacuous"
    assert seen <= allowed, f"status value(s) outside the closed enum: {seen - allowed}"

    # the raw HTTP response (JSON) must carry the same plain strings, not a
    # custom-object repr leaking through FastAPI's encoder
    r = client.post("/api/analyze/github", json={"url": "https://github.com/a/b", "max_files": 1000})
    body_statuses = {v["status"] for v in r.json()["file_status"].values()}
    assert body_statuses <= allowed
    assert all(isinstance(s, str) for s in body_statuses)


def test_error_status_still_has_content_available(monkeypatch):
    """Regression for the exact bug the spec calls out: 'not analyzed does NOT
    mean content unavailable'. A file that crashes the analyzer must still be
    openable in the explorer - status ERROR, content_available True."""
    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    files = {"a-b-main/good.py": "x = 1\n", "a-b-main/corrupt.py": "y = 2\n"}
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar(files))

    real_analyze = gs.analyze_code
    def flaky_analyze(content, filename, predictor):
        if filename == "corrupt.py":
            raise ValueError("simulated parser crash")
        return real_analyze(content, filename, predictor)
    monkeypatch.setattr(gs, "analyze_code", flaky_analyze)

    scan = gs.scan_repository("https://github.com/a/b")
    assert scan["file_status"]["corrupt.py"]["status"] == "ERROR"
    assert scan["file_status"]["corrupt.py"]["content_available"] is True
    assert scan["file_status"]["good.py"]["status"] == "ANALYZED"
    # and the content really is retrievable end-to-end, not just the flag
    repo_id = scan["stored_id"]
    r = client.get(f"/api/repository/{repo_id}/file", params={"path": "corrupt.py"})
    assert r.status_code == 200
    assert r.json()["content"] == "y = 2\n"


def test_coverage_pct_reflects_partial_scans(monkeypatch):
    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    files = {f"a-b-main/f{i}.py": f"x = {i}\n" for i in range(10)}
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar(files))
    scan = gs.scan_repository("https://github.com/a/b", max_files=4)
    assert scan["coverage_pct"] == 40.0
    full = gs.scan_repository("https://github.com/a/b", max_files=1000)
    assert full["coverage_pct"] == 100.0


def test_repo_file_endpoint_identical_across_three_real_or_mocked_scans(monkeypatch):
    """Three independent scans of the same repository snapshot must agree on
    finding counts - the aggregation pipeline must be deterministic."""
    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    files = {
        "a-b-main/app.py": "import pickle\npickle.loads(x)\n",
        "a-b-main/util.py": "def f(a, b):\n    return a / b\n",
    }
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar(files))
    totals = []
    for _ in range(3):
        scan = gs.scan_repository("https://github.com/a/b")
        totals.append(scan["findings"]["total"])
    assert len(set(totals)) == 1, f"finding counts were not identical across repeated scans: {totals}"


def test_bad_url_scan_returns_structured_error():
    r = client.post("/api/analyze/github", json={"url": "https://not-github.example/a/b"})
    assert r.status_code == 400
    assert r.json()["error_type"] == "BLOCKED_HOST"


# ------------------------------------------------------------- Phase 4 fix-up: retry failed files

def test_retry_failed_files_fixes_recoverable_and_keeps_still_broken(monkeypatch):
    """A repo scan with two files that crash the analyzer. Retry re-runs
    analysis using the content already stored (no re-download): one of the
    two is retried with the underlying bug fixed and must flip to ANALYZED;
    the other keeps failing and must honestly stay ERROR - never fake a fix."""
    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    files = {
        "retryfix-main/good.py": "retry_fix_good_marker = 1\n",
        "retryfix-main/flaky.py": "retry_fix_flaky_marker = 2\n",
        "retryfix-main/broken.py": "retry_fix_broken_marker = 3\n",
    }
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar(files))

    real_analyze = gs.analyze_code
    def first_pass(content, filename, predictor):
        if filename in ("flaky.py", "broken.py"):
            raise ValueError("simulated parser crash")
        return real_analyze(content, filename, predictor)
    monkeypatch.setattr(gs, "analyze_code", first_pass)

    scan = gs.scan_repository("https://github.com/retryfix/repo")
    repo_id = scan["stored_id"]
    assert scan["file_status"]["flaky.py"]["status"] == "ERROR"
    assert scan["file_status"]["broken.py"]["status"] == "ERROR"
    assert scan["counts_detail"]["errored"] == 2

    def second_pass(content, filename, predictor):
        if filename == "broken.py":
            raise ValueError("still broken")
        return real_analyze(content, filename, predictor)
    monkeypatch.setattr(gs, "analyze_code", second_pass)

    events = list(gs.retry_failed_files_stream(repo_id))
    updated = next(e["data"] for e in events if e["stage"] == "done")

    assert updated["file_status"]["flaky.py"]["status"] == "ANALYZED"
    assert updated["file_status"]["flaky.py"]["content_available"] is True
    assert updated["file_status"]["broken.py"]["status"] == "ERROR"
    assert updated["file_status"]["good.py"]["status"] == "ANALYZED"
    assert updated["counts_detail"]["errored"] == 1
    assert updated["files_scanned"] == 2
    assert {f["file"] for f in updated["files"]} == {"good.py", "flaky.py"}

    # persisted: re-fetching the stored scan reflects the retry, not the original
    reloaded = storage.get_repository(repo_id)
    assert reloaded["scan"]["file_status"]["flaky.py"]["status"] == "ANALYZED"
    assert reloaded["scan"]["counts_detail"]["errored"] == 1


def test_retry_failed_files_no_errors_is_a_no_op(monkeypatch):
    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar({"retrynoop-main/ok.py": "retry_noop_marker = 1\n"}))
    scan = gs.scan_repository("https://github.com/retrynoop/repo")
    repo_id = scan["stored_id"]

    events = list(gs.retry_failed_files_stream(repo_id))
    first = events[0]
    assert first["stage"] == "retry" and first["total"] == 0
    updated = next(e["data"] for e in events if e["stage"] == "done")
    assert updated["file_status"] == scan["file_status"]


def test_retry_failed_files_unknown_repo_id_raises_not_found():
    with pytest.raises(gs.GithubError) as e:
        list(gs.retry_failed_files_stream(999_999_999))
    assert e.value.error_type == "NOT_FOUND"


def test_retry_failed_files_endpoint_updates_stored_scan(monkeypatch):
    """End-to-end through the real HTTP route (not just the generator)."""
    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar({"retryep-main/flaky.py": "retry_endpoint_marker = 1\n"}))

    real_analyze = gs.analyze_code
    monkeypatch.setattr(gs, "analyze_code", lambda c, f, p: (_ for _ in ()).throw(ValueError("boom")))
    scan = gs.scan_repository("https://github.com/retryep/repo")
    repo_id = scan["stored_id"]
    assert scan["file_status"]["flaky.py"]["status"] == "ERROR"

    monkeypatch.setattr(gs, "analyze_code", real_analyze)
    r = client.post(f"/api/repository/{repo_id}/retry-failed", json={})
    assert r.status_code == 200
    frames = [line for line in r.text.split("\n\n") if line.startswith("data: ")]
    events = [json.loads(f[len("data: "):]) for f in frames]
    final = next(e["data"] for e in events if e["stage"] == "done")
    assert final["file_status"]["flaky.py"]["status"] == "ANALYZED"

    reloaded = client.get(f"/api/repository/{repo_id}").json()
    assert reloaded["scan"]["file_status"]["flaky.py"]["status"] == "ANALYZED"


def test_retry_failed_files_cancel_mid_retry(monkeypatch):
    """Cancelling a retry in progress must stop early (cooperatively) and
    leave the un-retried files honestly as still-ERROR, not silently
    skipped-but-marked-fixed."""
    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    files = {f"retrycancel-main/bad{i}.py": f"retry_cancel_marker_{i} = 1\n" for i in range(5)}
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar(files))
    monkeypatch.setattr(gs, "analyze_code", lambda c, f, p: (_ for _ in ()).throw(ValueError("boom")))
    scan = gs.scan_repository("https://github.com/retrycancel/repo")
    repo_id = scan["stored_id"]
    assert scan["counts_detail"]["errored"] == 5

    def fake_analyze(content, filename, predictor):
        gs.cancel_scan("retry-cancel-test")   # cancel as soon as retry starts working
        raise ValueError("boom")              # this one still fails; the NEXT iteration sees the cancel
    monkeypatch.setattr(gs, "analyze_code", fake_analyze)

    events = list(gs.retry_failed_files_stream(repo_id, scan_id="retry-cancel-test"))
    final = next(e["data"] for e in events if e["stage"] == "done")
    assert final["counts_detail"]["errored"] >= 1, "cancelling mid-retry must leave at least one file still ERROR"
    assert not gs._is_cancelled("retry-cancel-test")
