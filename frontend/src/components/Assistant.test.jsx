import React from 'react'
import { describe, it, expect, vi, beforeEach, beforeAll } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import Assistant from './Assistant.jsx'

const sendChat = vi.fn()

vi.mock('../api.js', async () => {
  const actual = await vi.importActual('../api.js')
  return { ...actual, sendChat: (...a) => sendChat(...a) }
})

beforeAll(() => {
  Element.prototype.scrollIntoView = Element.prototype.scrollIntoView || (() => {})
})

beforeEach(() => { sendChat.mockReset() })

describe('Assistant - per-answer engine honesty badge', () => {
  it('shows "Built-in engine (no LLM)" for a deterministic answer', async () => {
    sendChat.mockResolvedValue({ reply: 'Real answer.', agent: 'risk', actions: [], engine: 'deterministic' })
    render(<Assistant open context={{}} onAction={vi.fn()} />)

    fireEvent.change(screen.getByPlaceholderText(/analyze code first/i), { target: { value: 'why is my score low' } })
    fireEvent.click(screen.getByRole('button', { name: /send/i }))

    await screen.findByText('Real answer.')
    expect(screen.getByText(/built-in engine \(no llm\)/i)).toBeInTheDocument()
    expect(screen.queryByText(/llm:/i)).not.toBeInTheDocument()
  })

  it('shows "LLM: <model>" only for an answer that actually came from the LLM engine', async () => {
    sendChat.mockResolvedValue({ reply: 'LLM answer.', agent: 'llm', actions: [], engine: 'llm:gpt-4o-mini' })
    render(<Assistant open context={{}} onAction={vi.fn()} />)

    fireEvent.change(screen.getByPlaceholderText(/analyze code first/i), { target: { value: 'anything' } })
    fireEvent.click(screen.getByRole('button', { name: /send/i }))

    await screen.findByText('LLM answer.')
    expect(screen.getByText(/llm: gpt-4o-mini/i)).toBeInTheDocument()
  })

  it('never shows a blanket "not an LLM" claim unrelated to the actual answer', async () => {
    sendChat.mockResolvedValue({ reply: 'First.', agent: 'risk', actions: [], engine: 'deterministic' })
    render(<Assistant open context={{}} onAction={vi.fn()} />)
    fireEvent.change(screen.getByPlaceholderText(/analyze code first/i), { target: { value: 'q1' } })
    fireEvent.click(screen.getByRole('button', { name: /send/i }))
    await screen.findByText('First.')

    sendChat.mockResolvedValue({ reply: 'Second.', agent: 'llm', actions: [], engine: 'llm:gpt-4o-mini' })
    fireEvent.change(screen.getByPlaceholderText(/analyze code first/i), { target: { value: 'q2' } })
    fireEvent.click(screen.getByRole('button', { name: /send/i }))
    await screen.findByText('Second.')

    // each message carries its OWN badge, not a single page-wide claim
    expect(screen.getByText(/built-in engine \(no llm\)/i)).toBeInTheDocument()
    expect(screen.getByText(/llm: gpt-4o-mini/i)).toBeInTheDocument()
  })

  it('shows "LLM: <model> (local)" for a local Ollama answer', async () => {
    sendChat.mockResolvedValue({
      reply: 'Local answer.', agent: 'llm', actions: [],
      engine: 'llm:qwen2.5:7b-instruct-q4_0 (local)',
    })
    render(<Assistant open context={{}} onAction={vi.fn()} />)
    fireEvent.change(screen.getByPlaceholderText(/analyze code first/i), { target: { value: 'anything' } })
    fireEvent.click(screen.getByRole('button', { name: /send/i }))
    await screen.findByText('Local answer.')
    expect(screen.getByText(/llm: qwen2\.5:7b-instruct-q4_0 \(local\)/i)).toBeInTheDocument()
  })
})

describe('Assistant - Phase 14 scoped contexts', () => {
  it('defaults to the Code Assistant / analyze scope when context has no scope field', () => {
    const { container } = render(<Assistant open context={{}} onAction={vi.fn()} />)
    expect(container.querySelector('.assistant-head').textContent).toMatch(/codeguardian code assistant/i)
    expect(screen.getByText(/find all vulnerabilities/i)).toBeInTheDocument()
  })

  it('switches header, quick prompts and placeholder to the Repository Assistant for scope: "repository"', () => {
    const { container } = render(<Assistant open context={{ scope: 'repository', repo: { url: 'https://github.com/a/b' } }} onAction={vi.fn()} />)
    expect(container.querySelector('.assistant-head').textContent).toMatch(/codeguardian repository assistant/i)
    expect(screen.getByText(/context: https:\/\/github\.com\/a\/b/i)).toBeInTheDocument()
    expect(screen.getByText(/scan this repository/i)).toBeInTheDocument()
    expect(screen.queryByText(/find all vulnerabilities/i)).not.toBeInTheDocument()
  })

  it('shows "no repository scanned yet" when repository scope has no repo loaded', () => {
    render(<Assistant open context={{ scope: 'repository' }} onAction={vi.fn()} />)
    expect(screen.getByText(/no repository scanned yet/i)).toBeInTheDocument()
  })

  it('renders a scope-mismatch reply with its "Open Analyze" action in repository scope', async () => {
    sendChat.mockResolvedValue({
      reply: 'That needs a single open file - switch to Analyze.',
      agent: 'scope_mismatch', actions: [{ label: 'Open Analyze', type: 'open-analyze' }],
      engine: 'deterministic',
    })
    const onAction = vi.fn()
    render(<Assistant open context={{ scope: 'repository' }} onAction={onAction} />)
    fireEvent.change(screen.getByPlaceholderText(/scan a repository first/i), { target: { value: 'why is my security score low' } })
    fireEvent.click(screen.getByRole('button', { name: /send/i }))
    await screen.findByText(/switch to analyze/i)
    fireEvent.click(screen.getByRole('button', { name: /open analyze/i }))
    expect(onAction).toHaveBeenCalledWith({ label: 'Open Analyze', type: 'open-analyze' })
  })
})
