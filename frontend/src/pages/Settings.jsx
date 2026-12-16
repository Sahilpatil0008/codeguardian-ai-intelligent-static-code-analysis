import React from 'react'
import { Moon, Sun, RotateCcw } from 'lucide-react'
import { PageHeader } from '../shell/PageHeader.jsx'
import { Card, CardHeader, CardBody } from '../components/ui/Card.jsx'
import { Button } from '../components/ui/Button.jsx'
import { Select } from '../components/ui/Select.jsx'
import { useThemeContext } from '../shell/ShellContext.jsx'
import { useSettings, DEFAULT_SETTINGS } from '../state/useSettings.js'

export default function Settings() {
  const { theme, setTheme } = useThemeContext()
  const { settings, update, reset } = useSettings()

  return (
    <div className="max-w-xl space-y-5">
      <PageHeader title="Settings" subtitle="Local preferences for this browser." />

      <Card>
        <CardHeader title="Appearance" />
        <CardBody className="flex items-center gap-2">
          <Button variant={theme === 'dark' ? 'primary' : 'secondary'} onClick={() => setTheme('dark')}>
            <Moon className="size-4" /> Dark
          </Button>
          <Button variant={theme === 'light' ? 'primary' : 'secondary'} onClick={() => setTheme('light')}>
            <Sun className="size-4" /> Light
          </Button>
          <span className="text-xs text-dim">Saved to this browser's local storage.</span>
        </CardBody>
      </Card>

      <Card>
        <CardHeader
          title="Quality gate thresholds"
          subtitle="Used by the Quality Gate on Overview and Repository. Changes apply immediately, everywhere."
          actions={
            <Button variant="ghost" size="sm" onClick={reset} title="Restore defaults">
              <RotateCcw className="size-3.5" /> Reset
            </Button>
          }
        />
        <CardBody className="space-y-4">
          <label className="flex flex-col gap-1 text-xs font-medium text-muted">
            Max critical findings allowed
            <input
              type="number"
              min={0}
              value={settings.maxCritical}
              onChange={(e) => update({ maxCritical: Math.max(0, Number(e.target.value) || 0) })}
              className="h-9 w-32 rounded-md border border-border-lite bg-panel-2 px-3 text-sm text-text focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            />
            <span className="font-normal text-dim">Default: {DEFAULT_SETTINGS.maxCritical}</span>
          </label>
          <Select
            label="Minimum security rating to pass"
            value={settings.minSecurityRating}
            onChange={(e) => update({ minSecurityRating: e.target.value })}
            options={['A', 'B', 'C', 'D', 'E'].map((v) => ({ value: v, label: v }))}
            className="w-32"
          />
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="GitHub repository scans" subtitle="Scan limits and the GITHUB_TOKEN environment variable." />
        <CardBody className="space-y-4">
          <label className="flex flex-col gap-1 text-xs font-medium text-muted">
            Max files per scan
            <input
              type="number"
              min={1}
              value={settings.repoMaxFiles}
              onChange={(e) => update({ repoMaxFiles: Math.max(1, Number(e.target.value) || 1) })}
              className="h-9 w-32 rounded-md border border-border-lite bg-panel-2 px-3 text-sm text-text focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            />
            <span className="font-normal text-dim">
              The backend scans up to this many supported files per repository (large repos are marked partial
              and resumable beyond this cap). Default: {DEFAULT_SETTINGS.repoMaxFiles.toLocaleString()}.
            </span>
          </label>

          <label className="flex flex-col gap-1 text-xs font-medium text-muted">
            Max file size (KB)
            <input
              type="number"
              min={1}
              placeholder="1000 (backend default)"
              value={settings.repoMaxFileSizeKb ?? ''}
              onChange={(e) => update({ repoMaxFileSizeKb: e.target.value ? Math.max(1, Number(e.target.value)) : null })}
              className="h-9 w-48 rounded-md border border-border-lite bg-panel-2 px-3 text-sm text-text focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            />
            <span className="font-normal text-dim">
              Files larger than this are skipped and listed as "large file" rather than analysed.
              Leave blank for the backend default (1,000 KB).
            </span>
          </label>

          <label className="flex items-center gap-2 text-sm text-text">
            <input
              type="checkbox"
              checked={settings.repoIncludeTests}
              onChange={(e) => update({ repoIncludeTests: e.target.checked })}
              className="size-4 rounded border-border-lite"
            />
            Include test files (tests/, *_test.py, *.test.js, *.spec.ts, ...)
          </label>

          <p className="text-sm text-muted">
            Unauthenticated GitHub API requests are rate-limited. To scan more repositories or private ones,
            set <code className="rounded bg-panel-2 px-1 py-0.5 font-mono text-xs">GITHUB_TOKEN</code> in the
            backend's environment (a fine-grained personal access token with read-only access to public
            repositories is enough) and restart the backend.
          </p>
          <p className="text-xs text-dim">
            Include/exclude glob filters are not implemented yet - the backend always applies its own
            built-in skip list (node_modules, vendor, dist, build, binaries, lock files).
          </p>
        </CardBody>
      </Card>
    </div>
  )
}
