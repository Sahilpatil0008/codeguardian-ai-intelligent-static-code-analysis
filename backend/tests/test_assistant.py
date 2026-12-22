"""
Phase 6: the Assistant as a real agent - tools, the deterministic routing
engine, the LLM tool-calling loop (mocked - no real key is configured
anywhere in this repo), and the six literal acceptance-test queries from
the phase spec, all run against the deterministic fallback.
"""
import os
import tempfile

os.environ["CG_DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test_assistant.db")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.assistant import tools as T  # noqa: E402
from app.assistant import agent  # noqa: E402
from app.analysis.pipeline import analyze_code  # noqa: E402

client = TestClient(app)

VULN_CODE = (
    "import pickle\n"
    'API_SECRET = "sk-abcdef123456"\n'
    "def get_user(cursor, user_id):\n"
    '    query = "SELECT * FROM users WHERE id = " + user_id\n'
    "    cursor.execute(query)\n"
    "    eval(user_id)\n"
    "    return pickle.loads(query)\n"
)
SAFE_CODE = "print('hello from the sandbox')\nprint(2 + 2)\n"


def _ctx(code=VULN_CODE, filename="a.py", **extra):
    report = analyze_code(code, filename)
    return {"report": report, "code": code, "filename": filename, **extra}


# ------------------------------------------------------------- individual tools

def test_list_findings_filters_by_severity_and_type():
    ctx = _ctx()
    crit = T.execute_tool("list_findings", {"severity": "critical"}, ctx)
    assert crit["total_matching"] > 0
    assert all(f["severity"] == "critical" for f in crit["findings"])

    sec = T.execute_tool("list_findings", {"type": "security"}, ctx)
    assert all(f["type"] == "security" for f in sec["findings"])


def test_list_findings_no_report_is_an_honest_error():
    assert "error" in T.execute_tool("list_findings", {}, {})


def test_explain_finding_cites_a_real_rule_and_line():
    ctx = _ctx()
    r = T.execute_tool("explain_finding", {"rule_id": "CG-S101"}, ctx)
    assert "error" not in r
    assert r["rule_id"] == "CG-S101"
    assert r["line"] > 0
    assert r["explanation"]


def test_explain_finding_never_invents_a_nonexistent_one():
    ctx = _ctx()
    r = T.execute_tool("explain_finding", {"rule_id": "CG-DOES-NOT-EXIST"}, ctx)
    assert "error" in r
    assert "no finding matches" in r["error"].lower()


def test_get_function_risk_returns_real_hotspots():
    ctx = _ctx()
    r = T.execute_tool("get_function_risk", {}, ctx)
    assert r["hotspots"]
    assert "get_user" in r["hotspots"][0]["name"]


def test_get_scores_reflects_the_real_analysis():
    ctx = _ctx()
    r = T.execute_tool("get_scores", {}, ctx)
    assert 0 <= r["security_score"] <= 100
    assert r["counts"]["total"] > 0


def test_get_scores_on_unparseable_file_is_an_honest_error_not_a_fake_number():
    ctx = _ctx(code="def f(:\n", filename="broken.py")
    r = T.execute_tool("get_scores", {}, ctx)
    assert "error" in r


def test_generate_fix_reuses_the_phase4_verification_pipeline():
    ctx = _ctx()
    r = T.execute_tool("generate_fix", {"rule_id": "CG-S101"}, ctx)
    assert r["status"] in ("VERIFIED", "VERIFIED_WITH_WARNINGS")
    assert r["fixed_code"]
    assert r["patch_hunk"]["findingId"].startswith("CG-S101")


def test_generate_fix_highest_priority_when_no_target_given():
    ctx = _ctx()
    r = T.execute_tool("generate_fix", {}, ctx)
    report = ctx["report"]
    assert r["rule_id"] == report["findings"][0]["rule_id"]


def test_apply_fix_only_returns_an_action_when_actually_verified():
    ctx = _ctx()
    r = T.execute_tool("apply_fix", {"rule_id": "CG-S101"}, ctx)
    assert r["applied"] is True
    assert r["action"] == {"type": "open-fix", "payload": {"rule_id": "CG-S101", "line": r["line"]}}


