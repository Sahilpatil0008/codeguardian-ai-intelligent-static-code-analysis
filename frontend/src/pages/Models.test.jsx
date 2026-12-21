import React from 'react'
import { describe, it, expect, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import Models from './Models.jsx'

const { MODEL_INFO, LANGUAGES } = vi.hoisted(() => {
  const MODEL_INFO = {
    name: 'XGBoost (gradient boosted trees) over Tree-sitter AST features',
    available: true,
    data_source: 'synthetic bug-injection data (see app/ml/dataset.py)',
    metrics: {
      dataset: { total: 526, buggy: 338, clean: 188 },
      features: 45,
      train: { precision: 0.93, recall: 0.937, f1: 0.934, roc_auc: 0.983, accuracy: 0.914, samples: 420 },
      test: { precision: 0.778, recall: 0.618, f1: 0.689, roc_auc: 0.692, accuracy: 0.641, samples: 106,
             confusion_matrix: [[26, 12], [26, 42]] },
    },
    feature_importance: [],
    comparison: null,
    languages: {
      python: {
        name: 'XGBoost (gradient boosted trees) over Tree-sitter AST features',
        available: true,
        data_source: 'synthetic bug-injection data (see app/ml/dataset.py)',
        metrics: {
          dataset: { total: 526, buggy: 338, clean: 188 },
          features: 45,
          train: { precision: 0.93, recall: 0.937, f1: 0.934, roc_auc: 0.983, accuracy: 0.914, samples: 420 },
          test: { precision: 0.778, recall: 0.618, f1: 0.689, roc_auc: 0.692, accuracy: 0.641, samples: 106,
                 confusion_matrix: [[26, 12], [26, 42]] },
        },
        feature_importance: [],
      },
      c: {
        name: 'Logistic Regression over Tree-sitter AST features (calibrated)',
        version: 'v1',
        available: true,
        data_source: 'DiverseVul (real open-source C/C++ vulnerability fix commits)',
        metrics: {
          dataset: { total: 22933, vulnerable: 1623, clean: 21310, projects: 121,
                    split_method: 'grouped by project (never random per function)' },
          features: 28,
          test: { roc_auc: 0.7488, pr_auc: 0.125, precision: 0.164, recall: 0.3778, f1: 0.2287,
                 mcc: 0.1968, accuracy: 0.8885, samples: 3084, confusion_matrix: [[2689, 260], [84, 51]] },
          validation_comparison: [],
        },
        feature_importance: [],
      },
      javascript: {
        name: 'Heuristic structural scoring + Tree-sitter AST (no trained model loaded)',
        available: true,
        data_source: null,
        metrics: {},
        feature_importance: [],
      },
    },
  }
  const LANGUAGES = [
    { name: 'python', display: 'Python', extensions: ['.py'], ml_enabled: true, ml_available: true },
    { name: 'c', display: 'C', extensions: ['.c'], ml_enabled: true, ml_available: true },
    { name: 'javascript', display: 'JavaScript', extensions: ['.js'], ml_enabled: false, ml_available: false },
  ]
  return { MODEL_INFO, LANGUAGES }
})

vi.mock('../api.js', () => ({
  fetchModelInfo: vi.fn().mockResolvedValue(MODEL_INFO),
  fetchLanguages: vi.fn().mockResolvedValue(LANGUAGES),
}))

describe('Models page - base rate and real metrics', () => {
  it('shows the C model base rate computed from real dataset numbers', async () => {
    render(<Models />)
    await waitFor(() => expect(screen.getByText('Language coverage')).toBeInTheDocument())
    // 1623 / 22933 = 7.1%
    expect(screen.getAllByText('7.1%').length).toBeGreaterThan(0)
  })

  it('shows the Python model base rate (synthetic data, different ratio)', async () => {
    render(<Models />)
    await waitFor(() => expect(screen.getByText('Language coverage')).toBeInTheDocument())
    // 338 / 526 = 64.3%
    expect(screen.getAllByText('64.3%').length).toBeGreaterThan(0)
  })

  it('shows ROC-AUC and PR-AUC for the C model test split', async () => {
    render(<Models />)
    await waitFor(() => expect(screen.getByText('Language coverage')).toBeInTheDocument())
    expect(screen.getAllByText('0.749').length).toBeGreaterThan(0)
    expect(screen.getAllByText('0.125').length).toBeGreaterThan(0)
  })

  it('shows the low-probability base-rate note', async () => {
    render(<Models />)
    await waitFor(() => expect(screen.getByText('Language coverage')).toBeInTheDocument())
    expect(screen.getAllByText(/Low absolute probabilities are expected because most functions are safe/).length)
      .toBeGreaterThan(0)
    expect(screen.getAllByText(/ML signal, not proof of a bug/).length).toBeGreaterThan(0)
  })

  it('never shows accuracy as a headline metric column', async () => {
    render(<Models />)
    await waitFor(() => expect(screen.getByText('Language coverage')).toBeInTheDocument())
    const headers = screen.getAllByRole('columnheader').map((h) => h.textContent)
    // accuracy must be the LAST metric column (after roc_auc/pr_auc/precision/recall/f1/mcc), never first
    const accIdx = headers.indexOf('accuracy')
    const rocIdx = headers.indexOf('roc_auc')
    expect(accIdx).toBeGreaterThan(-1)
    expect(rocIdx).toBeGreaterThan(-1)
    expect(accIdx).toBeGreaterThan(rocIdx)
  })

  it('shows the real model version pinned by the registry', async () => {
    render(<Models />)
    await waitFor(() => expect(screen.getByText('Language coverage')).toBeInTheDocument())
    expect(screen.getByText('version: v1')).toBeInTheDocument()
  })

  it('labels each language honestly: real model vs heuristic', async () => {
    render(<Models />)
    await waitFor(() => expect(screen.getByText('Language coverage')).toBeInTheDocument())
    expect(screen.getByText(/Python: trained model loaded/)).toBeInTheDocument()
    expect(screen.getByText(/C: trained model loaded/)).toBeInTheDocument()
    expect(screen.getByText(/JavaScript: heuristic/)).toBeInTheDocument()
  })
})

describe('Models page - candidate (not-yet-active) versions', () => {
  it('renders a pending-review candidate card without touching the active one', async () => {
    const infoWithCandidate = {
      ...MODEL_INFO,
      languages: {
        ...MODEL_INFO.languages,
        python: {
          ...MODEL_INFO.languages.python,
          candidate_versions: [{
            version: 'v1_cvefixes',
            status: 'registered, not active yet - pending review',
            data_source: 'CVEfixes (real open-source Python vulnerability fix commits)',
            metrics: {
              dataset: { total: 4000, vulnerable: 900, clean: 3100, projects: 250 },
              test: { roc_auc: 0.71, pr_auc: 0.22, precision: 0.3, recall: 0.4, f1: 0.34, mcc: 0.2, samples: 600 },
              paired_accuracy: { paired_accuracy: 0.63, pairs_evaluated: 150 },
            },
          }],
        },
      },
    }
    const api = await import('../api.js')
    api.fetchModelInfo.mockResolvedValueOnce(infoWithCandidate)

    render(<Models />)
    await waitFor(() => expect(screen.getByText('Language coverage')).toBeInTheDocument())
    expect(screen.getByText('Candidate model(s) - registered, not yet active')).toBeInTheDocument()
    expect(screen.getByText('registered, not active yet - pending review')).toBeInTheDocument()
    expect(screen.getByText(/Python - v1_cvefixes/)).toBeInTheDocument()
    // the active python card's own numbers (64.3% base rate) must still be present, unchanged
    expect(screen.getAllByText('64.3%').length).toBeGreaterThan(0)
  })
})
