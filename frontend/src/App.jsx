import React from 'react'
import { Routes, Route } from 'react-router-dom'
import { AppStateProvider } from './state/AppStateContext.jsx'
import { ShellProvider } from './shell/ShellContext.jsx'
import { AppShell } from './shell/AppShell.jsx'
import Overview from './pages/Overview.jsx'
import Analyze from './pages/Analyze.jsx'
import Issues from './pages/Issues.jsx'
import HotspotsPage from './pages/HotspotsPage.jsx'
import QualityPage from './pages/QualityPage.jsx'
import Repository from './pages/Repository.jsx'
import RepositoryDetail from './pages/RepositoryDetail.jsx'
import HistoryPage from './pages/HistoryPage.jsx'
import FixCenter from './pages/FixCenter.jsx'
import SecurityCenter from './pages/SecurityCenter.jsx'
import CodeHealthMap from './pages/CodeHealthMap.jsx'
import DiffReview from './pages/DiffReview.jsx'
import Reports from './pages/Reports.jsx'
import Rules from './pages/Rules.jsx'
import Models from './pages/Models.jsx'
import Settings from './pages/Settings.jsx'
import DesignSystem from './pages/DesignSystem.jsx'
import Welcome from './pages/Welcome.jsx'

export default function App() {
  return (
    <ShellProvider>
      <AppStateProvider>
        <Routes>
          {/* Standalone splash/welcome screen - deliberately OUTSIDE the
              AppShell route below, so it never carries the dashboard nav/
              top bar and its own CSS (scoped to Welcome.jsx/
              BlackHoleBackground.jsx) never touches any AppShell page. */}
          <Route path="/welcome" element={<Welcome />} />
          <Route element={<AppShell />}>
            <Route path="/" element={<Overview />} />
            <Route path="/analyze" element={<Analyze />} />
            <Route path="/issues" element={<Issues />} />
            <Route path="/hotspots" element={<HotspotsPage />} />
            <Route path="/quality" element={<QualityPage />} />
            <Route path="/repository" element={<Repository />} />
            <Route path="/repository/:id" element={<RepositoryDetail />} />
            <Route path="/history" element={<HistoryPage />} />
            <Route path="/fix-center" element={<FixCenter />} />
            <Route path="/security" element={<SecurityCenter />} />
            <Route path="/code-map/:id?" element={<CodeHealthMap />} />
            <Route path="/diff-review" element={<DiffReview />} />
            <Route path="/reports" element={<Reports />} />
            <Route path="/rules" element={<Rules />} />
            <Route path="/models" element={<Models />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="/design-system" element={<DesignSystem />} />
          </Route>
        </Routes>
      </AppStateProvider>
    </ShellProvider>
  )
}
