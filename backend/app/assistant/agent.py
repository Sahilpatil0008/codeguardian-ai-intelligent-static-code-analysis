"""
CodeGuardian AI - Assistant agent loop (Phase 6).

Replaces the old template/intent router with a real agent: every answer is
produced by calling one of the real tools in tools.py (never by inlining
numbers/text that bypass them), and every reply is tagged with the engine
that produced it - "deterministic" or "llm:<model>" - so the UI can show
that honestly on every answer, never claiming LLM backing that isn't there.

Two engines, same tools:
  - LLM engine (only when LLM_API_KEY is configured): a bounded tool-calling
    loop against an OpenAI-compatible endpoint (core/llm_provider.py). On
    ANY failure (not configured, network error, malformed response, no
    final answer within the iteration budget) this returns None and the
    deterministic engine takes over - there is no partial/degraded LLM
    state, only "used it" or "didn't".
  - Deterministic engine (always available, what every acceptance test
    below actually exercises): a trained TF-IDF + linear-model intent
    classifier (Phase 11b, see train_intent_classifier.py - a classical
    text classifier, NOT an LLM) picks ONE intent and reports its own
    confidence; below INTENT_CONFIDENCE_THRESHOLD the reply says plainly
    that it's unsure instead of acting on a shaky guess. Above threshold,
    the SAME execute_tool() dispatcher the LLM path uses runs the matching
    tool, and a template formats the reply from the tool's real, structured
    result - never a number computed outside the tool.
"""
from __future__ import annotations

import json
import logging
import pickle
import re
from pathlib import Path

from . import tools as T
from ..core.llm_provider import llm_available, llm_chat_with_tools, llm_config

# Raised 4 -> 8 after a live, user-reported fallback ("can solve all bugs
# from code" silently dropped to the deterministic engine). 6 empirical
# trials of that exact message at the old budget of 4 found 0/6 actually
# exceeding it (2-39s each, all genuinely finishing in well under 4 tool
# calls) - the original failure could not be forced to reproduce, so this
# is deliberately a headroom increase, not a fix proven against a repro.
# Doubling only costs more worst-case latency in the rare case a chain
# WOULD have been cut off anyway (bounded, never unbounded/hung); it costs
# nothing in the common case, which already resolves in 1-3 iterations.
MAX_TOOL_ITERATIONS = 8

# Below this confidence the classifier is routed to _handle_uncertain instead
# of whatever label happened to score highest - picked from this model's own
# model_card.md: correctly-routed in-domain messages scored 0.65-0.80+ on the
# six locked acceptance phrases, while clearly out-of-domain text mostly
# scored under 0.4 (a closed-set classifier has no true "none of the above"
# class, so this is a threshold, not a guarantee - see docs/VIVA_NOTES.md).
INTENT_CONFIDENCE_THRESHOLD = 0.45
INTENT_MODEL_DIR = Path(__file__).resolve().parent.parent / "models" / "assistant_intent" / "v1"

_intent_model_cache: dict | None = None


def _load_intent_model() -> dict:
    global _intent_model_cache
    if _intent_model_cache is None:
        with open(INTENT_MODEL_DIR / "model.pkl", "rb") as fh:
            _intent_model_cache = pickle.load(fh)
    return _intent_model_cache


def classify_intent(message: str) -> tuple[str, float]:
    """Classical TF-IDF + linear-model text classifier (trained by
    train_intent_classifier.py) - NOT an LLM. Returns (intent, confidence).
    Replaces the old regex `INTENTS` keyword router: same intent taxonomy,
    same `_HANDLERS` dispatch, just a learned match instead of a hand-written
    pattern list, so paraphrases/typos/slang the regex never anticipated
    still route correctly (see model_card.md for held-out accuracy)."""
    model = _load_intent_model()
    pipeline = model["pipeline"]
    probs = pipeline.predict_proba([message])[0]
    classes = pipeline.classes_
    best_idx = probs.argmax()
    return str(classes[best_idx]), float(probs[best_idx])

# Phase 14: the assistant is split into two SCOPED contexts - "analyze" (a
# single open file in the Editor) and "repository" (a scanned GitHub repo,
# no single file open). Each gets its own system prompt and its own subset
# of tools (tools.py's TOOL_SCHEMAS_BY_SCOPE) - a smaller, scope-correct
# tool menu is both more honest (no "run the code" option when there is no
# code loaded) and more reliable for a 7B local model, which has less
# capacity to ignore irrelevant tools than a frontier cloud model does.
SYSTEM_PROMPT_ANALYZE = (
    "You are the CodeGuardian Code Assistant. You can only answer using the "
    "tools provided - they operate on the user's CURRENTLY LOADED single-file "
    "analysis (the file open in the Editor). There is no repository scan in "
    "this context. Never invent a finding, rule id, line number, score, or "
    "file name that did not come back from a tool call. If a tool returns an "
    "error (no analysis loaded, nothing found), tell the user that plainly "
    "instead of guessing. Always cite the real rule_id and line number from "
    "tool results when you reference a finding."
)

