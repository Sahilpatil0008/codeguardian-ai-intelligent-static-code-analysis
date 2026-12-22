/**
 * Lightweight, offline Monaco autocomplete: a static keyword/builtin list
 * per language, registered as a completion provider. No language-server,
 * no LSP, no network - just the words a user typing Python/JavaScript/C is
 * most likely to want, plus Monaco's own word-based suggestions (enabled in
 * Editor.jsx) for identifiers already used elsewhere in the file.
 */

const PYTHON_KEYWORDS = [
  'False', 'None', 'True', 'and', 'as', 'assert', 'async', 'await', 'break',
  'class', 'continue', 'def', 'del', 'elif', 'else', 'except', 'finally',
  'for', 'from', 'global', 'if', 'import', 'in', 'is', 'lambda', 'nonlocal',
  'not', 'or', 'pass', 'raise', 'return', 'try', 'while', 'with', 'yield',
]
const PYTHON_BUILTINS = [
  'print', 'len', 'range', 'input', 'str', 'int', 'float', 'list', 'dict',
  'set', 'tuple', 'bool', 'open', 'type', 'isinstance', 'issubclass',
  'enumerate', 'zip', 'map', 'filter', 'sorted', 'sum', 'min', 'max', 'abs',
  'round', 'super', 'self', 'format', 'repr', 'id', 'hash', 'iter', 'next',
  'any', 'all', 'reversed', 'staticmethod', 'classmethod', 'property',
  'Exception', 'ValueError', 'TypeError', 'KeyError', 'IndexError',
  'AttributeError', 'StopIteration', 'getattr', 'setattr', 'hasattr',
]

const JS_KEYWORDS = [
  'break', 'case', 'catch', 'class', 'const', 'continue', 'debugger',
  'default', 'delete', 'do', 'else', 'export', 'extends', 'finally', 'for',
  'function', 'if', 'import', 'in', 'instanceof', 'let', 'new', 'return',
  'super', 'switch', 'this', 'throw', 'try', 'typeof', 'var', 'void',
  'while', 'with', 'yield', 'async', 'await', 'static', 'get', 'set',
]
const JS_GLOBALS = [
  'console', 'document', 'window', 'Array', 'Object', 'String', 'Number',
  'Boolean', 'Math', 'JSON', 'Promise', 'Map', 'Set', 'Symbol', 'Error',
  'fetch', 'setTimeout', 'setInterval', 'clearTimeout', 'clearInterval',
  'parseInt', 'parseFloat', 'isNaN', 'undefined', 'null', 'globalThis',
  'Date', 'RegExp', 'require', 'module', 'exports', 'process',
]

const C_KEYWORDS = [
  'auto', 'break', 'case', 'char', 'const', 'continue', 'default', 'do',
  'double', 'else', 'enum', 'extern', 'float', 'for', 'goto', 'if', 'int',
  'long', 'register', 'return', 'short', 'signed', 'sizeof', 'static',
  'struct', 'switch', 'typedef', 'union', 'unsigned', 'void', 'volatile',
  'while',
]
const C_STDLIB = [
  'printf', 'scanf', 'fprintf', 'sprintf', 'sscanf', 'malloc', 'calloc',
  'realloc', 'free', 'strcpy', 'strncpy', 'strcat', 'strncat', 'strlen',
  'strcmp', 'strncmp', 'strchr', 'strstr', 'memcpy', 'memmove', 'memset',
  'memcmp', 'fopen', 'fclose', 'fread', 'fwrite', 'fgets', 'fputs', 'fseek',
  'exit', 'abort', 'atoi', 'atof', 'atol', 'rand', 'srand', 'puts', 'gets',
  'getchar', 'putchar', 'qsort', 'bsearch', 'assert',
]

/** languageId (Monaco's, as used in Editor.jsx's MONACO_LANG map) -> word list. */
export const LANGUAGE_WORDS = {
  python: [...PYTHON_KEYWORDS, ...PYTHON_BUILTINS],
  javascript: [...JS_KEYWORDS, ...JS_GLOBALS],
  typescript: [...JS_KEYWORDS, ...JS_GLOBALS],
  c: [...C_KEYWORDS, ...C_STDLIB],
  cpp: [...C_KEYWORDS, ...C_STDLIB],
}

let registered = false

/** Registers the static keyword/builtin completion provider for every
 * language in LANGUAGE_WORDS, once per page load (Monaco is a loaded-once
 * singleton via the CDN, so a second Editor mounting must not re-register
 * and double every suggestion list). No-ops safely if `monaco.languages`
 * isn't present (e.g. the lightweight Monaco mock used in unit tests). */
export function registerStaticCompletions(monaco) {
  if (registered || !monaco?.languages?.registerCompletionItemProvider) return
  registered = true
  for (const [languageId, words] of Object.entries(LANGUAGE_WORDS)) {
    monaco.languages.registerCompletionItemProvider(languageId, {
      provideCompletionItems(model, position) {
        const word = model.getWordUntilPosition(position)
        const range = {
          startLineNumber: position.lineNumber,
          endLineNumber: position.lineNumber,
          startColumn: word.startColumn,
          endColumn: word.endColumn,
        }
        return {
          suggestions: words.map((w) => ({
            label: w,
            kind: monaco.languages.CompletionItemKind.Keyword,
            insertText: w,
            range,
          })),
        }
      },
    })
  }
}

/** Test-only: lets a fresh test re-register against a fresh mock. */
export function _resetForTests() { registered = false }
