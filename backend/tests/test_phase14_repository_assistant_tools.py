"""
Phase 14 Part B: the Repository Assistant's two new tools -
list_repository_files (answers "which files have the most critical
issues") and repository_fix_all (answers "fix all the SQL injection
issues across the repo", optionally scoped to one rule_id). Both call the
EXACT same real engine the Repository dashboard's own UI uses
(storage.get_repository / api.routes._repository_fix_all_core) - no
separate or re-implemented logic. No network, no Ollama required.
"""
from __future__ import annotations

import io
import os
import tempfile

os.environ.setdefault("CG_DB_PATH", os.path.join(tempfile.mkdtemp(), "t.db"))

import app.api.github_scan as gs  # noqa: E402
from app.assistant import tools as T  # noqa: E402
from app.assistant import agent  # noqa: E402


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


def _scan_with_files(monkeypatch, files: dict[str, str], owner="repoasst", repo="demo"):
    meta = {"name": repo, "owner": owner, "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    monkeypatch.setattr(gs, "repository_metadata", lambda o, r: meta)
    monkeypatch.setattr(gs, "resolve_commit_sha", lambda o, r, ref: "deadbeef0000")
    tar_files = {f"{repo}-main/{path}": content for path, content in files.items()}
    monkeypatch.setattr(gs, "download_tarball", lambda o, r, ref: _make_tar(tar_files))
    return gs.scan_repository(f"https://github.com/{owner}/{repo}")


def _sql_file(suffix: str) -> str:
    return (
        f"def handler_{suffix}(user_input):\n"
        f"    query = \"SELECT * FROM t WHERE id = \" + user_input\n"
        f"    cursor.execute(query)\n"
        f"    return query\n"
    )


def _quiet_file() -> str:
    return "def clean():\n    return 1 + 1\n"


# ------------------------------------------------------------- list_repository_files

def test_list_repository_files_errors_clearly_with_no_repo_loaded():
    r = T.execute_tool("list_repository_files", {}, {})
    assert "error" in r
    assert "scan a repository" in r["error"].lower()


def test_list_repository_files_ranks_worst_first_by_default(monkeypatch):
    files = {"bad.py": _sql_file("bad"), "ok.py": _quiet_file()}
    scan = _scan_with_files(monkeypatch, files, owner="repoasst1", repo="demo1")
    ctx = {"repo_stored_id": scan["stored_id"]}
    r = T.execute_tool("list_repository_files", {}, ctx)
    assert "error" not in r
    assert r["total_files"] == 2
    assert r["files"][0]["file"] == "bad.py"
    assert r["files"][0]["counts"]["total"] > 0


def test_list_repository_files_respects_limit(monkeypatch):
    files = {f"m{i}.py": _sql_file(str(i)) for i in range(5)}
    scan = _scan_with_files(monkeypatch, files, owner="repoasst2", repo="demo2")
    ctx = {"repo_stored_id": scan["stored_id"]}
    r = T.execute_tool("list_repository_files", {"limit": 2}, ctx)
    assert len(r["files"]) == 2
    assert r["total_files"] == 5


# ------------------------------------------------------------- repository_fix_all tool

def test_repository_fix_all_tool_errors_clearly_with_no_repo_loaded():
    r = T.execute_tool("repository_fix_all", {}, {})
    assert "error" in r
    assert "scan a repository" in r["error"].lower()


def test_repository_fix_all_tool_fixes_everything_fixable_with_no_rule_filter(monkeypatch):
    files = {"a.py": _sql_file("a")}
    scan = _scan_with_files(monkeypatch, files, owner="repoasst3", repo="demo3")
    ctx = {"repo_stored_id": scan["stored_id"]}
    r = T.execute_tool("repository_fix_all", {}, ctx)
    assert "error" not in r
    assert r["total_fixed"] == 1
    assert r["files_changed"] == 1
    assert r["per_file_changed"][0]["file"] == "a.py"
    assert r["per_file_changed"][0]["after_findings"] < r["per_file_changed"][0]["before_findings"]


def test_repository_fix_all_tool_scoped_to_one_rule_id_leaves_other_rules_alone(monkeypatch):
    """"fix all the SQL injection issues" -> rule_id=CG-S104 - a file whose
    ONLY finding is a different rule must be left completely untouched,
    proving the scope is real, not cosmetic."""
    files = {
        "sql.py": _sql_file("x"),                              # CG-S104 - matches the filter
        "bare_except.py": "def f():\n    try:\n        return 1\n    except:\n        pass\n",  # CG-B201 - must NOT be touched
    }
    scan = _scan_with_files(monkeypatch, files, owner="repoasst4", repo="demo4")
    ctx = {"repo_stored_id": scan["stored_id"]}
    r = T.execute_tool("repository_fix_all", {"rule_id": "CG-S104"}, ctx)
    assert "error" not in r
    assert r["rule_filter"] == "CG-S104"
    changed_files = {f["file"] for f in r["per_file_changed"]}
    assert changed_files == {"sql.py"}
    assert "bare_except.py" not in changed_files


def test_repository_fix_all_tool_reuses_the_real_dashboard_engine_not_a_copy(monkeypatch):
    """Calls the actual HTTP endpoint's underlying core function - proves
    there is exactly one fix-all implementation, not a second one for the
    Assistant that could silently drift from the dashboard button."""
    from app.api import routes
    files = {"a.py": _sql_file("a")}
    scan = _scan_with_files(monkeypatch, files, owner="repoasst5", repo="demo5")
    ctx = {"repo_stored_id": scan["stored_id"]}
    calls = {"n": 0}
    real = routes._repository_fix_all_core

    def spy(*a, **k):
        calls["n"] += 1
        return real(*a, **k)

    import app.assistant.tools as tools_mod
    monkeypatch.setattr(routes, "_repository_fix_all_core", spy)
    r = tools_mod.execute_tool("repository_fix_all", {}, ctx)
    assert "error" not in r
    assert calls["n"] == 1


# ------------------------------------------------------------- LLM loop wiring (mocked - no Ollama)

def test_llm_loop_repository_scope_offers_the_two_new_tools(monkeypatch):
    monkeypatch.setattr(agent, "llm_available", lambda: True)
    captured = {}

    def fake(messages, schemas, max_tokens=600):
        captured["tool_names"] = {s["function"]["name"] for s in schemas}
        return {"role": "assistant", "content": "ok", "tool_calls": []}

    monkeypatch.setattr(agent, "llm_chat_with_tools", fake)
    monkeypatch.setattr(agent, "llm_config", lambda: {"model": "fake-model-1", "configured": True})
    ctx = {"scope": "repository", "repo_url": "https://github.com/a/b"}
    agent._run_llm("which files have the most critical issues?", ctx)
    assert "list_repository_files" in captured["tool_names"]
    assert "repository_fix_all" in captured["tool_names"]


def test_llm_loop_fix_all_the_sql_injection_issues_calls_the_real_tool_with_the_right_rule(monkeypatch):
    """Simulates the model correctly mapping a free-form request onto the
    tool + rule_id, then proves execute_tool() really runs the real engine
    against the real loaded repo (not a canned/mocked tool result)."""
    files = {"a.py": _sql_file("a"), "b.py": _quiet_file()}

    import pytest as _pytest
    mp = _pytest.MonkeyPatch()
    try:
        scan = _scan_with_files(mp, files, owner="repoasst6", repo="demo6")
        monkeypatch.setattr(agent, "llm_available", lambda: True)
        calls = {"n": 0}

        def fake(messages, schemas, max_tokens=600):
            calls["n"] += 1
            if calls["n"] == 1:
                return {"role": "assistant", "content": None, "tool_calls": [
                    {"id": "call_1", "name": "repository_fix_all", "arguments": {"rule_id": "CG-S104"}}]}
            tool_msg = next(m for m in messages if m["role"] == "tool")
            import json
            result = json.loads(tool_msg["content"])
            assert result["total_fixed"] == 1
            return {"role": "assistant", "content": "Fixed the SQL injection issue in a.py.", "tool_calls": []}

        monkeypatch.setattr(agent, "llm_chat_with_tools", fake)
        monkeypatch.setattr(agent, "llm_config", lambda: {"model": "fake-model-1", "configured": True})
        ctx = {"scope": "repository", "repo_url": "https://github.com/a/b", "repo_stored_id": scan["stored_id"]}
        result = agent._run_llm("fix all the SQL injection issues across the repo", ctx)
        assert result is not None
        assert "a.py" in result["reply"]
    finally:
        mp.undo()
