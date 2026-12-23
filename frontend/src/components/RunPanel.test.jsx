import React from 'react'
import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import RunPanel from './RunPanel.jsx'
import { normalizeError as realNormalizeError } from '../api.js'

const { runCodeMock } = vi.hoisted(() => ({ runCodeMock: vi.fn() }))

vi.mock('../api.js', async () => {
  const actual = await vi.importActual('../api.js')
  return { ...actual, runCode: runCodeMock }
})

const SQRT_CODE = [
  'import math',
  'num = float(input("Enter a number: "))',
  'result = math.sqrt(num)',
  'print(f"The square root of {num} is {result}")',
].join('\n')

describe('RunPanel - P0 bug #1 (inline Run Code panel, Program Input)', () => {
  it('runs the square-root program with input 7 and shows prompt, input and output in order', async () => {
    runCodeMock.mockResolvedValue({
      status: 'success', ok: true,
      stdout: 'Enter a number: \n7\nThe square root of 7.0 is 2.6457513110645907\n',
      stderr: '', exit_code: 0, execution_time: 0.05, memory_mb: 12.3,
    })
    render(<RunPanel code={SQRT_CODE} filename="sqrt.py" />)

    // program needs input -> Program Input control is offered
    fireEvent.click(screen.getByRole('button', { name: /Program Input/ }))
    const textarea = screen.getByPlaceholderText(/10/)
    fireEvent.change(textarea, { target: { value: '7' } })

    fireEvent.click(screen.getByText('▶ Run Code'))

    await waitFor(() => expect(runCodeMock).toHaveBeenCalled())
    expect(runCodeMock).toHaveBeenCalledWith(SQRT_CODE, 5, '7', 'python')

    await waitFor(() => expect(screen.getByText(/EXECUTION SUCCESS/)).toBeInTheDocument())
    const out = screen.getByText((_, el) => el?.className === 'run-out')
    // prompt, supplied line, output - each on its own line, never run together
    expect(out.textContent).toBe('Enter a number: \n7\nThe square root of 7.0 is 2.6457513110645907\n')
    expect(out.textContent).not.toContain('Enter a number: The square root')
  })

  it('shows PROGRAM INPUT REQUIRED guidance instead of a raw EOFError when input is missing', async () => {
    runCodeMock.mockResolvedValue({
      status: 'input_required', ok: false,
      reasons: ['This program requires input before it can run. Enter the required values in Program Input and click Run Code again.'],
      stdout: '', stderr: 'EOFError', exit_code: 1, execution_time: 0.02, memory_mb: 5,
    })
    render(<RunPanel code={SQRT_CODE} filename="sqrt.py" />)
    fireEvent.click(screen.getByText('▶ Run Code'))

    await waitFor(() => expect(screen.getByText(/INPUT REQUIRED/)).toBeInTheDocument())
    expect(screen.getAllByText(/requires input before it can run/).length).toBeGreaterThan(0)
    // the raw EOFError is only available behind a collapsed "Technical details"
    // disclosure, never shown as the primary message
    expect(screen.getByText('Technical details (traceback)')).toBeInTheDocument()
  })

  it('shows a plain disabled notice (not an error) when the backend has Run Code turned off', async () => {
    runCodeMock.mockResolvedValue({
      ok: false, status: 'disabled',
      detail: 'Code execution is disabled in this deployment (CG_ENABLE_RUN_CODE=false). See docs/SECURITY.md for why, and how to enable it safely.',
    })
    render(<RunPanel code='print(1)' filename="t.py" />)
    fireEvent.click(screen.getByText('▶ Run Code'))

    await waitFor(() => expect(screen.getByText(/RUN CODE DISABLED/)).toBeInTheDocument())
    expect(screen.getByText(/CG_ENABLE_RUN_CODE=false/)).toBeInTheDocument()
    // not rendered as a scary red error block
    expect(screen.queryByText(/Execution failed/)).not.toBeInTheDocument()
  })

  it('collapses by default when embedded (collapsible) and expands on Run Code', async () => {
    runCodeMock.mockResolvedValue({ status: 'success', ok: true, stdout: 'hi\n', stderr: '', exit_code: 0, execution_time: 0.01, memory_mb: 1 })
    render(<RunPanel code='print("hi")' filename="t.py" collapsible />)
    expect(screen.getByText(/Collapsed/)).toBeInTheDocument()

    fireEvent.click(screen.getByText('▶ Run Code'))
    await waitFor(() => expect(screen.getByText(/EXECUTION SUCCESS/)).toBeInTheDocument())
    expect(screen.queryByText(/^Collapsed/)).not.toBeInTheDocument()
  })
})

describe('RunPanel - Phase 15 C/C++ compile-then-execute', () => {
  it('sends language="cpp" and enables Run Code for a .cpp file', async () => {
    runCodeMock.mockResolvedValue({
      status: 'success', ok: true, stdout: 'hi from cpp\n', stderr: '', exit_code: 0,
      execution_time: 0.1, memory_mb: 3, language: 'cpp', stage: 'run',
    })
    const cppCode = '#include <iostream>\nint main(){ std::cout << "hi from cpp\\n"; }'
    render(<RunPanel code={cppCode} filename="thing.cpp" />)

    const runBtn = screen.getByText('▶ Run Code')
    expect(runBtn).not.toBeDisabled()
    fireEvent.click(runBtn)

    await waitFor(() => expect(runCodeMock).toHaveBeenCalled())
    expect(runCodeMock).toHaveBeenCalledWith(cppCode, 5, null, 'cpp')
    await waitFor(() => expect(screen.getByText(/EXECUTION SUCCESS/)).toBeInTheDocument())
  })

  it('shows a distinct COMPILE ERROR status with the compiler diagnostic, not a generic runtime error', async () => {
    runCodeMock.mockResolvedValue({
      status: 'compile_error', ok: false, stage: 'compile',
      stdout: '', stderr: "main.c:1:22: error: expected expression\n1 error generated.",
      exit_code: 1, execution_time: 0.05, memory_mb: 0, language: 'c',
      reasons: ['Compilation failed - see the compiler output below.'],
    })
    render(<RunPanel code="int main(){ int x = ; }" filename="thing.c" />)
    fireEvent.click(screen.getByText('▶ Run Code'))

    await waitFor(() => expect(screen.getByText(/COMPILE ERROR/)).toBeInTheDocument())
    expect(screen.getByText(/rejected this code before it ever ran/)).toBeInTheDocument()
    expect(screen.getByText(/expected expression/)).toBeInTheDocument()
  })

  it('disables Run Code for a language with no runner (e.g. JavaScript)', () => {
    render(<RunPanel code="console.log(1)" filename="thing.js" />)
    expect(screen.getByText('▶ Run Code')).toBeDisabled()
    expect(screen.getByText(/Python, C and C\+\+ only/)).toBeInTheDocument()
  })
})

describe('normalizeError', () => {
  it('never renders [object Object] - falls back to a readable string', () => {
    expect(realNormalizeError({ foo: 'bar' })).not.toBe('[object Object]')
    expect(realNormalizeError(null)).toBe('An unexpected error occurred.')
  })
})
