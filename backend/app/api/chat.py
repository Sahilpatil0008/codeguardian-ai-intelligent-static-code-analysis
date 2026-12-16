"""
CodeGuardian AI - Assistant (chatbot) with intent routing.

Deterministic intent router + action agents operating on the CURRENT
analysis context (report) passed from the dashboard. An LLM provider
(core/llm_provider.py) can enhance replies when configured - the router,
actions and confirmations stay deterministic either way.

Agents:
  explainability | security | repair | execution | repository | risk | help
"""
from __future__ import annotations

import re

from ..analysis.verify_fix import generate_and_verify, report_language
from ..analysis.pipeline import analyze_code
from ..core.risk import overall_risk
from ..core.quality import compute_quality

ROUTES = [
    ("whatiswrong", r"(what('s| is)? wrong|problems? in (this|my) code|issues? in (this|my) code|overview)"),
    ("cwedetail", r"\bcwe[- ]?(\d+)"),
    ("whyrejected", r"(why|what).*(rejected|failed)|previous fix"),
    ("beginner", r"beginner|simply|simple terms|like i am"),
    # specificity-first: verify before repair (contains "fix"), hotspot/runtime
    # before risk (contain "riskiest"/"why"), risk before security ("score low")
    ("verify", r"\b(verify|verified|safe to apply)"),
    ("repair", r"\b(fix|repair|patch|solve|correct)"),
    ("execution", r"\b(run|execute)\b"),
    ("runtime", r"\b(crash|crashed|traceback|zerodivision|nameerror)"),
    ("hotspot", r"\b(riskiest|hottest|hotspot|worst function)"),
    ("repository", r"\b(repo|repository|github|scan)"),
    ("risk", r"\b(score|why|risky|risk|probab|quality|health|low)"),
    ("security", r"\b(sql|injection|xss|vuln|exploit|eval|pickle|overflow|cwe|secret|password|attack)"),
    ("explain", r"\b(explain|what is|meaning|describe|detail)"),
]


def route_intent(message: str) -> str:
    m = message.lower()
    for agent, pattern in ROUTES:
        if re.search(pattern, m):
            return agent
    return "help"


def respond(message: str, context: dict | None = None) -> dict:
    """context: {code, filename, report} from the dashboard (optional)."""
    context = context or {}
    report = context.get("report")
    code = context.get("code", "")
    filename = context.get("filename", "snippet.py")
    agent = route_intent(message)

    handlers = {
        "security": _agent_security, "repair": _agent_repair, "execution": _agent_execution,
        "repository": _agent_repository, "risk": _agent_risk, "explain": _agent_explain,
        "runtime": _agent_runtime, "hotspot": _agent_hotspot, "verify": _agent_verify,
        "help": _agent_help, "whatiswrong": _agent_whatiswrong, "cwedetail": _agent_cwedetail,
        "whyrejected": _agent_whyrejected, "beginner": _agent_beginner,
    }
    handler = handlers.get(agent, _agent_help)
    selected = (context or {}).get("selectedFinding")
    if handler is _agent_repair:
        return handler(message, report, code, filename, selected=selected)
    return handler(message, report, code, filename)


def _no_context() -> dict:
    return {
        "reply": "I don't have a current analysis to work with. Analyze some code in the Editor "
                 "(or scan a repository), then ask me again - I can explain findings, rank risks, "
                 "and generate verified fixes.",
        "agent": "context",
        "actions": [],
    }


def _agent_security(message, report, code, filename) -> dict:
    if not report:
        return _no_context()
    sec = [f for f in report["findings"] if f["type"] == "security"]
    if not sec:
        return {"reply": f"No security findings in {report['filename']} — the rule engine found nothing "
                         "injection-shaped (eval/exec, SQL, command, deserialization, secrets, TLS…). "
                         "Note: absence of findings ≠ proof of safety.",
                "agent": "security", "actions": []}
    lines = [f"**{len(sec)} security finding(s)** in `{report['filename']}`:", ""]
    for f in sec[:8]:
        lines.append(f"• Line {f['line']} · {f['severity'].upper()} · {f['title']} ({f['cwe']})")
    if re.search(r"\bsql\b", message.lower()):
        lines.append("")
        lines.append("Filtering to SQL injection: " + ", ".join(
            f"L{f['line']}" for f in sec if "SQL" in f["title"]) or "none found")
    lines.append("")
    lines.append("Want me to generate verified fixes for these?")
    return {
        "reply": "\n".join(lines),
        "agent": "security",
        "actions": [{"label": "Generate Fixes", "type": "fix-all-security"}],
        "needs_confirmation": True,
    }


