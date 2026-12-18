import React, { useEffect, useMemo, useState } from 'react'
import { ChevronUp, ChevronDown, ChevronsUpDown } from 'lucide-react'
import { cn } from './cn.js'
import { Table, THead, TRow, TH, TD } from './Table.jsx'
import { EmptyState } from './EmptyState.jsx'
import { Skeleton } from './Skeleton.jsx'

/**
 * One shared table for every list in the app (SPEC_UI_V2 Phase 2b):
 * sticky header, sortable columns, row hover (from TRow), selected-row
 * state, mono-font columns, pagination, empty/loading states, keyboard
 * navigation (Arrow keys or j/k, Enter to open).
 *
 * `columns`: [{ key, label, render?(row), sortable?, mono?, accent?,
 *   align?: 'left'|'right', width? }]
 * `rows`: plain objects; sorting reads `row[column.key]` unless
 *   `sortValue(row)` is given on the column.
 */
export function DataTable({
  columns,
  rows,
  rowKey = (row, i) => row.id ?? i,
  defaultSort,
  pageSize = 25,
  onRowClick,
  selectedKey,
  emptyIcon,
  emptyTitle = 'Nothing here',
  emptyDescription,
  loading = false,
  loadingRows = 6,
  className,
  caption,
}) {
  const [sort, setSort] = useState(defaultSort || null)
  const [page, setPage] = useState(0)
  const [focusIdx, setFocusIdx] = useState(0)

  useEffect(() => { setPage(0) }, [rows])

  const sorted = useMemo(() => {
    if (!sort) return rows
    const col = columns.find((c) => c.key === sort.key)
    const getVal = col?.sortValue || ((row) => row[sort.key])
    const copy = [...rows]
    copy.sort((a, b) => {
      const av = getVal(a); const bv = getVal(b)
      if (av == null && bv == null) return 0
      if (av == null) return 1
      if (bv == null) return -1
      if (av < bv) return sort.dir === 'asc' ? -1 : 1
      if (av > bv) return sort.dir === 'asc' ? 1 : -1
      return 0
    })
    return copy
  }, [rows, sort, columns])

  const pageCount = Math.max(1, Math.ceil(sorted.length / pageSize))
  const pageRows = sorted.slice(page * pageSize, page * pageSize + pageSize)

  const toggleSort = (col) => {
    if (!col.sortable) return
    setSort((prev) => {
      if (!prev || prev.key !== col.key) return { key: col.key, dir: 'asc' }
      if (prev.dir === 'asc') return { key: col.key, dir: 'desc' }
      return null
    })
  }

  const onKeyDown = (e) => {
    if (!pageRows.length) return
    if (e.key === 'ArrowDown' || e.key === 'j' || e.key === 'J') {
      e.preventDefault(); setFocusIdx((i) => Math.min(pageRows.length - 1, i + 1))
    } else if (e.key === 'ArrowUp' || e.key === 'k' || e.key === 'K') {
      e.preventDefault(); setFocusIdx((i) => Math.max(0, i - 1))
    } else if (e.key === 'Enter') {
      e.preventDefault(); onRowClick?.(pageRows[focusIdx])
    }
  }

  if (loading) {
    return (
      <div className={cn('p-4 space-y-2', className)}>
        {Array.from({ length: loadingRows }).map((_, i) => <Skeleton key={i} className="h-8 w-full" />)}
      </div>
    )
  }

  if (!rows.length) {
    return <EmptyState icon={emptyIcon} title={emptyTitle} description={emptyDescription} className={className} />
  }

  return (
    <div className={className} tabIndex={0} onKeyDown={onKeyDown} role="grid" aria-label={caption}>
      <Table>
        <THead>
          <TRow className="hover:bg-transparent">
            {columns.map((col) => (
              <TH
                key={col.key}
                style={col.width ? { width: col.width } : undefined}
                className={cn(col.align === 'right' && 'text-right', col.sortable && 'cursor-pointer select-none')}
                onClick={() => toggleSort(col)}
              >
                <span className="inline-flex items-center gap-1">
                  {col.label}
                  {col.sortable && (
                    sort?.key === col.key
                      ? (sort.dir === 'asc' ? <ChevronUp className="size-3" /> : <ChevronDown className="size-3" />)
                      : <ChevronsUpDown className="size-3 opacity-40" />
                  )}
                </span>
              </TH>
            ))}
          </TRow>
        </THead>
        <tbody>
          {pageRows.map((row, i) => {
            const key = rowKey(row, i)
            const isSelected = selectedKey != null && key === selectedKey
            const isFocused = i === focusIdx
            return (
              <TRow
                key={key}
                onClick={() => { setFocusIdx(i); onRowClick?.(row) }}
                aria-selected={isSelected}
                className={cn(
                  onRowClick && 'cursor-pointer',
                  isSelected && 'bg-accent/10',
                  isFocused && !isSelected && 'bg-panel-2/60'
                )}
              >
                {columns.map((col) => (
                  <TD
                    key={col.key}
                    className={cn(
                      col.align === 'right' && 'text-right tabular-nums',
                      col.mono && 'font-mono text-xs',
                      col.accent && 'text-accent'
                    )}
                  >
                    {col.render ? col.render(row) : row[col.key]}
                  </TD>
                ))}
              </TRow>
            )
          })}
        </tbody>
      </Table>
      {pageCount > 1 && (
        <div className="flex items-center justify-between gap-3 border-t border-border px-3 py-2 text-xs text-muted">
          <span>
            {page * pageSize + 1}-{Math.min(sorted.length, (page + 1) * pageSize)} of {sorted.length}
          </span>
          <div className="flex items-center gap-2">
            <button
              className="rounded border border-border-lite px-2 py-1 disabled:opacity-40"
              disabled={page === 0}
              onClick={() => setPage((p) => Math.max(0, p - 1))}
            >
              Prev
            </button>
            <span>Page {page + 1} / {pageCount}</span>
            <button
              className="rounded border border-border-lite px-2 py-1 disabled:opacity-40"
              disabled={page >= pageCount - 1}
              onClick={() => setPage((p) => Math.min(pageCount - 1, p + 1))}
            >
              Next
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
