import { describe, it, expect } from 'vitest'
import { suggestLanguageMismatch } from './languageMismatch.js'

describe('suggestLanguageMismatch (Phase 10 item 6)', () => {
  it('suggests javascript when JS-looking code is pasted with python selected', () => {
    const code = "import React from 'react'\nconst App = () => {\n  console.log('hi')\n}\n"
    expect(suggestLanguageMismatch(code, 'python')).toBe('javascript')
  })

  it('suggests python when python-looking code is pasted with javascript selected', () => {
    const code = "import os\n\ndef main():\n    print('hi')\n\nif __name__ == '__main__':\n    main()\n"
    expect(suggestLanguageMismatch(code, 'javascript')).toBe('python')
  })

  it('does not suggest anything when the code already matches the selected language', () => {
    const code = "def add(a, b):\n    return a + b\n"
    expect(suggestLanguageMismatch(code, 'python')).toBeNull()
  })

  it('does not suggest anything for JS code when javascript is already selected', () => {
    const jsCode = "const App = () => {\n  console.log('hi')\n}\n"
    expect(suggestLanguageMismatch(jsCode, 'javascript')).toBeNull()
  })

  it('does not suggest anything for empty or whitespace-only code', () => {
    expect(suggestLanguageMismatch('', 'python')).toBeNull()
    expect(suggestLanguageMismatch('   \n  \n', 'python')).toBeNull()
  })

  it('does not force a guess on genuinely ambiguous code (no clear signal either way)', () => {
    const code = "x = 1\ny = 2\nz = x + y\n"
    // This happens to also be valid JS-ish/ambiguous (no definitive marker
    // for either language) - must not misfire into a confident suggestion.
    expect(suggestLanguageMismatch(code, 'javascript')).toBeNull()
  })

  it('suggests c when C-looking code is pasted with python selected', () => {
    const code = "#include <stdio.h>\n\nint main() {\n    printf(\"hi\");\n    return 0;\n}\n"
    expect(suggestLanguageMismatch(code, 'python')).toBe('c')
  })

  it('does not misfire "looks like C" on a real C++ file already set to cpp', () => {
    const code = [
      '#include <iostream>',
      '#include <vector>',
      'class Session {',
      'public:',
      '    Session(int size) { buffer_ = new char[size]; }',
      'private:',
      '    char *buffer_;',
      '};',
      'int main() {',
      '    std::cout << "hi" << std::endl;',
      '    return 0;',
      '}',
    ].join('\n')
    expect(suggestLanguageMismatch(code, 'cpp')).toBeNull()
  })

  it('suggests cpp (not c) when C++-looking code is pasted with python selected', () => {
    const code = "#include <iostream>\nclass Foo {\npublic:\n    void bar() { std::cout << 1; }\n};\n"
    expect(suggestLanguageMismatch(code, 'python')).toBe('cpp')
  })
})