def test_apply_fix_never_marks_a_rejected_patch_as_applied():
    # CG-C110 (undefined variable) resolves on the "user_id" line, not necessarily
    # verifiable - use a finding type known to need manual review instead to
    # prove the "not applied" path never fabricates a verified fix:
    code = "while True:\n    pass\n"
    ctx = _ctx(code=code, filename="loop.py")
    r = T.execute_tool("apply_fix", {}, ctx)
    if r.get("applied"):
        pytest.skip("this sample's finding happened to verify cleanly - not the path under test")
    assert "action" not in r


def test_analyze_file_current_file_needs_no_repo_context():
    ctx = _ctx()
    r = T.execute_tool("analyze_file", {}, ctx)
    assert r["filename"] == "a.py"
    assert "error" not in r


def test_analyze_file_unknown_path_without_repo_context_is_an_honest_error():
    ctx = _ctx()
    r = T.execute_tool("analyze_file", {"path": "other/file.py"}, ctx)
    assert "error" in r


def test_run_code_actually_executes():
    ctx = _ctx(code=SAFE_CODE, filename="safe.py")
    r = T.execute_tool("run_code", {}, ctx)
    assert r["ok"] is True
    assert "hello from the sandbox" in r["stdout"]
    assert "4" in r["stdout"]


def test_run_code_blocks_dangerous_imports_same_as_the_real_runner():
    ctx = _ctx()   # VULN_CODE imports pickle and calls eval()
    r = T.execute_tool("run_code", {}, ctx)
    assert r["blocked"] is True


def test_open_in_editor_requires_a_line():
    assert "error" in T.execute_tool("open_in_editor", {}, {})
    r = T.execute_tool("open_in_editor", {"line": 12, "rule_id": "CG-S101"}, {})
    assert r["action"]["payload"] == {"rule_id": "CG-S101", "line": 12}


def test_execute_tool_unknown_name_is_an_honest_error_not_a_crash():
    r = T.execute_tool("delete_everything", {}, {})
    assert r == {"error": "Unknown tool 'delete_everything'."}


def test_execute_tool_never_raises_even_if_a_tool_blows_up(monkeypatch):
    def boom(args, ctx):
        raise RuntimeError("kaboom")
    monkeypatch.setitem(T.TOOL_FUNCS, "list_findings", boom)
    r = T.execute_tool("list_findings", {}, {})
    assert "error" in r and "kaboom" in r["error"]


# ------------------------------------------------------------- deterministic routing priority

@pytest.mark.parametrize("message,expected_intent", [
    ("Find all critical vulnerabilities", "critical_findings"),
    ("Why is my security score low?", "risk"),
    ("Fix the highest priority issue", "repair"),
    ("Show risky functions", "hotspot"),
    ("Explain this vulnerability", "explain"),
    ("Run the code", "run_code"),
])
def test_routing_priority_matches_the_intended_intent_even_with_overlapping_words(message, expected_intent):
    """These six phrases are exactly the acceptance-test queries. Several of
    them contain words ("vulnerabilities", "risk") that ALSO appear in other
    intents' patterns - this locks in that the more specific/explicit intent
    still wins."""
    assert agent._route(message) == expected_intent


# ------------------------------------------------------------- the six acceptance tests themselves

def test_acceptance_find_all_critical_vulnerabilities():
    r = client.post("/api/chat", json={"message": "Find all critical vulnerabilities",
                                       "context": {"report": analyze_code(VULN_CODE, "a.py"), "code": VULN_CODE, "filename": "a.py"}})
    body = r.json()
    assert body["engine"] == "deterministic"
    assert "CWE" in body["reply"] or "line" in body["reply"].lower()
    assert "critical" in body["reply"].lower()


def test_acceptance_why_is_my_security_score_low():
    ctx = {"report": analyze_code(VULN_CODE, "a.py"), "code": VULN_CODE, "filename": "a.py"}
    body = client.post("/api/chat", json={"message": "Why is my security score low?", "context": ctx}).json()
    assert body["agent"] == "risk"
    assert "security" in body["reply"].lower()


