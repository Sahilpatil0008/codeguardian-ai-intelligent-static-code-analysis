/**
 * Phase 10 item 6 - a cheap, line-pattern heuristic (NOT a parser) to
 * suggest the likely correct language when pasted code clearly doesn't
 * match the Analyze editor's currently detected language. Purely
 * advisory: callers decide whether to show a banner, and it never blocks
 * analysis - this module only answers "does this look like a different
 * language", nothing else.
 */

const JS_LINE_SIGNS = [
  /^\s*const\s+\w+\s*=/,
  /^\s*let\s+\w+\s*=/,
  /^\s*function\s+\w+\s*\(/,
  /^\s*import\s+.+\s+from\s+['"]/,
  /^\s*export\s+(default\s+)?(function|const|class)\b/,
  /^\s*console\.log\(/,
  /=>\s*\{?\s*$/,
]

const PY_LINE_SIGNS = [
  /^\s*def\s+\w+\s*\(.*\)\s*:\s*(#.*)?$/,
  /^\s*import\s+\w+(\.\w+)*\s*$/,
  /^\s*from\s+[\w.]+\s+import\s+/,
  /^\s*print\(/,
  /^\s*elif\s+.+:\s*$/,
  /^\s*class\s+\w+(\(.*\))?\s*:\s*$/,
  /^\s*if\s+__name__\s*==\s*['"]__main__['"]\s*:\s*$/,
]

const C_LINE_SIGNS = [
  /^\s*#include\s*[<"]/,
  /^\s*int\s+main\s*\(/,
  /^\s*printf\s*\(/,
  /^\s*[\w ]+\*?\s*\w+\s*\([^)]*\)\s*\{\s*$/,
]

// C++-only markers (class/namespace/template/access specifiers/std::/catch)
// that plain C code never produces - checked ahead of C_LINE_SIGNS (which
// also matches #include/int main() lines common to BOTH languages) so a
// real C++ file doesn't get misdetected as "c" just because it also has a
// main() and some #includes.
const CPP_LINE_SIGNS = [
  /^\s*class\s+\w+/,
  /^\s*namespace\s+\w+/,
  /^\s*template\s*</,
  /^\s*(public|private|protected)\s*:\s*$/,
  /\bstd::/,
  /^\s*catch\s*\(/,
  /\b(cout|cin)\s*(<<|>>)/,
  /^\s*#include\s*<(iostream|vector|string|map|memory|algorithm)>/,
]

const SIGNS = { cpp: CPP_LINE_SIGNS, javascript: JS_LINE_SIGNS, python: PY_LINE_SIGNS, c: C_LINE_SIGNS }

/** Scores each candidate language against the first ~40 non-blank lines
 * and returns the best-scoring one, or null if nothing matched at all
 * (ambiguous code should never force a guess). */
export function detectLikelyLanguage(code) {
  if (!code) return null
  const lines = code.split('\n').slice(0, 40).filter((l) => l.trim())
  const scores = { cpp: 0, javascript: 0, python: 0, c: 0 }
  for (const line of lines) {
    for (const [lang, patterns] of Object.entries(SIGNS)) {
      if (patterns.some((re) => re.test(line))) scores[lang] += 1
    }
  }
  const [best, bestScore] = Object.entries(scores).sort((a, b) => b[1] - a[1])[0]
  return bestScore > 0 ? best : null
}

/** Returns the suggested language if it's confidently different from
 * `currentLanguage`, or null if there's nothing worth flagging (no
 * signal, or the detected language already matches). */
export function suggestLanguageMismatch(code, currentLanguage) {
  if (!code || !code.trim()) return null
  const likely = detectLikelyLanguage(code)
  if (!likely || likely === currentLanguage) return null
  return likely
}