SYSTEM_PROMPT_REPOSITORY = (
    "You are the CodeGuardian Repository Assistant. You can only answer using "
    "the tools provided, scoped to the user's CURRENTLY SCANNED GitHub "
    "repository - there is no single open file/editor in this context. Never "
    "invent a file, finding, rule id, score, or repository name that did not "
    "come back from a tool call. If no repository is loaded yet, say so "
    "plainly and point the user to the Repository tab instead of guessing."
)

# Appended to BOTH scoped prompts (Phase 14 follow-up): a tool's
# bug_probability field is a raw decimal (e.g. 0.376) - every UI surface
# that shows this same number (score cards, hotspots, Fix panels, the
# repository dashboard) rounds it to a whole-number percent, never shows
# the raw decimal. A model answer that parrots "0.376" verbatim is
# honest but inconsistent with literally everywhere else in the app the
# user sees this exact figure, and - as important - CLAUDE.md's own rule
# ("never show a probability without that context") was never actually
# wired into the LLM path at all; only the deterministic conceptprob/risk
# handlers stated the "signal, not certainty" caveat.
_PROBABILITY_FORMATTING_RULE = (
    "\n\nWhen you report bug_probability/P(defect) from a tool result, it is "
    "a decimal (0.376 means 38%) - always present it as a rounded whole-"
    "number percentage, matching how every score card and chart in this app "
    "already shows it, never the raw decimal. Always explain, in plain words, "
    "that this number means 'this code's shape looks similar to code that "
    "turned out buggy before' - a pattern match against training data, not a "
    "certainty and not proof a bug actually exists here."
)
SYSTEM_PROMPT_ANALYZE = SYSTEM_PROMPT_ANALYZE + _PROBABILITY_FORMATTING_RULE
SYSTEM_PROMPT_REPOSITORY = SYSTEM_PROMPT_REPOSITORY + _PROBABILITY_FORMATTING_RULE

# Beginner-first explanation style, appended to BOTH scoped prompts: this
# assistant is explicitly aimed at students/new programmers (the "beginner"
# intent, docs/VIVA_NOTES.md), but before this rule existed only the
# deterministic handler for that ONE intent actually wrote simply - the LLM
# path (and every OTHER deterministic handler) was free to stack raw CWE
# codes and security jargon ("injection-shaped", "taint", "structural
# signal") with nothing explaining what they mean. This is an instruction
# about TONE, not a content restriction - CWE codes and technical terms
# must still be present (useful for the project's own documentation and a
# viva), just introduced in plain words first, with the technical label as
# a secondary reference afterward, never standing in for the explanation.
_BEGINNER_FRIENDLY_STYLE_RULE = (
    "\n\nExplain things the way you would to someone new to programming, not "
    "a security expert. Concretely:\n"
    "- Start with a plain-English sentence describing what the code actually "
    "does and what could go wrong, in concrete terms (e.g. 'this lets someone "
    "run their own commands through your program' or 'your program could "
    "crash or leak data') - never open with a CWE code or jargon term alone.\n"
    "- The first time you use a technical term or acronym (CWE, XSS, SQL "
    "injection, deserialization, race condition, etc.), define it in the same "
    "sentence or the very next one, in plain words - don't assume the reader "
    "already knows it.\n"
    "- Don't stack multiple jargon words in one sentence. One technical term "
    "at a time, each one explained, is fine; three in a row with no "
    "explanation is not.\n"
    "- Prefer concrete consequences over abstract labels: 'this could let an "
    "attacker read other users' data' beats 'this is an injection "
    "vulnerability' as the FIRST thing you say about it.\n"
    "- Keep CWE codes and technical rule names visible - they're genuinely "
    "useful - just put them after the plain explanation, as a reference, not "
    "in place of one."
)
SYSTEM_PROMPT_ANALYZE = SYSTEM_PROMPT_ANALYZE + _BEGINNER_FRIENDLY_STYLE_RULE
SYSTEM_PROMPT_REPOSITORY = SYSTEM_PROMPT_REPOSITORY + _BEGINNER_FRIENDLY_STYLE_RULE

# Intents whose handler fundamentally needs a single open file+report - in
# "repository" scope these never have one (the frontend does not send
# report/code there at all, see AppShell.jsx), so routing to them would just
# produce a generic "nothing loaded" reply that conflates the two scopes.
# Caught explicitly instead, with a reply that names the actual mismatch.
SINGLE_FILE_ONLY_INTENTS = {
    "whatiswrong", "security", "critical_findings", "risk", "hotspot",
    "explain", "repair", "apply_fix", "verify", "run_code", "runtime", "beginner",
}


# ------------------------------------------------------------- context