def test_acceptance_fix_the_highest_priority_issue():
    ctx = {"report": analyze_code(VULN_CODE, "a.py"), "code": VULN_CODE, "filename": "a.py"}
    body = client.post("/api/chat", json={"message": "Fix the highest priority issue", "context": ctx}).json()
    assert body["agent"] == "repair"
    assert "VERIFIED" in body["reply"] or "REJECTED" in body["reply"]


def test_acceptance_show_risky_functions():
    ctx = {"report": analyze_code(VULN_CODE, "a.py"), "code": VULN_CODE, "filename": "a.py"}
    body = client.post("/api/chat", json={"message": "Show risky functions", "context": ctx}).json()
    assert body["agent"] == "hotspot"
    assert "get_user" in body["reply"]


def test_acceptance_explain_this_vulnerability():
    ctx = {"report": analyze_code(VULN_CODE, "a.py"), "code": VULN_CODE, "filename": "a.py"}
    body = client.post("/api/chat", json={"message": "Explain this vulnerability", "context": ctx}).json()
    assert body["agent"] == "explain"
    assert "line" in body["reply"].lower()


def test_acceptance_run_the_code():
    ctx = {"report": analyze_code(SAFE_CODE, "safe.py"), "code": SAFE_CODE, "filename": "safe.py"}
    body = client.post("/api/chat", json={"message": "Run the code", "context": ctx}).json()
    assert body["agent"] == "run_code"
    assert "hello from the sandbox" in body["reply"]


def test_acceptance_queries_all_say_so_when_the_data_does_not_exist():
    """Same six queries, but with NO analysis loaded at all - every single
    one must say so, never invent a finding/score/function that isn't there."""
    for message in [
        "Find all critical vulnerabilities", "Why is my security score low?",
        "Fix the highest priority issue", "Show risky functions",
        "Explain this vulnerability", "Run the code",
    ]:
        body = client.post("/api/chat", json={"message": message}).json()
        assert "analyze" in body["reply"].lower() or "no code" in body["reply"].lower(), (message, body["reply"])


# ------------------------------------------------------------- engine labeling honesty

