# CodeGuardian AI: Full UI Redesign v2 (paste into Claude Code)

This REPLACES PROMPT_PRO_3D_UI.md. Redesign the whole frontend. Do NOT change backend code, API routes, response shapes or the SSE logic in `api.js`.

## Reference (read these first)
- `design-reference/ui2.html` is the approved visual target (open it in a browser, toggle `document.documentElement.dataset.theme` between `dark` and `light`). Copy its tokens, spacing, layout and the `render()` code-city algorithm. Screenshots: `design-reference/CodeGuardian_UI_v2_dark.png` and `_light.png`.
- Inspiration: SonarQube (clear information hierarchy, Quality Gate with failed conditions, A-E rating circles, tab navigation, black mono uppercase buttons, light theme) and CodeRabbit Secure (near-black warm surfaces, tinted top glow, mono uppercase labels, posture heat-map, layered severity area chart, donut, dense dashboard). Take the ideas, not the brand: no orange brand colour, no logos, no copy.

## NO PURPLE. Hard rule
The current app uses a violet/teal theme and the owner finds it unprofessional. Remove ALL purple, violet, indigo and blue-violet colours and gradients: no `violet`, `purple`, `indigo` Tailwind classes, no hex values like `#7c3aed`, `#8b5cf6`, `#6366f1`, `#4f46e5`, `#a78bfa`, `#4C5CFF`. Delete the old `theme.css` variables entirely and replace them with the palette below. Backgrounds are neutral graphite (dark) or cool grey/white (light). After the work run `grep -rniE "violet|purple|indigo|7c3aed|8b5cf6|6366f1|4f46e5|a78bfa|aura" frontend/src frontend/index.html` and fix every hit; the grep must return nothing. Also delete the old "V17 AURA" badge and any leftover old components.

## Step 0
- Read `frontend/src` (router, shell, pages, `theme.css`, Tailwind config), `package.json`, `vite.config`.
- Kill stale servers first: `for p in 5173 8000; do lsof -ti tcp:$p | xargs kill -9 2>/dev/null; done`

## Design system (put in `theme.css` as CSS variables, both themes complete)
Dark (default): bg `#0E0F11`, rail `#0B0C0E`, panel `#16181B`, raised `#1E2124`, hairline `rgba(236,238,240,.085)`, text `#ECEEF0`, muted `#8A9099`. No glow, no gradient backgrounds.
Light: bg `#F3F4F6`, panel `#FFFFFF`, text `#0F1115`, muted `#5B6270`, hairline `rgba(15,17,21,.09)`.
Accent (interactive only: active tab, links, focus ring, logo): teal `#25B5C8` dark, `#0A7C8C` light. Primary button: inverted (light on dark, black on light), 4px radius, mono 11.5px uppercase, 0.8px letter spacing.
Severity (semantic only): critical `#F0495A`/`#D8323F`, high `#F28A3A`/`#E0701C`, medium `#E8B93A`/`#C9970F`, low `#5B9BFF`/`#2F7CE0`, ok `#2FBF71`/`#1E9E5A`.
Fonts: Geist (UI) and JetBrains Mono (labels, numbers, rule IDs, paths), via `@fontsource-variable/*`, no CDN. `tabular-nums` on every metric.
Shape: 6px controls, 10px panels, 1px hairlines, no heavy shadows, no gradient text, no glassmorphism, no emoji, icons from `lucide-react` at 16-17px / 1.6 stroke.

## Layout (see ui2.html)
- 56px icon rail (logo, Overview, Code, Repositories, Security, History, Settings at bottom).
- 48px top bar: project name + branch chip, search (`⌘K`), engine status dot, primary button "Analyze code".
- 40px tab bar with underline on active: Overview, Issues (count), Security hotspots (count), Code, Measures, Activity, Rules (count). Wire to existing routes; add the missing ones as real pages or hide them, never dead links.
- 26px status bar: engine, model version, rules, last scan time, branch, commit.

## Overview page, top to bottom
1. **Quality Gate banner** (Sonar style): big Passed/Failed chip, then one card per condition with value and requirement (failed ones red-tinted), meta on the right (time, commit, rule count, model version).
2. **6 metric tiles**: Security, Reliability, Maintainability, Hotspots reviewed, Bug risk (ML, from the XGBoost output), Duplications. Each has a big number and an A-E rating circle (soft tinted circle with 1.5px border). Ratings come from existing backend values; if a value does not exist, drop the tile, never invent it.
3. **Code City** (the 3D element): isometric SVG city, one block per scanned file, height = issue count (or LOC if no issues), colour = worst severity, clean files neutral slate. Port the `render()` projection and face-shading code from `ui2.html` into a React component `CodeCity.jsx`. Hover a block: highlight and tooltip with path, counts and bug probability; click: filter the Issues table to that file. Right side panel "Hotspot files" with stacked severity bars. Upgrade path (optional): swap to react-three-fiber with `OrbitControls` limited to ±25 degrees, lazy-loaded, but the SVG version must ship first and stay as the WebGL/reduced-motion fallback.
4. **Findings over time**: layered area chart (critical/high/medium with vertical gradients) plus severity donut with counts. Use the real scan history from the backend; with fewer than 2 scans show an honest empty state.
5. **Issues table**: severity dot, rule ID (mono), message, `path:line` (accent, clickable, opens the code view at that line), type tag (Vulnerability / Bug / Smell / Hotspot), confidence. Sticky header, row hover, selected row tint, `J/K` navigation, `Enter` opens, `?` shows shortcuts.

## Other pages
Restyle with the same components: Analyze (editor left, results right, severity-grouped findings with inline fix suggestion and diff view), Repositories (GitHub scan progress as a stepped timeline, per-module posture heat-strip of small squares coloured by severity), Issue detail (code excerpt with line numbers, highlighted line, why it matters, fix suggestion), History, Rules (searchable table, 44 rules with enabled toggle), Settings. Build shared components in `src/components/ui/`: Button, Card, Tab, Badge, RatingCircle, SeverityDot, Table, Tooltip, EmptyState, Skeleton, Kbd, CommandPalette.

## Rules
- No fake or placeholder numbers anywhere; real data or an honest empty state.
- Both themes must be complete; toggle persists in localStorage and follows system on first load.
- Motion: 120-180ms hover/press, respect `prefers-reduced-motion`. Skeleton loaders instead of page spinners. Proper `RATE_LIMIT` and offline states.
- Keep keyboard focus rings visible and contrast at WCAG AA.
- Add only these dependencies: `@fontsource-variable/geist`, `@fontsource-variable/jetbrains-mono`, `lucide-react`, plus charting only if one is not already installed (prefer hand-written SVG). Tell me what you added.

## Verify before saying done
1. `cd frontend && npm run build` passes.
2. `cd backend && python -m pytest -q` still passes.
3. Hard-refresh the browser (Cmd+Shift+R) and confirm the title bar/tab and page show the new UI. Start both servers, run the "Vulnerable Python" sample scan, then screenshot Overview, Analyze, Issue detail, Repositories and Rules in dark and light with Playwright into `frontend/screenshots/`. Compare Overview against `design-reference/CodeGuardian_UI_v2_dark.png` and fix visible differences.
4. No console errors. Report files changed, packages added, bundle size, and known gaps.