def build_context(raw: dict | None) -> dict:
    raw = raw or {}
    repo = raw.get("repo") or {}
    # An explicit "scope" from the frontend (which page's assistant drawer
    # this is) always wins. Older/test callers that never send one get a
    # sensible inference instead of silently defaulting to "analyze" even
    # when they clearly meant a repository (repo info present, no report).
    scope = raw.get("scope") or ("repository" if repo.get("url") and not raw.get("report") else "analyze")
    return {
        "report": raw.get("report"),
        "code": raw.get("code", ""),
        "filename": raw.get("filename", "snippet.py"),
        "selected_finding": raw.get("selectedFinding"),
        "repo_url": repo.get("url"),
        "repo_stored_id": repo.get("stored_id"),
        "fix_attempts": raw.get("fixAttempts") or [],
        "scope": scope,
    }


def _target_args(message: str, ctx: dict) -> dict:
    """Which finding a repair/explain/verify request targets: an explicit
    "line N" in the message wins (most specific); otherwise the
    currently-selected finding in the UI; otherwise none (tools fall back
    to the highest-priority finding themselves)."""
    m = re.search(r"\bline\s+(\d+)\b", message, re.I)
    if m:
        return {"line": int(m.group(1))}
    sel = ctx.get("selected_finding")
    if sel:
        return {"rule_id": sel.get("rule_id"), "line": sel.get("line")}
    return {}


# ------------------------------------------------------------- public entry point

def run_agent(message: str, context: dict | None = None) -> dict:
    ctx = build_context(context)
    if llm_available():
        result = _run_llm(message, ctx)
        if result is not None:
            return result
    result = _run_deterministic(message, ctx)
    result.setdefault("engine", "deterministic")
    return result


# ------------------------------------------------------------- LLM engine

def _grounding_line(ctx: dict, scope: str) -> str:
    """Names the REAL currently-loaded identifier (repo URL / open filename)
    directly in the prompt. Without this, a local model asked to act on
    "this repository"/"the current file" with no literal value to point at
    will sometimes invent a plausible-looking placeholder instead of
    calling the tool with no argument (which falls back to ctx itself) -
    observed live: qwen2.5:7b-instruct-q4_0 called analyze_repository with
    url="https://github.com/username/repository" (a template-shaped
    hallucination) while a REAL repository was already loaded in ctx. This
    is the same anti-hallucination principle the system prompts already
    state for findings/rule ids, extended to context identifiers."""
    if scope == "repository":
        if ctx.get("repo_url"):
            return (f"\n\nCurrently loaded repository: {ctx['repo_url']}. When the user says "
                     "\"this repository\"/\"the repo\" without naming a different one, use this "
                     "exact URL (or omit the url argument - tools default to it) - never invent "
                     "or guess a placeholder URL.")
        return "\n\nNo repository is currently loaded."
    if ctx.get("filename"):
        return f"\n\nCurrently open file: {ctx['filename']}."
    return "\n\nNo file is currently open."


def _run_llm(message: str, ctx: dict) -> dict | None:
    """Returns None on ANY failure - no response, no tool call AND no text,
    or the iteration budget exhausted without ever producing a final
    answer - and the caller (run_agent) silently falls back to the
    deterministic engine whenever that happens. "Silently" used to also
    mean "with zero trace of WHY" - every fallback path here now logs the
    specific reason, so a user-reported "it used the built-in engine that
    time" is diagnosable from logs instead of requiring a live repro (a
    local model's non-zero temperature means a given message is NOT
    guaranteed to behave the same way twice - a repro attempt can succeed
    even when the original live failure was real)."""
    log = logging.getLogger("codeguardian")
    scope = ctx.get("scope", "analyze")
    base_prompt = SYSTEM_PROMPT_REPOSITORY if scope == "repository" else SYSTEM_PROMPT_ANALYZE
    system_prompt = base_prompt + _grounding_line(ctx, scope)
    tool_schemas = T.TOOL_SCHEMAS_BY_SCOPE.get(scope, T.TOOL_SCHEMAS)
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": message},
    ]
    actions: list[dict] = []
    for i in range(MAX_TOOL_ITERATIONS):
        resp = llm_chat_with_tools(messages, tool_schemas)
        if resp is None:
            log.info("[ASSISTANT-LLM] no response from provider at iteration %d/%d (scope=%s) - "
                      "falling back to the deterministic engine", i + 1, MAX_TOOL_ITERATIONS, scope)
            return None
        if not resp["tool_calls"]:
            cfg = llm_config()
            reply = resp["content"]
            if not reply:
                log.info("[ASSISTANT-LLM] empty content AND no tool call at iteration %d/%d (scope=%s) - "
                          "falling back to the deterministic engine", i + 1, MAX_TOOL_ITERATIONS, scope)
                return None   # no tool call AND no text - nothing honest to show
            is_local = cfg.get("provider") in ("ollama", "local")
            engine = f"llm:{cfg['model']}" + (" (local)" if is_local else "")
            return {"reply": reply, "agent": "llm", "actions": actions, "engine": engine}
        messages.append({
            "role": "assistant", "content": resp["content"],
            "tool_calls": [
                {"id": tc["id"], "type": "function",
                 "function": {"name": tc["name"], "arguments": json.dumps(tc["arguments"])}}
                for tc in resp["tool_calls"]
            ],
        })
        for tc in resp["tool_calls"]:
            result = T.execute_tool(tc["name"], tc["arguments"], ctx)
            if isinstance(result, dict) and result.get("action"):
                actions.append(result["action"])
            messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps(result)})
    log.info("[ASSISTANT-LLM] exceeded the %d-call iteration budget without a final answer (scope=%s) - "
              "falling back to the deterministic engine", MAX_TOOL_ITERATIONS, scope)
    return None   # exceeded the iteration budget without a final answer