def _agent_repair(message, report, code, filename, selected=None) -> dict:
    if not report or not code:
        return _no_context()
    fixable = [f for f in report["findings"]]
    if not fixable:
        return {"reply": "Nothing to fix — no findings in the current analysis. 🎉",
                "agent": "repair", "actions": []}
    # "fix this" with a selected finding beats everything
    target = None
    if selected:
        for f in fixable:
            if f["rule_id"] == selected.get("rule_id") and abs(f["line"] - selected.get("line", -9)) <= 2:
                target = f
                break
    if target is None:
        target = fixable[0]
    m = re.search(r"line\s+(\d+)", message)
    if m:
        wanted = int(m.group(1))
        for f in fixable:
            if abs(f["line"] - wanted) <= 2:
                target = f
                break
    result = generate_and_verify(code, filename, target)
    if result.decision == "VERIFIED":
        return {
            "reply": (f"**Fix for {target['title']} (line {target['line']}) — ✅ VERIFIED**\n\n"
                      f"{result.patch.description}\n"
                      f"Changed lines: {result.changed_lines}\n"
                      f"Security: {result.before['security']} → **{result.after['security']}**\n"
                      f"Bug probability: {result.before['bug_probability']:.0%} → **{result.after['bug_probability']:.0%}**\n\n"
                      f"Apply it from the finding's **Generate Fix** panel to review the diff."),
            "agent": "repair",
            "actions": [{"label": "Open Fix", "type": "open-fix",
                         "payload": {"rule_id": target["rule_id"], "line": target["line"]}}],
        }
    return {
        "reply": (f"**Fix attempt for {target['title']} — ⚠ REJECTED**\n\n" +
                  "\n".join(f"• {r}" for r in result.reasons) +
                  "\n\nThis one needs manual review; I won't apply an unverified change."),
        "agent": "repair",
        "actions": [],
    }


def _agent_execution(message, report, code, filename) -> dict:
    return {
        "reply": ("Use the **▶ Run Code** button under the editor — execution happens in an isolated "
                  "runner (timeout, memory/CPU limits, no network by static screen). "
                  "I'll explain any runtime error and offer a fix right in the output panel."),
        "agent": "execution",
        "actions": [{"label": "Run Code", "type": "run-code"}],
    }


def _agent_repository(message, report, code, filename) -> dict:
    return {
        "reply": ("Switch to the **🐙 GitHub Repo** tab and paste a public repository URL "
                  "(e.g. `https://github.com/karpathy/micrograd`). I'll scan every supported file, "
                  "score the repository, and list findings per file with fixes."),
        "agent": "repository",
        "actions": [{"label": "Open Repo Tab", "type": "open-repo"}],
    }


def _agent_risk(message, report, code, filename) -> dict:
    if not report:
        return _no_context()
    quality = compute_quality(report["metrics"], report["summary"])
    risk = overall_risk(quality, report["summary"])
    dims = quality["dimensions"]
    weakest = min(dims, key=dims.get)
    top = (report.get("findings") or [None])[0]
    drivers = ""
    if top:
        drivers = (f"\n\nThe score is driven down by: {_short(top)} (priority {top.get('priority')})."
                   f" Fixing it alone would raise security by roughly "
                   f"{30 if top['severity']=='critical' else 18 if top['severity']=='high' else 7} points.")
    return {
        "reply": (f"**Current health of `{report['filename']}`**\n\n"
                  f"Overall risk score: **{risk['overall_score']}/100** ({risk['verdict']})\n"
                  f"Formula: `{risk['formula']}`\n\n"
                  f"• Security {dims['security']} · Quality {quality['score']}\n"
                  f"• Reliability {dims['reliability']} · Maintainability {dims['maintainability']}\n"
                  f"• Bug probability {report['summary']['bug_probability']:.0%}\n\n"
                  f"Weakest dimension: **{weakest}** ({dims[weakest]})."
                  + (f"The biggest lever is fixing the {report['summary']['counts']['critical']} critical finding(s)."
                     if report['summary']['counts']['critical'] else
                     "No critical findings — work the medium/low items to keep the trend up.")
                  + drivers),
        "agent": "risk",
        "actions": [],
    }


