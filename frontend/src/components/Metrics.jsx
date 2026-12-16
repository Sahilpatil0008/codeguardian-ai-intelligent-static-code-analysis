import React from 'react'

const FIELDS = [
  ['lines', 'Lines', v => v],
  ['code_lines', 'Code lines', v => v],
  ['num_functions', 'Functions', v => v],
  ['num_classes', 'Classes', v => v],
  ['max_complexity', 'Max C°C', v => v],
  ['avg_complexity', 'Avg C°C', v => v],
  ['total_loops', 'Loops', v => v],
  ['total_try_except', 'Try/Except', v => v],
  ['comment_ratio', 'Comment ratio', v => `${Math.round(v * 100)}%`],
  ['total_ast_nodes', 'AST nodes', v => v],
  ['ast_max_depth', 'AST depth', v => v],
  ['max_function_length', 'Longest fn', v => <>{v}<small> ln</small></>],
]

export default function Metrics({ metrics }) {
  return (
    <div className="metrics-grid">
      {FIELDS.map(([key, label, fmt]) => (
        <div key={key} className="metric-cell">
          <div className="k">{label}</div>
          <div className="v">{metrics[key] != null ? fmt(metrics[key]) : '—'}</div>
        </div>
      ))}
    </div>
  )
}