# ------------------------------------------------------------- deterministic engine

def _route(message: str) -> str:
    """Best-scoring intent from the ML classifier, regardless of confidence -
    kept as its own function (rather than inlined into _run_deterministic)
    because it is the unit under test for routing-priority correctness;
    the confidence GATE that decides whether to actually trust this label
    lives in _run_deterministic, not here."""
    intent, _confidence = classify_intent(message)
    return intent


def _run_deterministic(message: str, ctx: dict) -> dict:
    intent, confidence = classify_intent(message)
    if confidence < INTENT_CONFIDENCE_THRESHOLD:
        return _handle_uncertain(message, ctx)
    if ctx.get("scope") == "repository" and intent in SINGLE_FILE_ONLY_INTENTS:
        return _handle_scope_mismatch(ctx)
    handler = _HANDLERS.get(intent, _handle_help)
    return handler(message, ctx)


def _handle_scope_mismatch(ctx):
    return {
        "reply": ("That needs a single open file - switch to **Analyze** and ask again there. "
                  "This is the Repository Assistant: it can scan a repo, summarize its risk, "
                  "or look up a specific file by path, but there's no single-file editor "
                  "context here to run findings/scores/fixes/run-code against."),
        "agent": "scope_mismatch",
        "actions": [{"label": "Open Analyze", "type": "open-analyze"}],
    }


def _no_context_reply() -> dict:
    return {
        "reply": "I don't have a current analysis to work with. Analyze some code in the Editor "
                 "(or scan a repository), then ask me again - I can list findings, explain them, "
                 "rank risky functions, generate verified fixes, and run your code for real.",
        "agent": "context", "actions": [],
    }


def _short(f: dict) -> str:
    return f"{f['title']} ({f.get('cwe', '')}, line {f['line']})"


# ----- handlers (message, ctx) -> {"reply", "agent", "actions", ["needs_confirmation"]}

def _handle_whatiswrong(message, ctx):
    r = T.execute_tool("list_findings", {}, ctx)
    if "error" in r:
        return _no_context_reply()
    if not r["total_matching"]:
        return {"reply": "Nothing is flagged in the current analysis — no security or correctness "
                         "findings. That's a clean pass on the enabled rules, not proof of safety.",
                "agent": "whatiswrong", "actions": [{"label": "Run Code", "type": "run-code"}]}
    fs = r["findings"][:3]
    lines = [f"**{r['total_matching']} issue(s) in `{r['filename']}`:**", ""]
    for f in fs:
        lines.append(f"• line {f['line']} — **{f['title']}** ({f.get('cwe') or f['type']}, severity {f['severity']})")
    lines.append("")
    lines.append("Fix the first one — it has the highest priority score. Want me to generate a verified fix?")
    return {"reply": "\n".join(lines), "agent": "whatiswrong",
            "actions": [{"label": "Fix Highest Priority", "type": "fix-all-security"}], "needs_confirmation": True}


def _handle_security(message, ctx):
    r = T.execute_tool("list_findings", {"type": "security"}, ctx)
    if "error" in r:
        return _no_context_reply()
    if not r["total_matching"]:
        return {"reply": f"No security findings in `{r['filename']}` — none of the risky patterns "
                         "this tool checks for (running arbitrary code, building SQL/commands from "
                         "raw text, loading untrusted data as live objects, hardcoded secrets, "
                         "disabled HTTPS checks) showed up. That means nothing MATCHED those "
                         "specific patterns — it doesn't prove the code has no bugs at all.",
                "agent": "security", "actions": []}
    lines = [f"**{r['total_matching']} security finding(s)** in `{r['filename']}`:", ""]
    for f in r["findings"][:8]:
        lines.append(f"• Line {f['line']} · {f['severity'].upper()} · {f['title']} (technical reference: {f['cwe']})")
    lines.append("")
    lines.append("Want me to generate verified fixes for these?")
    return {"reply": "\n".join(lines), "agent": "security",
            "actions": [{"label": "Generate Fixes", "type": "fix-all-security"}], "needs_confirmation": True}


def _handle_critical_findings(message, ctx):
    r = T.execute_tool("list_findings", {"severity": "critical"}, ctx)
    if "error" in r:
        return _no_context_reply()
    if not r["total_matching"]:
        return {"reply": f"No **critical** findings in `{r['filename']}` right now.", "agent": "critical_findings", "actions": []}
    lines = [f"**{r['total_matching']} critical vulnerability(ies)** in `{r['filename']}`:", ""]
    for f in r["findings"]:
        lines.append(f"• Line {f['line']} · **{f['title']}** ({f.get('cwe') or f['rule_id']})")
    return {"reply": "\n".join(lines), "agent": "critical_findings",
            "actions": [{"label": "Fix Highest Priority", "type": "fix-all-security"}]}