def _agent_explain(message, report, code, filename) -> dict:
    if not report:
        return _no_context()
    f = report["findings"][0] if report["findings"] else None
    if not f:
        return {"reply": "There are no findings to explain — the analysis is clean. 🎉",
                "agent": "explain", "actions": []}
    return {
        "reply": (f"**{f['title']}** — line {f['line']} of `{report['filename']}`\n\n"
                  f"{f['explanation']}\n\n**Fix:** {f['fix_summary']}"),
        "agent": "explain",
        "actions": [{"label": "Generate Fix", "type": "open-fix",
                     "payload": {"rule_id": f["rule_id"], "line": f["line"]}}],
    }


def _agent_help(message, report, code, filename) -> dict:
    return {
        "reply": ("I'm the CodeGuardian Assistant. I work on your **current analysis context**:\n\n"
                  "• *\"Why is this function risky?\"* → hotspot explanation\n"
                  "• *\"Fix the SQL injection\"* → verified repair\n"
                  "• *\"Find all vulnerabilities\"* → security list\n"
                  "• *\"Why is my security score low?\"* → risk breakdown\n"
                  "• *\"Run this code\"* → restricted execution\n"
                  "• *\"Scan my repository\"* → repo scanner\n\n"
                  "Analyze code first, then ask."),
        "agent": "help",
        "actions": [],
    }


def _agent_runtime(message, report, code, filename) -> dict:
    return {
        "reply": ("Use **▶ Run** under the editor to execute — runtime errors come back with "
                  "type, line and cause (e.g. ZeroDivisionError at line 3). Paste the error here "
                  "or click the failing finding and hit **⚡ Generate Fix** — the fix passes "
                  "verification before it's offered."),
        "agent": "runtime",
        "actions": [{"label": "Run Code", "type": "run-code"}],
    }


def _agent_hotspot(message, report, code, filename) -> dict:
    if not report:
        return _no_context()
    hs = report.get("hotspots") or []
    if not hs:
        return {"reply": "No function definitions found in the current analysis.", "agent": "hotspot", "actions": []}
    h = hs[0]
    return {
        "reply": (f"**Riskiest function: `{h['name']}`** (line {h['line']})\n\n"
                  f"• Overall risk: **{h['risk_level']}**\n"
                  f"• Security risk: **{h['security_risk']}** ({h['security_findings']} finding(s) in it)\n"
                  f"• ML defect probability: **{h['probability']:.0%}** (confidence {h['model_confidence']}) — structural, independent of security\n"
                  f"• Complexity {h['complexity']}, {h['lines']} lines, {h.get('n_loops', 0)} loops\n"
                  f"• Why: {', '.join(h['reasons'][:4])}"),
        "agent": "hotspot",
        "actions": [],
    }


def _agent_verify(message, report, code, filename) -> dict:
    if not report or not code:
        return _no_context()
    f = report["findings"][0] if report["findings"] else None
    if not f:
        return {"reply": "Nothing to verify — no findings in the current analysis.", "agent": "verify", "actions": []}
    result = generate_and_verify(code, filename, f)
    return {
        "reply": (f"**Verification for {f['title']} → {'✓ VERIFIED' if result.decision == 'VERIFIED' else '✗ REJECTED'}**\n\n"
                  + "\n".join(f"• {r}" for r in result.reasons) +
                  "\n\nPipeline: temporary copy → Tree-sitter parse → static analysis → security scan → ML prediction → before/after comparison."),
        "agent": "verify",
        "actions": [],
    }


def _short(f) -> str:
    return f"{f['title']} ({f.get('cwe','')}, line {f['line']})"


