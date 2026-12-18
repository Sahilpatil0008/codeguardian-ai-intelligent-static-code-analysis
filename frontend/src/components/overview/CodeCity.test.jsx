import React from 'react'
import { describe, it, expect, vi } from 'vitest'
import { render, fireEvent } from '@testing-library/react'
import { CodeCity } from './CodeCity.jsx'

function hotspot(name, findings, i) {
  return { name, line: i + 1, lines: 10, security_findings: findings, security_risk: findings > 0 ? 'HIGH' : 'NONE', probability: 0.2 }
}

describe('CodeCity - label overlap fix', () => {
  it('never renders two visible labels whose bounding boxes overlap', () => {
    // Short adjacent names at a shared grid distance used to overlap under
    // the old "always label if <=10 blocks" rule - this covers a case with
    // more than 10 blocks too, where no label was ever shown before.
    const hotspots = Array.from({ length: 16 }, (_, i) => hotspot(`fn_${i}`, i % 3, i))
    const { container } = render(<CodeCity hotspots={hotspots} />)
    const texts = Array.from(container.querySelectorAll('text'))
    expect(texts.length).toBeGreaterThan(0)

    const boxes = texts.map((t) => {
      // <text> coordinates are local to its parent <g translate(...)> -
      // add the group's translate to get comparable screen-space boxes.
      const transform = t.closest('g')?.style?.transform || ''
      const m = transform.match(/translate\(([-\d.]+)px,\s*([-\d.]+)px\)/)
      const gx = m ? parseFloat(m[1]) : 0
      const gy = m ? parseFloat(m[2]) : 0
      const x = gx + (parseFloat(t.getAttribute('x')) || 0)
      const y = gy + (parseFloat(t.getAttribute('y')) || 0)
      const w = (t.textContent.length || 1) * 5.4
      return { left: x - w / 2, right: x + w / 2, top: y - 6, bottom: y + 6 }
    })
    for (let i = 0; i < boxes.length; i++) {
      for (let j = i + 1; j < boxes.length; j++) {
        const a = boxes[i], b = boxes[j]
        const overlap = a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top
        expect(overlap).toBe(false)
      }
    }
  })

  it('file mode renders one block per repo file and reports its path on click', () => {
    const onSelect = vi.fn()
    const hotspots = [
      { name: 'app.py', key: 'app.py', path: 'app.py', security_findings: 2, security_risk: 'HIGH' },
      { name: 'util.py', key: 'util.py', path: 'util.py', security_findings: 0, security_risk: 'NONE' },
    ]
    const { container } = render(<CodeCity mode="file" hotspots={hotspots} onSelect={onSelect} />)
    const groups = container.querySelectorAll('svg g')
    expect(groups.length).toBe(2)
    fireEvent.click(groups[0])
    expect(onSelect).toHaveBeenCalledTimes(1)
    expect(onSelect.mock.calls[0][0].path).toBeDefined()
  })
})