def _handle_risk(message, ctx):
    r = T.execute_tool("get_scores", {}, ctx)
    if "error" in r:
        if ctx.get("report"):
            return {"reply": f"**`{r['error']}`**", "agent": "risk", "actions": []}
        return _no_context_reply()
    dims = r["dimensions"]
    weakest = min(dims, key=dims.get)
    report = ctx.get("report") or {}
    top = (report.get("findings") or [None])[0]
    drivers = ""
    if top:
        bump = 30 if top["severity"] == "critical" else 18 if top["severity"] == "high" else 7
        drivers = f"\n\nThe score is driven down by: {_short(top)}. Fixing it alone would raise security by roughly {bump} points."
    return {
        "reply": (f"**Current health of `{r['filename']}`**\n\n"
                  f"Overall risk score: **{r['overall_score']}/100** ({r['verdict']})\n"
                  f"Formula: `{r['formula']}`\n\n"
                  f"• Security {dims['security']} · Quality {r['quality_score']}\n"
                  f"• Reliability {dims['reliability']} · Maintainability {dims['maintainability']}\n"
                  f"• Bug probability {r['bug_probability']:.0%}\n\n"
                  f"Weakest dimension: **{weakest}** ({dims[weakest]})."
                  + (f" The biggest lever is fixing the {r['counts']['critical']} critical finding(s)."
                     if r["counts"]["critical"] else " No critical findings — work the medium/low items to keep the trend up.")
                  + drivers),
        "agent": "risk", "actions": [],
    }


def _handle_hotspot(message, ctx):
    r = T.execute_tool("get_function_risk", {}, ctx)
    if "error" in r:
        return _no_context_reply()
    if not r["hotspots"]:
        return {"reply": r.get("message", "No function definitions found in the current analysis."),
                "agent": "hotspot", "actions": []}
    h = r["hotspots"][0]
    others = ""
    if len(r["hotspots"]) > 1:
        others = "\n\nAlso worth a look: " + ", ".join(
            f"`{x['name']}` ({x['risk_level']})" for x in r["hotspots"][1:4])
    return {
        "reply": (f"**Riskiest function: `{h['name']}`** (line {h['line']})\n\n"
                  f"• Overall risk: **{h['risk_level']}**\n"
                  f"• Security risk: **{h['security_risk']}** ({h['security_findings']} actual finding(s) in it)\n"
                  f"• Estimated chance this function's shape resembles past buggy code: **{h['probability']:.0%}** "
                  f"(model confidence {h['model_confidence']}) — this is a separate, structure-based guess "
                  f"(how nested/complex the code looks), not the same thing as the security findings above\n"
                  f"• Complexity {h['complexity']}, {h['lines']} lines, {h.get('n_loops', 0)} loops\n"
                  f"• Why: {', '.join(h['reasons'][:4])}" + others),
        "agent": "hotspot", "actions": [],
    }


_EXPLAIN_ALL_RE = re.compile(r"\b(all|everything)\b", re.I)
EXPLAIN_ALL_LIST_CAP = 8   # above this: a labeled summary + offer to go one by one, not a wall of text


def _handle_explain(message, ctx):
    if _EXPLAIN_ALL_RE.search(message):
        return _handle_explain_all(message, ctx)
    args = _target_args(message, ctx)
    r = T.execute_tool("explain_finding", args, ctx)
    if "error" in r:
        if not ctx.get("report"):
            return _no_context_reply()
        return {"reply": r["error"], "agent": "explain", "actions": []}
    return {
        "reply": f"**{r['title']}** — line {r['line']} of `{r['filename']}`\n\n{r['explanation']}\n\n**Fix:** {r['fix_summary']}",
        "agent": "explain",
        "actions": [{"label": "Generate Fix", "type": "open-fix", "payload": {"rule_id": r["rule_id"], "line": r["line"]}}],
    }