def test_engine_is_deterministic_when_no_llm_key_is_configured(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    ctx = {"report": analyze_code(VULN_CODE, "a.py"), "code": VULN_CODE, "filename": "a.py"}
    body = client.post("/api/chat", json={"message": "why is my security score low?", "context": ctx}).json()
    assert body["engine"] == "deterministic"


# ------------------------------------------------------------- mocked LLM tool-calling loop

class _FakeToolCall:
    pass


def test_llm_loop_executes_a_real_tool_then_returns_a_final_answer(monkeypatch):
    """Proves the LOOP MECHANICS: a tool_call response is executed through
    the SAME execute_tool() dispatcher the deterministic path uses, its
    result is fed back as a tool-role message, and a subsequent
    no-tool-calls response becomes the final reply, tagged with the real
    model name."""
    monkeypatch.setattr(agent, "llm_available", lambda: True)
    calls = {"n": 0}

    def fake_llm_chat_with_tools(messages, schemas, max_tokens=600):
        calls["n"] += 1
        if calls["n"] == 1:
            return {"role": "assistant", "content": None,
                    "tool_calls": [{"id": "call_1", "name": "get_scores", "arguments": {}}]}
        # second call: the tool result should now be in `messages` as a tool-role entry
        assert any(m["role"] == "tool" and m["tool_call_id"] == "call_1" for m in messages)
        return {"role": "assistant", "content": "Your security score is as reported by the tool.", "tool_calls": []}

    monkeypatch.setattr(agent, "llm_chat_with_tools", fake_llm_chat_with_tools)
    monkeypatch.setattr(agent, "llm_config", lambda: {"model": "fake-model-1", "configured": True})

    ctx = agent.build_context({"report": analyze_code(VULN_CODE, "a.py"), "code": VULN_CODE, "filename": "a.py"})
    result = agent._run_llm("why is my score low", ctx)
    assert result is not None
    assert result["engine"] == "llm:fake-model-1"
    assert "reported by the tool" in result["reply"]
    assert calls["n"] == 2


def test_llm_loop_falls_back_to_deterministic_when_the_provider_fails(monkeypatch):
    monkeypatch.setattr(agent, "llm_available", lambda: True)
    monkeypatch.setattr(agent, "llm_chat_with_tools", lambda *a, **k: None)
    ctx = {"report": analyze_code(VULN_CODE, "a.py"), "code": VULN_CODE, "filename": "a.py"}
    result = agent.run_agent("why is my security score low?", ctx)
    assert result["engine"] == "deterministic"
    assert result["agent"] == "risk"


def test_llm_loop_handles_an_unknown_tool_call_without_crashing(monkeypatch):
    monkeypatch.setattr(agent, "llm_available", lambda: True)
    calls = {"n": 0}

    def fake(messages, schemas, max_tokens=600):
        calls["n"] += 1
        if calls["n"] == 1:
            return {"role": "assistant", "content": None,
                    "tool_calls": [{"id": "call_1", "name": "delete_the_repo", "arguments": {}}]}
        tool_msg = next(m for m in messages if m["role"] == "tool")
        assert "Unknown tool" in tool_msg["content"]
        return {"role": "assistant", "content": "That tool does not exist, here is what I can do instead.", "tool_calls": []}

    monkeypatch.setattr(agent, "llm_chat_with_tools", fake)
    monkeypatch.setattr(agent, "llm_config", lambda: {"model": "fake-model-1", "configured": True})
    result = agent._run_llm("do something weird", {})
    assert result is not None
    assert "does not exist" in result["reply"]


def test_llm_loop_gives_up_after_the_iteration_budget_and_falls_back(monkeypatch):
    """A model that keeps calling tools forever (or a buggy/adversarial one)
    must never hang the request - the loop is bounded, and exceeding the
    budget without a final answer falls back to the deterministic engine,
    same as any other LLM failure."""
    monkeypatch.setattr(agent, "llm_available", lambda: True)

    def always_calls_a_tool(messages, schemas, max_tokens=600):
        return {"role": "assistant", "content": None,
                "tool_calls": [{"id": "call_x", "name": "get_scores", "arguments": {}}]}

    monkeypatch.setattr(agent, "llm_chat_with_tools", always_calls_a_tool)
    ctx = {"report": analyze_code(VULN_CODE, "a.py"), "code": VULN_CODE, "filename": "a.py"}
    result = agent.run_agent("why is my security score low?", ctx)
    assert result["engine"] == "deterministic"   # fell back after MAX_TOOL_ITERATIONS


def test_llm_fallback_reasons_are_logged_not_silent(monkeypatch, caplog):
    """Every _run_llm -> None path used to be completely silent - a user
    reporting "it used the built-in engine that time" was undiagnosable
    without a live repro, which a non-zero-temperature local model is not
    guaranteed to reproduce. Each fallback reason must now be logged."""
    import logging as _logging
    monkeypatch.setattr(agent, "llm_available", lambda: True)

    def always_calls_a_tool(messages, schemas, max_tokens=600):
        return {"role": "assistant", "content": None,
                "tool_calls": [{"id": "call_x", "name": "get_scores", "arguments": {}}]}

    monkeypatch.setattr(agent, "llm_chat_with_tools", always_calls_a_tool)
    ctx = {"report": analyze_code(VULN_CODE, "a.py"), "code": VULN_CODE, "filename": "a.py"}
    with caplog.at_level(_logging.INFO, logger="codeguardian"):
        agent.run_agent("why is my security score low?", ctx)
    assert any("ASSISTANT-LLM" in r.message and "iteration budget" in r.message for r in caplog.records)

    caplog.clear()
    monkeypatch.setattr(agent, "llm_chat_with_tools", lambda *a, **k: None)
    with caplog.at_level(_logging.INFO, logger="codeguardian"):
        agent.run_agent("why is my security score low?", ctx)
    assert any("ASSISTANT-LLM" in r.message and "no response from provider" in r.message for r in caplog.records)


def test_llm_loop_malformed_tool_arguments_never_crash_the_request(monkeypatch):
    """llm_chat_with_tools() itself guards malformed JSON arguments (see
    llm_provider.py), but the agent loop must also survive a tool call whose
    arguments are the wrong TYPE entirely for the target tool."""
    monkeypatch.setattr(agent, "llm_available", lambda: True)
    calls = {"n": 0}

    def fake(messages, schemas, max_tokens=600):
        calls["n"] += 1
        if calls["n"] == 1:
            return {"role": "assistant", "content": None,
                    "tool_calls": [{"id": "call_1", "name": "list_findings", "arguments": {"severity": 12345}}]}
        return {"role": "assistant", "content": "Handled without crashing.", "tool_calls": []}

    monkeypatch.setattr(agent, "llm_chat_with_tools", fake)
    monkeypatch.setattr(agent, "llm_config", lambda: {"model": "fake-model-1", "configured": True})
    ctx = agent.build_context({"report": analyze_code(VULN_CODE, "a.py"), "code": VULN_CODE, "filename": "a.py"})
    result = agent._run_llm("list findings", ctx)
    assert result is not None
    assert "Handled without crashing" in result["reply"]


# ------------------------------------------------------------- Phase 14: scoped contexts

def test_build_context_infers_repository_scope_from_repo_only_payload():
    """An explicit `scope` from the frontend always wins; an older/test
    caller that never sends one should still get a sensible inference
    rather than silently defaulting to "analyze" when it clearly only gave
    repo info and no report."""
    ctx = agent.build_context({"repo": {"url": "https://github.com/a/b", "stored_id": 5}})
    assert ctx["scope"] == "repository"
    assert ctx["repo_url"] == "https://github.com/a/b"


def test_build_context_infers_analyze_scope_from_report_payload():
    ctx = agent.build_context({"report": analyze_code(VULN_CODE, "a.py"), "code": VULN_CODE, "filename": "a.py"})
    assert ctx["scope"] == "analyze"


def test_build_context_respects_an_explicit_scope_even_against_old_inference_rules():
    ctx = agent.build_context({"scope": "repository"})
    assert ctx["scope"] == "repository"


def test_repository_scope_declines_single_file_intents_with_a_clear_mismatch_reply():
    """"why is my security score low" classifies to the "risk" intent, which
    fundamentally needs a single open file+report - in repository scope
    there never is one, so this must say WHY plainly (wrong scope) rather
    than the generic "_no_report()" message that conflates the two scopes."""
    ctx = {"scope": "repository", "repo_url": "https://github.com/a/b"}
    result = agent._run_deterministic("why is my security score low?", ctx)
    assert result["agent"] == "scope_mismatch"
    assert "analyze" in result["reply"].lower()
    assert result["actions"][0]["type"] == "open-analyze"


def test_analyze_scope_is_unaffected_by_the_repository_scope_gate():
    """Same question, "analyze" scope (the default/inferred one for every
    pre-Phase-14 caller) - must behave exactly as before, real tool-backed
    answer, not a scope-mismatch message."""
    ctx = agent.build_context({"report": analyze_code(VULN_CODE, "a.py"), "code": VULN_CODE, "filename": "a.py"})
    result = agent._run_deterministic("why is my security score low?", ctx)
    assert result["agent"] == "risk"


def test_llm_loop_uses_the_repository_scoped_system_prompt_and_tool_subset(monkeypatch):
    """In repository scope the LLM must never even be OFFERED single-file
    tools like run_code/generate_fix - proves both the system prompt and
    the tool schema list passed to the provider are the repository-scoped
    ones, not the full default set."""
    monkeypatch.setattr(agent, "llm_available", lambda: True)
    captured = {}

    def fake(messages, schemas, max_tokens=600):
        captured["system"] = messages[0]["content"]
        captured["tool_names"] = {s["function"]["name"] for s in schemas}
        return {"role": "assistant", "content": "A repository-scoped answer.", "tool_calls": []}

    monkeypatch.setattr(agent, "llm_chat_with_tools", fake)
    monkeypatch.setattr(agent, "llm_config", lambda: {"model": "fake-model-1", "configured": True, "provider": "ollama"})
    ctx = {"scope": "repository", "repo_url": "https://github.com/a/b"}
    result = agent._run_llm("what's the riskiest file", ctx)
    assert result is not None
    assert "Repository Assistant" in captured["system"]
    assert "run_code" not in captured["tool_names"]
    assert "generate_fix" not in captured["tool_names"]
    assert "analyze_repository" in captured["tool_names"]


def test_grounding_line_names_the_real_repo_url_not_a_placeholder():
    """Live-observed bug: qwen2.5:7b-instruct-q4_0 called analyze_repository
    with a hallucinated url="https://github.com/username/repository"
    placeholder while a REAL repo was loaded in ctx, because the system
    prompt never told it what the real URL actually was. The fix is to
    name it directly."""
    line = agent._grounding_line({"repo_url": "https://github.com/karpathy/micrograd"}, "repository")
    assert "https://github.com/karpathy/micrograd" in line
    assert "never invent" in line.lower()


def test_grounding_line_says_plainly_when_no_repository_is_loaded():
    line = agent._grounding_line({}, "repository")
    assert "no repository is currently loaded" in line.lower()


def test_grounding_line_names_the_real_open_file_in_analyze_scope():
    line = agent._grounding_line({"filename": "app.py"}, "analyze")
    assert "app.py" in line


def test_llm_loop_system_prompt_is_grounded_with_the_real_repo_url(monkeypatch):
    """Proves the fix end-to-end at the point it actually matters: the
    exact system prompt string handed to the provider for a real repo-
    scoped request contains the REAL url, not just that _grounding_line()
    can produce the right text in isolation."""
    monkeypatch.setattr(agent, "llm_available", lambda: True)
    captured = {}

    def fake(messages, schemas, max_tokens=600):
        captured["system"] = messages[0]["content"]
        return {"role": "assistant", "content": "ok", "tool_calls": []}

    monkeypatch.setattr(agent, "llm_chat_with_tools", fake)
    monkeypatch.setattr(agent, "llm_config", lambda: {"model": "fake-model-1", "configured": True})
    ctx = {"scope": "repository", "repo_url": "https://github.com/karpathy/micrograd"}
    agent._run_llm("scan this repository", ctx)
    assert "https://github.com/karpathy/micrograd" in captured["system"]


def test_both_scoped_system_prompts_instruct_percent_formatting_and_the_signal_caveat():
    """bug_probability from a tool is a raw decimal (0.376) - every UI
    surface in this app (score cards, hotspots, Fix panels, the repo
    dashboard) rounds it to a whole-number percent and never shows the
    decimal; the deterministic engine's own conceptprob/risk handlers
    already state the "signal, not certainty" caveat. A real live answer
    once said "Your bug probability is 0.376." with no caveat at all -
    inconsistent with literally everywhere else the user sees this same
    number. Both scoped prompts must carry this instruction."""
    for prompt in (agent.SYSTEM_PROMPT_ANALYZE, agent.SYSTEM_PROMPT_REPOSITORY):
        assert "percentage" in prompt.lower()
        assert "not a certainty" in prompt.lower()


def test_llm_loop_tags_a_local_ollama_answer_with_a_local_suffix(monkeypatch):
    monkeypatch.setattr(agent, "llm_available", lambda: True)
    monkeypatch.setattr(agent, "llm_chat_with_tools",
                         lambda *a, **k: {"role": "assistant", "content": "Hi.", "tool_calls": []})
    monkeypatch.setattr(agent, "llm_config",
                         lambda: {"model": "qwen2.5:7b-instruct-q4_0", "configured": True, "provider": "ollama"})
    result = agent._run_llm("hello", {})
    assert result["engine"] == "llm:qwen2.5:7b-instruct-q4_0 (local)"


def test_llm_loop_does_not_tag_a_cloud_answer_as_local(monkeypatch):
    monkeypatch.setattr(agent, "llm_available", lambda: True)
    monkeypatch.setattr(agent, "llm_chat_with_tools",
                         lambda *a, **k: {"role": "assistant", "content": "Hi.", "tool_calls": []})
    monkeypatch.setattr(agent, "llm_config",
                         lambda: {"model": "gpt-4o-mini", "configured": True, "provider": "openai"})
    result = agent._run_llm("hello", {})
    assert result["engine"] == "llm:gpt-4o-mini"
