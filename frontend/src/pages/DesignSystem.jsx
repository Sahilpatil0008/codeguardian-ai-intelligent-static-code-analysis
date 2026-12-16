import React, { useState } from 'react'
import { AlertTriangle } from 'lucide-react'
import { PageHeader } from '../shell/PageHeader.jsx'
import { Button, IconButton } from '../components/ui/Button.jsx'
import { Badge, SeverityBadge } from '../components/ui/Badge.jsx'
import { RatingBadge } from '../components/ui/RatingBadge.jsx'
import { Card, CardHeader, CardBody } from '../components/ui/Card.jsx'
import { Tabs, TabPanel } from '../components/ui/Tabs.jsx'
import { Tooltip } from '../components/ui/Tooltip.jsx'
import { Dialog } from '../components/ui/Dialog.jsx'
import { Drawer } from '../components/ui/Drawer.jsx'
import { Skeleton } from '../components/ui/Skeleton.jsx'
import { EmptyState } from '../components/ui/EmptyState.jsx'
import { Progress } from '../components/ui/Progress.jsx'
import { Table, THead, TRow, TH, TD } from '../components/ui/Table.jsx'
import { Select } from '../components/ui/Select.jsx'
import { Checkbox } from '../components/ui/Checkbox.jsx'
import { Kbd } from '../components/ui/Kbd.jsx'

function Section({ title, children }) {
  return (
    <section className="space-y-3">
      <h2 className="text-sm font-semibold text-text">{title}</h2>
      <div className="flex flex-wrap items-center gap-3 rounded-lg border border-border bg-panel p-4">{children}</div>
    </section>
  )
}

/** Living style guide: every reusable UI primitive in one place, in both themes. */
export default function DesignSystem() {
  const [dialogOpen, setDialogOpen] = useState(false)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [tab, setTab] = useState('why')
  const [checked, setChecked] = useState(true)

  return (
    <div className="space-y-6">
      <PageHeader title="Design System" subtitle="Every reusable primitive in src/components/ui/. Toggle the theme button in the top bar to check both." />

      <Section title="Buttons">
        <Button variant="primary">Primary</Button>
        <Button variant="secondary">Secondary</Button>
        <Button variant="ghost">Ghost</Button>
        <Button variant="danger">Danger</Button>
        <Button variant="primary" loading>Loading</Button>
        <Button variant="primary" disabled>Disabled</Button>
        <IconButton aria-label="Warning"><AlertTriangle className="size-4" /></IconButton>
      </Section>

      <Section title="Badges &amp; ratings">
        <Badge tone="neutral">Neutral</Badge>
        <Badge tone="accent">Accent</Badge>
        <Badge tone="success">Success</Badge>
        <Badge tone="warning">Warning</Badge>
        <Badge tone="danger">Danger</Badge>
        <SeverityBadge severity="critical" />
        <SeverityBadge severity="high" />
        <SeverityBadge severity="medium" />
        <SeverityBadge severity="low" type="bug" />
        {['A', 'B', 'C', 'D', 'E'].map((r) => <RatingBadge key={r} rating={r} />)}
      </Section>

      <Section title="Card">
        <Card className="w-72">
          <CardHeader title="Card title" subtitle="Card subtitle" />
          <CardBody>Card body content.</CardBody>
        </Card>
      </Section>

      <Section title="Tabs">
        <div className="w-full">
          <Tabs tabs={[{ id: 'why', label: 'Why' }, { id: 'where', label: 'Where' }, { id: 'fix', label: 'How to fix', count: 3 }]} active={tab} onChange={setTab} />
          <TabPanel id="why" active={tab} className="p-3 text-sm text-muted">Why panel content.</TabPanel>
          <TabPanel id="where" active={tab} className="p-3 text-sm text-muted">Where panel content.</TabPanel>
          <TabPanel id="fix" active={tab} className="p-3 text-sm text-muted">Fix panel content.</TabPanel>
        </div>
      </Section>

      <Section title="Tooltip, Dialog, Drawer">
        <Tooltip content="How is this calculated?"><Button variant="secondary">Hover me</Button></Tooltip>
        <Button variant="secondary" onClick={() => setDialogOpen(true)}>Open dialog</Button>
        <Button variant="secondary" onClick={() => setDrawerOpen(true)}>Open drawer</Button>
        <Dialog open={dialogOpen} onClose={() => setDialogOpen(false)} title="Example dialog">
          Dialog content, focus-trapped, closes on Escape or overlay click.
        </Dialog>
        <Drawer open={drawerOpen} onClose={() => setDrawerOpen(false)} title="Example drawer">
          <div className="p-4 text-sm text-muted">Drawer content.</div>
        </Drawer>
      </Section>

      <Section title="Skeleton &amp; EmptyState">
        <Skeleton className="h-8 w-40" />
        <div className="w-full">
          <EmptyState icon={AlertTriangle} title="Nothing here" description="Example empty state description." />
        </div>
      </Section>

      <Section title="Progress">
        <Progress value={72} className="w-64" label="Example progress" />
      </Section>

      <Section title="Table">
        <div className="w-full overflow-hidden rounded-md border border-border">
          <Table>
            <THead><TRow><TH>Rule</TH><TH>Severity</TH></TRow></THead>
            <tbody>
              <TRow><TD>CG-S101</TD><TD><SeverityBadge severity="critical" compact /></TD></TRow>
              <TRow><TD>CG-S102</TD><TD><SeverityBadge severity="high" compact /></TD></TRow>
            </tbody>
          </Table>
        </div>
      </Section>

      <Section title="Select, Checkbox, Kbd">
        <Select label="Severity" options={[{ value: 'all', label: 'All' }, { value: 'critical', label: 'Critical' }]} />
        <Checkbox label="Include tests" checked={checked} onChange={(e) => setChecked(e.target.checked)} />
        <span className="text-sm text-muted">Shortcut: <Kbd>⌘</Kbd> <Kbd>K</Kbd></span>
      </Section>
    </div>
  )
}