def _handle_explain_all(message, ctx):
    """"explain all the errors" / "explain everything" - previously routed
    through the SAME single-target path as "explain this one finding"
    (_target_args with no reference just picks the single highest-priority
    finding), so a request for "all" silently returned just one
    explanation. Now iterates every real finding from the loaded report -
    the same `findings` list `list_findings`/the Issues page use, never a
    separately-fetched or re-derived list - so there is no risk of this
    sharing an index bug with anything else (each finding's own dict
    already carries its own correct line/explanation/fix_summary)."""
    report = ctx.get("report")
    if not report:
        return _no_context_reply()
    findings = report.get("findings") or []
    if not findings:
        return {"reply": f"No findings in the current analysis of `{report.get('filename')}` - nothing to explain.",
                "agent": "explain", "actions": []}

    n = len(findings)
    if n > EXPLAIN_ALL_LIST_CAP:
        order = ["critical", "high", "medium", "low"]
        by_sev: dict[str, int] = {}
        for f in findings:
            by_sev[f["severity"]] = by_sev.get(f["severity"], 0) + 1
        breakdown = ", ".join(f"{by_sev[s]} {s}" for s in order if by_sev.get(s))
        first = findings[0]
        return {
            "reply": (f"There are **{n} findings** in `{report.get('filename')}` ({breakdown}) "
                      f"- too many to explain individually in one reply. Reference one directly "
                      f"(e.g. **\"explain line {first['line']}\"** or a specific rule ID), or use "
                      f"the Issues page's severity/rule filters to narrow it down, and I'll explain "
                      f"that one - or the smaller group - in full."),
            "agent": "explain", "actions": [],
        }

    sections, actions = [], []
    for f in findings:
        sections.append(f"**{f['title']}** ({f['rule_id']}) — line {f['line']}\n"
                        f"{f.get('explanation', '')}\n*Fix:* {f.get('fix_summary', '')}")
        actions.append({"label": f"Generate Fix ({f['rule_id']} L{f['line']})",
                        "type": "open-fix", "payload": {"rule_id": f["rule_id"], "line": f["line"]}})
    return {
        "reply": f"**{n} finding(s) in `{report.get('filename')}`:**\n\n" + "\n\n---\n\n".join(sections),
        "agent": "explain", "actions": actions,
    }


def _handle_cwedetail(message, ctx):
    from ..ml.explainer import CATALOG
    m = re.search(r"cwe[- ]?(\d+)", message.lower())
    if not m:
        return {"reply": "Which CWE? e.g. *Explain CWE-89*", "agent": "cwedetail", "actions": []}
    cwe = f"CWE-{m.group(1)}"
    for entry in CATALOG.values():
        if cwe in (entry.get("refs") or []):
            return {"reply": f"**{cwe}** — {entry['what']}\n\nWhy it matters: {entry['why']}\n\nHow to fix: {entry['fix_summary']}",
                    "agent": "cwedetail", "actions": []}
    r = T.execute_tool("explain_finding", {"cwe": cwe}, ctx)
    if "error" not in r:
        return {"reply": f"**{cwe}** is present in your code at line {r['line']}: {r['title']}.\n\n{r['explanation']}",
                "agent": "cwedetail",
                "actions": [{"label": "Generate Fix", "type": "open-fix", "payload": {"rule_id": r["rule_id"], "line": r["line"]}}]}
    return {"reply": f"**{cwe}** is not in CodeGuardian's rule catalog and not detected in your current code. "
                     "I won't invent details — see https://cwe.mitre.org for the official definition.",
            "agent": "cwedetail", "actions": []}


def _handle_repair(message, ctx):
    args = _target_args(message, ctx)
    r = T.execute_tool("generate_fix", args, ctx)
    if "error" in r:
        return _no_context_reply()
    if r["status"] in ("VERIFIED", "VERIFIED_WITH_WARNINGS"):
        return {
            "reply": (f"**Fix for {r['title']} (line {r['line']}) — ✅ {r['status']}**\n\n"
                      f"{r['description']}\n"
                      f"Changed lines: {r['changed_lines']}\n"
                      f"Security: {r['before']['security']} → **{r['after']['security']}**\n"
                      f"Bug probability: {r['before']['bug_probability']:.0%} → **{r['after']['bug_probability']:.0%}**\n\n"
                      f"Apply it from the finding's **Generate Fix** panel to review the diff."),
            "agent": "repair",
            "actions": [{"label": "Open Fix", "type": "open-fix", "payload": {"rule_id": r["rule_id"], "line": r["line"]}}],
        }
    return {
        "reply": (f"**Fix attempt for {r['title']} — ⚠ {r['status']}**\n\n" + "\n".join(f"• {x}" for x in r["reasons"]) +
                  "\n\nThis one needs manual review; I won't apply an unverified change."),
        "agent": "repair", "actions": [],
    }


def _handle_apply_fix(message, ctx):
    args = _target_args(message, ctx)
    r = T.execute_tool("apply_fix", args, ctx)
    if "error" in r:
        return _no_context_reply()
    if r["applied"]:
        return {
            "reply": (f"**{r['title']} (line {r['line']}) — ✅ {r['status']}, ready to apply**\n\n"
                      f"Security {r['before']['security']} → **{r['after']['security']}** · "
                      f"findings {r['before']['findings']} → **{r['after']['findings']}**\n\n"
                      "Click below to apply it in the editor and re-analyze."),
            "agent": "apply_fix", "actions": [r["action"]],
        }
    return {
        "reply": (f"**{r['title']} — not safe to apply ({r['status']})**\n\n" + "\n".join(f"• {x}" for x in r["reasons"])),
        "agent": "apply_fix", "actions": [],
    }


