import { describe, it, expect, beforeEach } from 'vitest'
import { registerStaticCompletions, _resetForTests, LANGUAGE_WORDS } from './monacoCompletions.js'

function fakeMonaco() {
  const providers = {}
  return {
    languages: {
      CompletionItemKind: { Keyword: 17 },
      registerCompletionItemProvider: (languageId, provider) => { providers[languageId] = provider },
    },
    _providers: providers,
  }
}

function fakeModel() {
  return { getWordUntilPosition: () => ({ startColumn: 1, endColumn: 4 }) }
}

beforeEach(() => { _resetForTests() })

describe('registerStaticCompletions', () => {
  it('registers a completion provider for every supported language', () => {
    const monaco = fakeMonaco()
    registerStaticCompletions(monaco)
    for (const lang of Object.keys(LANGUAGE_WORDS)) {
      expect(monaco._providers[lang]).toBeTruthy()
    }
  })

  it("python's provider suggests 'print' among its completions", () => {
    const monaco = fakeMonaco()
    registerStaticCompletions(monaco)
    const result = monaco._providers.python.provideCompletionItems(fakeModel(), { lineNumber: 1, column: 4 })
    expect(result.suggestions.map((s) => s.label)).toContain('print')
  })

  it("c's provider suggests stdlib functions like 'printf' and 'malloc'", () => {
    const monaco = fakeMonaco()
    registerStaticCompletions(monaco)
    const result = monaco._providers.c.provideCompletionItems(fakeModel(), { lineNumber: 1, column: 4 })
    const labels = result.suggestions.map((s) => s.label)
    expect(labels).toContain('printf')
    expect(labels).toContain('malloc')
  })

  it("javascript's provider suggests globals like 'console'", () => {
    const monaco = fakeMonaco()
    registerStaticCompletions(monaco)
    const result = monaco._providers.javascript.provideCompletionItems(fakeModel(), { lineNumber: 1, column: 4 })
    expect(result.suggestions.map((s) => s.label)).toContain('console')
  })

  it('registers only once even if called again with a second Monaco instance', () => {
    const monacoA = fakeMonaco()
    const monacoB = fakeMonaco()
    registerStaticCompletions(monacoA)
    registerStaticCompletions(monacoB)
    expect(Object.keys(monacoA._providers)).not.toHaveLength(0)
    expect(Object.keys(monacoB._providers)).toHaveLength(0)
  })

  it('no-ops safely when monaco.languages is unavailable (e.g. test mocks)', () => {
    expect(() => registerStaticCompletions({})).not.toThrow()
    expect(() => registerStaticCompletions(undefined)).not.toThrow()
  })
})
