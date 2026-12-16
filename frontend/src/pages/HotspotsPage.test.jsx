import React from 'react'
import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import { ModelContextBanner } from './HotspotsPage.jsx'

const C_MODEL = {
  name: 'Logistic Regression + Tree-sitter AST features (calibrated)',
  data_source: 'DiverseVul (real open-source C/C++ vulnerability fix commits)',
  available: true,
  dataset: { total: 22933, vulnerable: 1623, clean: 21310, projects: 121 },
  test_metrics: { roc_auc: 0.7488, pr_auc: 0.125, precision: 0.164, recall: 0.3778 },
}

const HEURISTIC_MODEL = {
  name: 'Heuristic structural scoring + Tree-sitter AST (no trained model loaded for this language)',
  data_source: null,
  available: true,
}

describe('HotspotsPage - ModelContextBanner', () => {
  it('shows the dataset base rate computed from real numbers, not hardcoded', () => {
    const { container } = render(<ModelContextBanner model={C_MODEL} />)
    // 1623 / 22933 = 7.1%
    expect(screen.getByText('7.1%')).toBeInTheDocument()
    expect(container.textContent).toContain('(1623/22933)')
  })

  it('shows ROC-AUC, PR-AUC, precision and recall from test_metrics', () => {
    render(<ModelContextBanner model={C_MODEL} />)
    expect(screen.getByText('0.75')).toBeInTheDocument()  // roc_auc
    expect(screen.getByText('0.13')).toBeInTheDocument()  // pr_auc
    expect(screen.getByText('0.16')).toBeInTheDocument()  // precision
    expect(screen.getByText('0.38')).toBeInTheDocument()  // recall
  })

  it('shows the model name and data source', () => {
    render(<ModelContextBanner model={C_MODEL} />)
    expect(screen.getByText(C_MODEL.name)).toBeInTheDocument()
    expect(screen.getByText(/DiverseVul/)).toBeInTheDocument()
  })

  it('shows the base-rate framing note', () => {
    render(<ModelContextBanner model={C_MODEL} />)
    expect(screen.getByText(/Low absolute probabilities are expected because most functions are safe/))
      .toBeInTheDocument()
    expect(screen.getByText(/compare against the base rate/)).toBeInTheDocument()
    expect(screen.getByText(/ML signal, not proof of a bug/)).toBeInTheDocument()
  })

  it('renders nothing for a heuristic-only language (no dataset to compare against)', () => {
    const { container } = render(<ModelContextBanner model={HEURISTIC_MODEL} />)
    expect(container).toBeEmptyDOMElement()
  })

  it('renders nothing when model is undefined', () => {
    const { container } = render(<ModelContextBanner model={undefined} />)
    expect(container).toBeEmptyDOMElement()
  })
})