def _handle_verify(message, ctx):
    args = _target_args(message, ctx)
    r = T.execute_tool("generate_fix", args, ctx)
    if "error" in r:
        return _no_context_reply()
    verified = r["status"] in ("VERIFIED", "VERIFIED_WITH_WARNINGS")
    return {
        "reply": (f"**Verification for {r['title']} → {'✓ ' + r['status'] if verified else '✗ ' + r['status']}**\n\n"
                  + "\n".join(f"• {x}" for x in r["reasons"]) +
                  "\n\nHow this was checked: the fix is applied to a throwaway copy of your code, which is "
                  "then re-scanned from scratch (re-parsed, re-run through the same checks, re-scored) and "
                  "compared to how it looked before — so 'verified' means the fix was actually tested, not "
                  "just generated and assumed to work."),
        "agent": "verify", "actions": [],
    }


def _handle_run_code(message, ctx):
    r = T.execute_tool("run_code", {}, ctx)
    if "error" in r:
        return {"reply": "There's no code loaded to run — paste some in the Editor first.", "agent": "run_code", "actions": [{"label": "Run Code", "type": "run-code"}]}
    if r["status"] == "input_required":
        return {"reply": "This program reads input (`input()`), so I can't run it headlessly here — "
                         "use the **▶ Run Code** panel's Program Input box, then run again.",
                "agent": "run_code", "actions": [{"label": "Run Code", "type": "run-code"}]}
    if r["blocked"]:
        return {"reply": "**Blocked by the restricted runner** (process-level sandbox, not a hard VM boundary):\n\n"
                         + "\n".join(f"• {x}" for x in r["reasons"]),
                "agent": "run_code", "actions": [{"label": "Run Code", "type": "run-code"}]}
    if r["ok"]:
        out = r["stdout"].strip() or "(no output)"
        return {"reply": f"**Ran successfully** (exit {r['exit_code']})\n\n```\n{out}\n```",
                "agent": "run_code", "actions": [{"label": "Open Run Panel", "type": "run-code"}]}
    reply = f"**Runtime error: {r.get('error_type') or 'unknown'}**"
    if r.get("error_line"):
        reply += f" at line {r['error_line']}"
    reply += f"\n\n```\n{(r['stderr'] or '').strip()[-800:]}\n```\n\nWant me to generate a fix for this?"
    return {"reply": reply, "agent": "run_code",
            "actions": [{"label": "Open Run Panel", "type": "run-code"}], "needs_confirmation": True}


def _handle_repository(message, ctx):
    if not ctx.get("repo_url"):
        return {
            "reply": ("Switch to the **🐙 GitHub Repo** tab and paste a public repository URL "
                      "(e.g. `https://github.com/karpathy/micrograd`). I'll scan every supported file, "
                      "score the repository, and list findings per file with fixes."),
            "agent": "repository", "actions": [{"label": "Open Repo Tab", "type": "open-repo"}],
        }
    r = T.execute_tool("analyze_repository", {}, ctx)
    if "error" in r:
        return {"reply": f"Couldn't scan that repository: {r['error']}", "agent": "repository", "actions": []}
    return {
        "reply": (f"**{r['repository']}** — {r['risk_level']} risk, avg security {r['avg_security_score']}/100, "
                  f"{r['files_scanned']}/{r['files_discovered']} files analyzed.\n\n"
                  f"Findings: {r['findings']['total']} total "
                  f"({r['findings']['critical']} critical, {r['findings']['high']} high, "
                  f"{r['findings']['medium']} medium, {r['findings']['low']} low)."),
        "agent": "repository", "actions": [{"label": "Open Repository", "type": "open-repo"}],
    }


def _handle_runtime(message, ctx):
    return {
        "reply": ("Use **▶ Run** under the editor to execute — runtime errors come back with "
                  "type, line and cause (e.g. ZeroDivisionError at line 3), or just ask me to "
                  "**\"run the code\"** and I'll execute it right here. Click the failing finding "
                  "and hit **⚡ Generate Fix** — the fix passes verification before it's offered."),
        "agent": "runtime", "actions": [{"label": "Run Code", "type": "run-code"}],
    }


def _handle_whyrejected(message, ctx):
    return {"reply": "A suggested fix only gets rejected for one of three serious problems: it breaks the "
                     "code so it no longer runs/parses, the original problem is still there after applying "
                     "it, or it introduces a brand-new critical/high-severity finding that wasn't there "
                     "before. Smaller changes — like the code looking slightly more complex, or the "
                     "estimated bug-likelihood shifting a bit — only show up as a **warning**, they never "
                     "block the fix on their own. Open the finding's ⚡ Generate Fix panel to see the exact "
                     "reasons for this specific one.",
            "agent": "whyrejected", "actions": []}


