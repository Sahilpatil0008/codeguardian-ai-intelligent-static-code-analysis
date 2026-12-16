'use strict';
/**
 * CodeGuardian AI - VS Code extension.
 *
 * Sends the active editor's file to the local CodeGuardian API and renders
 * every finding as a diagnostic in the Problems panel, with the AI
 * explanation and fix shown on hover. No external npm dependencies.
 */
const vscode = require('vscode');

const SUPPORTED = ['.py', '.js', '.mjs', '.cjs', '.jsx', '.c', '.h'];

const SEVERITY_MAP = {
  critical: vscode.DiagnosticSeverity.Error,
  high: vscode.DiagnosticSeverity.Error,
  medium: vscode.DiagnosticSeverity.Warning,
  low: vscode.DiagnosticSeverity.Information,
};

let diagnosticCollection;
let statusItem;

function activate(context) {
  diagnosticCollection = vscode.languages.createDiagnosticCollection('codeguardian');
  statusItem = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 50);
  statusItem.command = 'codeguardian.analyzeFile';
  statusItem.text = '$(shield) CodeGuardian';
  statusItem.tooltip = 'CodeGuardian AI — click to analyze the current file';
  statusItem.show();

  const analyzeCmd = vscode.commands.registerCommand('codeguardian.analyzeFile', () => {
    analyzeActiveEditor(context);
  });
  const clearCmd = vscode.commands.registerCommand('codeguardian.clear', () => {
    diagnosticCollection.clear();
    statusItem.text = '$(shield) CodeGuardian';
  });
  const onSave = vscode.workspace.onDidSaveTextDocument((doc) => {
    const cfg = vscode.workspace.getConfiguration('codeguardian');
    if (cfg.get('analyzeOnSave') && isSupported(doc)) analyzeDocument(doc, context);
  });

  context.subscriptions.push(analyzeCmd, clearCmd, onSave, diagnosticCollection, statusItem);
}

function isSupported(doc) {
  return SUPPORTED.some((ext) => doc.fileName.toLowerCase().endsWith(ext));
}

async function analyzeActiveEditor(context) {
  const editor = vscode.window.activeTextEditor;
  if (!editor) {
    vscode.window.showWarningMessage('CodeGuardian: open a file first.');
    return;
  }
  await analyzeDocument(editor.document, context);
}

async function analyzeDocument(doc, context) {
  if (!isSupported(doc)) return;

  const cfg = vscode.workspace.getConfiguration('codeguardian');
  const base = (cfg.get('apiUrl') || 'http://127.0.0.1:8000').replace(/\/$/, '');
  const filename = doc.fileName.split(/[\\/]/).pop();

  statusItem.text = '$(sync~spin) CodeGuardian: analyzing…';
  try {
    const res = await fetch(`${base}/api/analyze`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code: doc.getText(), filename }),
    });
    if (!res.ok) throw new Error(`API ${res.status}`);
    const report = await res.json();

    const diagnostics = report.findings.map((f) => {
      const line = Math.max(0, f.line - 1);
      const endLine = Math.max(line, f.end_line - 1);
      const range = new vscode.Range(line, 0, endLine, 1000);
      const diag = new vscode.Diagnostic(
        range,
        `[CodeGuardian ${f.severity.toUpperCase()}] ${f.title}\n💡 ${f.fix_summary}\n${f.cwe}`,
        SEVERITY_MAP[f.severity] || vscode.DiagnosticSeverity.Warning
      );
      diag.source = 'CodeGuardian AI';
      diag.code = f.rule_id;
      return diag;
    });
    diagnosticCollection.set(doc.uri, diagnostics);

    const s = report.summary;
    statusItem.text = `$(shield) CodeGuardian: ${s.risk_level} · score ${s.security_score}/100 · ${s.counts.total} finding(s)`;
    statusItem.tooltip = new vscode.MarkdownString(
      `**${s.risk_level} risk** — security score ${s.security_score}/100 (grade ${s.grade})\n\n` +
        s.ai_summary.join('\n\n')
    );
  } catch (e) {
    const cannotConnect = String(e).includes('fetch failed') || String(e).includes('ECONNREFUSED');
    statusItem.text = '$(shield) CodeGuardian: offline';
    const msg = cannotConnect
      ? 'CodeGuardian API is not reachable. Start it with: cd backend && python -m uvicorn app.main:app --port 8000'
      : `CodeGuardian analysis failed: ${e.message}`;
    vscode.window.showWarningMessage(msg);
  }
}

function deactivate() {}

module.exports = { activate, deactivate };
