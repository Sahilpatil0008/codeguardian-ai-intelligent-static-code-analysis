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
})