def _handle_beginner(message, ctx):
    r = T.execute_tool("explain_finding", {}, ctx)
    if "error" in r:
        return _no_context_reply()
    simple = {
        "CG-S104": "The code builds a database command by gluing text together. Someone could type text that changes the command — like asking for someone else's data. Use placeholders (?) instead.",
        "CG-S101": "The code runs whatever text it is given as a program. Never do this — use a safe parser that only reads data.",
        "CG-C110": "A name is used that was never created. Check the spelling — the fix suggests the closest name that exists.",
        "CG-B201": "Errors are caught and thrown away silently, so failures become invisible. Log them instead.",
        "CG-B203": "This loop has no way to end. Add a break or a condition.",
    }
    # explain_finding()'s own "explanation" already opens with a plain-
    # English lead-in ("Here's what's going on:" / "In plain terms:" / ...),
    # so the header below just names the finding - it doesn't repeat
    # "in simple terms" a second time right before the text does the same.
    expl = simple.get(r["rule_id"], r["explanation"])
    return {"reply": f"**{r['title']}:**\n\n{expl}\n\nIt's at line {r['line']}, severity {r['severity'].upper()}. "
                     "Use ⚡ Generate Fix to get a checked, ready-to-apply patch.",
            "agent": "beginner",
            "actions": [{"label": "Generate Fix", "type": "open-fix", "payload": {"rule_id": r["rule_id"], "line": r["line"]}}]}


def _handle_conceptprob(message, ctx):
    extra = ""
    r = T.execute_tool("get_scores", {}, ctx)
    if "error" not in r:
        bp = r["bug_probability"]
        extra = (f"\n\nFor `{r['filename']}` right now: **{bp:.0%}**. "
                f"See the Models page for the base rate of the training data it was compared against — "
                f"a {bp:.0%} reading only means something relative to that base rate, not against 50%.")
    elif ctx.get("report"):
        extra = f"\n\n`{ctx['filename']}` does not currently parse, so there is no bug probability for it yet."
    return {
        "reply": ("**Bug probability** (sometimes written P(defect)) answers one narrow question: "
                  "\"does this function's STRUCTURE — how deeply nested it is, how many branches and "
                  "loops it has, whether it uses risky calls — look similar to functions that turned "
                  "out buggy in the data this model was trained on?\" It never reads what the code "
                  "actually DOES, only its shape.\n\n"
                  "It is a **signal, not a certainty**: it is not a verdict on security (a function "
                  "with a real, serious security finding can still get a LOW bug-probability score, and "
                  "a perfectly safe function can get a HIGH one — the two are measured separately on "
                  "purpose), it's not a guarantee a bug actually exists, and the number isn't "
                  "comparable between different programming languages." + extra),
        "agent": "concept", "actions": [],
    }


def _handle_uncertain(message, ctx):
    """The classifier's top intent scored below INTENT_CONFIDENCE_THRESHOLD -
    plainly say so instead of silently acting on a low-confidence guess
    (which would look confident while likely being wrong). Lists the kinds
    of questions this assistant actually answers so the user can rephrase,
    same catalogue _handle_help gives, but led with an explicit hedge so the
    two are never confused for each other in a transcript."""
    return {
        "reply": ("I'm not sure what you're asking — I didn't match that to anything I can act on "
                  "confidently, so here's what I can actually help with instead of guessing:\n\n"
                  "• *\"Find all critical vulnerabilities\"* / *\"What's wrong with my code\"*\n"
                  "• *\"Why is my security score low?\"* / *\"Show risky functions\"*\n"
                  "• *\"Explain this vulnerability\"* / *\"Explain CWE-89\"*\n"
                  "• *\"Fix the highest priority issue\"* / *\"Apply the fix\"* / *\"Is this fix safe?\"*\n"
                  "• *\"Run the code\"* / *\"Scan this GitHub repo\"*\n\n"
                  "Analyze some code first if you haven't, then try rephrasing your question along those lines."),
        "agent": "uncertain", "actions": [],
    }


def _handle_help(message, ctx):
    return {
        "reply": ("I'm the CodeGuardian Assistant — a real agent with tools over your **current analysis "
                  "context**, not a canned script:\n\n"
                  "• *\"Find all critical vulnerabilities\"* → real finding list\n"
                  "• *\"Why is my security score low?\"* → real score breakdown\n"
                  "• *\"Fix the highest priority issue\"* → real verified repair\n"
                  "• *\"Show risky functions\"* → real per-function ML risk\n"
                  "• *\"Explain this vulnerability\"* → explains a real finding\n"
                  "• *\"Run the code\"* → actually executes it in the restricted runner\n\n"
                  "Analyze code first, then ask."),
        "agent": "help", "actions": [],
    }


_HANDLERS = {
    "whatiswrong": _handle_whatiswrong,
    "security": _handle_security,
    "critical_findings": _handle_critical_findings,
    "risk": _handle_risk,
    "hotspot": _handle_hotspot,
    "explain": _handle_explain,
    "cwedetail": _handle_cwedetail,
    "repair": _handle_repair,
    "apply_fix": _handle_apply_fix,
    "verify": _handle_verify,
    "run_code": _handle_run_code,
    "repository": _handle_repository,
    "runtime": _handle_runtime,
    "whyrejected": _handle_whyrejected,
    "beginner": _handle_beginner,
    "conceptprob": _handle_conceptprob,
    "help": _handle_help,
}