def _agent_whatiswrong(message, report, code, filename) -> dict:
    if not report:
        return _no_context()
    c = report["summary"]["counts"]
    if not c["total"]:
        return {"reply": "Nothing is flagged in the current analysis — no security or correctness "
                         "findings. That's a clean pass on the enabled rules, not proof of safety.",
                "agent": "whatiswrong", "actions": [{"label": "Run Code", "type": "run-code"}]}
    fs = report["findings"][:3]
    lines = [f"**{c['total']} issue(s) in `{report['filename']}`:**", ""]
    for f in fs:
        lines.append(f"• {f.get('where') or 'line ' + str(f['line'])} — **{f['title']}** ({f.get('cwe') or f['type']}, severity {f['severity']})")
    lines.append("")
    lines.append("Fix the first one — it has the highest priority score. Want me to generate a verified fix?")
    return {"reply": "\n".join(lines), "agent": "whatiswrong",
            "actions": [{"label": "Fix Highest Priority", "type": "fix-all-security"}], "needs_confirmation": True}


def _agent_cwedetail(message, report, code, filename) -> dict:
    import re
    from ..ml.explainer import CATALOG
    m2 = re.search(r"cwe[- ]?(\d+)", message.lower())
    if not m2:
        return {"reply": "Which CWE? e.g. *Explain CWE-89*", "agent": "cwedetail", "actions": []}
    cwe = f"CWE-{m2.group(1)}"
    for entry in CATALOG.values():
        if cwe in (entry.get("refs") or []):
            why = entry["why"]
            return {"reply": f"**{cwe}** — {entry['what']}\n\nWhy it matters: {why}\n\nHow to fix: {entry['fix_summary']}",
                    "agent": "cwedetail", "actions": []}
    present = [f for f in (report or {}).get("findings", []) if f.get("cwe", "").lower() == cwe.lower()]
    if present:
        f = present[0]
        return {"reply": f"**{cwe}** is present in your code at {f.get('where') or f'line {f["line"]}'}: {f['title']}.\n\n{f['explanation']}",
                "agent": "cwedetail", "actions": [{"label": "Generate Fix", "type": "open-fix",
                                                  "payload": {"rule_id": f["rule_id"], "line": f["line"]}}]}
    return {"reply": f"**{cwe}** is not in CodeGuardian's rule catalog and not detected in your current code. "
                     "I won't invent details — see https://cwe.mitre.org for the official definition.",
            "agent": "cwedetail", "actions": []}


def _agent_whyrejected(message, report, code, filename, selected=None) -> dict:
    return {"reply": "The Verification Agent rejects a patch only for hard regressions: syntax broken by the "
                     "patch, the original finding still present, or a NEW critical/high security finding "
                     "introduced. Metric changes (complexity, P(defect), score drift) produce **warnings**, "
                     "not rejection. Open the finding's ⚡ Generate Fix panel to see the exact reasons list.",
            "agent": "whyrejected", "actions": []}


def _agent_beginner(message, report, code, filename) -> dict:
    if not report or not report["findings"]:
        return _no_context()
    f = report["findings"][0]
    simple = {
        "CG-S104": "The code builds a database command by gluing text together. Someone could type text that changes the command — like asking for someone else's data. Use placeholders (?) instead.",
        "CG-S101": "The code runs whatever text it is given as a program. Never do this — use a safe parser that only reads data.",
        "CG-C110": "A name is used that was never created. Check the spelling — the fix suggests the closest name that exists.",
        "CG-B201": "Errors are caught and thrown away silently, so failures become invisible. Log them instead.",
        "CG-B203": "This loop has no way to end. Add a break or a condition.",
    }
    expl = simple.get(f["rule_id"], f["fix_summary"])
    return {"reply": f"**In simple terms ({f['title']}):**\n\n{expl}\n\nIt's at {f.get('where') or f'line {f["line"]}'}, "
                     f"severity {f['severity'].upper()}. Use ⚡ Generate Fix to get a checked, ready-to-apply patch.",
            "agent": "beginner",
            "actions": [{"label": "Generate Fix", "type": "open-fix", "payload": {"rule_id": f["rule_id"], "line": f["line"]}}]}
