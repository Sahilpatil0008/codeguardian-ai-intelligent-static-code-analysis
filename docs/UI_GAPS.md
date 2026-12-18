# UI Gap Audit (Phase 2b)

Every page opened live in Chromium (dark + light), after seeding real data
(ran the "Vulnerable Python" sample through Analyze, so Overview/Issues/
Hotspots/Measures/Activity all have real findings; `/repository/19` is a
real stored scan of `karpathy/micrograd`; a fresh live scan of the same repo
was also run to see the non-stored path). Screenshots are full-content
(not viewport-cropped - see methodology note below) in
`docs/screenshots/v2/phase2b/audit/`.

This is a harsh pass. A component existing is not the bar - "does this
look and behave like a finished product a first-time viewer would trust"
is the bar.

## Methodology bug found during this audit

AppShell's content scrolls inside `<main class="...overflow-y-auto">`, a
flex child, not the document body. Playwright's `fullPage: true` measures
`document.scrollHeight`, which stays pinned at the viewport height when the
*document* doesn't scroll - only the nested `<main>` does. Every "fullPage"
screenshot taken in Phase 2 (`docs/screenshots/v2/phase2/*.png`) was
silently truncated to the 900-1400px viewport used at capture time -
Overview's real content height is 2363px; the delivered Phase 2 screenshot
is 1400px. Nothing below the fold in those screenshots was ever actually
reviewed. Fixed for this phase by resizing the viewport to the real
`scrollHeight` of `main.overflow-y-auto` before each shot (see
`scripts/capture_phase2b.mjs`). The Phase 2b screenshots are the first
screenshots in this project that show complete pages.

## Logo

**Missing everywhere, exactly as reported.** The top bar shows the text
"CodeGuardian AI" with **no mark at all** - Phase 2's rewrite dropped the
old (gradient, since-deleted) shield SVG and never replaced it with
anything. The icon rail's home link uses a generic `lucide-react`
`ShieldHalf` icon, not a designed mark. The favicon is a leftover shield
path recolored teal in Phase 2 but was never designed as a real brand mark
(no bracket/code motif, asymmetric, doesn't match the rail icon or
anything else). Empty states use whatever icon the page passes in
(`ShieldCheck`, `Building2`, ...), never the brand mark. **Net result:
there is no consistent, designed logo anywhere in the product.**

## Overview (`/`)

Screenshot: `overview_dark.png` / `overview_light.png`

- Quality Gate banner: done, matches spec.
- 6 metric tiles: done, matches spec (ratings + derived ratings + honest
  plain count for Lines analysed).
- **Code City**: renders, but is visually weak - a small cluster of blocks
  floating in the center of a ~560px-tall empty panel with no scale
  reference, no persistent legend (severity colour key is only in a
  one-line subtitle, not shown as swatches), and hover is the only way to
  see a function's name (nothing is labelled by default). Reads as "a
  decoration," not an instrument you'd actually use to find a risky file.
- **Findings over time**: the area chart has **no legend** - three stacked
  colours with no key telling you which is critical/high/medium. The
  donut next to it does show a legend; the inconsistency is itself a gap.
- **Riskiest functions** and **Issues** (bottom): real data, but neither is
  the shared sortable/paginated table required by this phase - Riskiest
  functions is a plain unsortable `<table>`, Issues is a div/button list
  with no column headers, no sticky header, no pagination (fine at 8 rows,
  will not be fine at 80).
- No loading skeleton verified live (only the `loading` branch's generic
  bars - acceptable, not tested in detail this pass).

## Analyze (`/analyze`)

Screenshot: `analyze_dark.png` / `analyze_light.png`

- Editor + AI review + quality bars + findings list + ML hotspots table +
  code metrics: all present and functionally rich - the best-covered page
  in the product.
- **Findings are a flat list, not severity-grouped** despite
  SPEC_UI_V2 explicitly asking for "severity-grouped findings" on this
  page - no "Critical (2)" / "High (3)" section headers.
- No inline diff view before applying a fix - "Generate Fix" presumably
  opens a drawer (not captured this pass, carried over from Phase 2 as a
  known-weak area, see `docs/screenshots/v2/phase2/issue_detail_*.png`
  which is the *Explain* panel, not a diff).
- "ML Hotspots" table: plain, unsortable, no sticky header.

## Issues (`/issues`)

Screenshot: `issues_dark.png` / `issues_light.png`

- Good: facet filters (severity/type/rule/CWE/file/language), sort/group
  dropdowns, a real detail pane with tabs (Why/Where/How to fix/Activity).
- **Not a table**: rows are buttons in a list, no column headers, no
  sticky header, severity shown as an outlined icon rather than a flat
  colour dot, no pagination (will be unusable at repo scale).
- "EXPLAIN 8" bulk button and "Auto-Fix All" exist - good, these are real
  wired actions, not placeholders.

## Security hotspots (`/hotspots`)

Screenshot: `hotspots_dark.png` / `hotspots_light.png`

- Functionally fine small table, but: column headers are not clickable/
  sortable, no sticky header, no row hover state confirmed, no severity
  dot (badge pills only). At 5 rows this looks fine; at repo scale
  (dozens of functions) it will not.

## Code Quality / Measures (`/quality`)

Screenshot: `quality_dark.png` / `quality_light.png`

**The weakest page in the product.** One card (5 dimension bars + formula)
and then **~800px of empty graphite background** below it. No trend over
time, no per-dimension breakdown beyond the single bar, nothing else on
the page at all. This is exactly the kind of "many elements missing" the
report calls out - a first-time viewer landing here would assume the page
is broken or unfinished.

## Repository (`/repository`, empty state)

Screenshot: `repository_dark.png` / `repository_light.png`

**The second-weakest page**, and the one the user specifically called
"bad." The empty state is a URL input + two placeholder/example chips on
the left, and a static paragraph of marketing copy on the right - that's
it. Despite the backend already storing real repository scan history
(`/api/repository/history`, confirmed via `curl` - this exact session has
a real stored scan of `karpathy/micrograd`), **the empty state shows
nothing from it** - no "recent scans" list, no way to reopen a past scan
without already knowing its numeric id and typing `/repository/<id>` by
hand. Massive dead space below the fold on a 1440x1000 viewport (content
stops around y=440).

## Repository (live scan result, same route after scanning)

Screenshot: `repository_live_dark.png` (captured separately, see
`scripts/capture_phase2b.mjs`)

Materially better than the empty state: real header (branch, commit,
stars, files analysed), Quality Gate, 3 rating tiles, language breakdown,
risky files table, secrets/dependency panels, and a Repository Explorer
(file tree + source viewer placeholder) further down. This is the
"good" version of the page - the gap is that **this richness is invisible
until a scan completes**, and the empty state gives no preview/teaser of
it and no path to a past scan.

## Repository detail (`/repository/19`, a saved scan)

Screenshot: `repository_detail_dark.png` / `_light.png`

Actually solid: header, Quality Gate, ratings, language breakdown, risky
files table (with working sort arrows), and a real Repository Explorer
with a classified file tree (CONFIG/ASSET/DOC/CODE/OTHER badges, finding
counts) and a source-viewer empty state ("Select a file..."). Weakest
points: the risky-files and language tables are not the shared table
component, and nothing here hints that Generate Fix / Apply / Reject
exist for repo files (they're Phase 3 - per this phase's instructions,
any control that depends on Phase 3 must appear, disabled, with a tooltip
naming what it needs. Currently those controls do not appear at all for
repo files, which reads as "Analyze never built this" rather than "coming
in a later phase").

## History / Activity (`/history`)

Screenshot: `history_dark.png` / `_light.png`

**No pagination whatsoever.** This session alone produced a table that is
**4337px tall** - every scan and every fix attempt ever recorded, in one
unbroken list, with the column header scrolling away after the first
screen. Filters (search/risk/language) exist but there is no page size
control and no "load more." This is the single clearest violation of
"pagination or virtualisation" in the whole app.

## Rules (`/rules`)

Screenshot: `rules_dark.png` / `_light.png`

Real generated data (48 distinct rules / 53 registered checks, matches
the status bar), filters work, but: **no enabled/disabled toggle**, which
SPEC_UI_V2 explicitly asks for ("44 rules with enabled toggle"); no
sortable columns; no sticky header; 53 rows with no pagination (currently
tolerable, won't be once C++/TS rules grow).

## Models (`/models`)

Screenshot: `models_dark.png` / `_light.png`

The richest, most honest page in the product already - training data,
real test metrics, confusion matrices, feature importance, per-language
model comparison, all real numbers. Only gap: the "Test metrics" and
"Model comparison" tables are plain, not the shared sortable table
component (low priority - these are tiny, static tables where sorting
adds little, but the instruction was "every list," so flagged for
consistency).

## Settings (`/settings`)

Screenshot: `settings_dark.png` / `_light.png`

Fine. No tables, nothing missing against spec. Lowest priority to touch.

## Priority ranking for the fix pass (first-time-viewer order)

1. Logo (affects every single page at once).
2. Repository empty state (worst page, explicitly called out).
3. Measures/Quality page (second emptiest page).
4. Shared `Table` component, then apply to: History (pagination is
   actively broken), Rules (missing enabled toggle + table), Issues,
   Hotspots, Overview's two lists, Models' two small tables.
5. Overview Code City legend/sizing, Findings-over-time legend.
6. Analyze: severity-grouped findings.
7. Repository: disabled-with-tooltip placeholders for Generate Fix/Apply/
   Reject on repo files (Phase 3 dependency, must not be a dead/missing
   control).

## Before / after (Phase 2b fixes)

Screenshots: "before" in `docs/screenshots/v2/phase2b/audit/`, "after" in
`docs/screenshots/v2/phase2b/` (same filenames, both height-aware - see the
methodology note above).

| Gap | Before | After |
|---|---|---|
| Logo | None anywhere - text only, generic lucide icon in the rail | New `Logo.jsx` (shield + `</>` cut-out, teal/graphite only) in the rail, top bar, Overview empty state and favicon |
| Overview: Code City | Small, floating, no legend, hover-only labels | Centered to content size (not stretched full-width), persistent severity legend, always-on labels for ≤10 functions |
| Overview: Findings over time | No legend - 3 unlabelled colours | Recharts `<Legend>` added (Critical/High/Medium), matches the donut's legend convention |
| Overview: Riskiest functions, Issues list | Plain unsortable table / button list, no headers | Both on the new `DataTable`: sortable columns, pagination, keyboard nav |
| Analyze: findings list | Flat list, no severity sections | Grouped under "CRITICAL (2)" / "HIGH (3)" / "MEDIUM (3)" sticky section headers |
| Analyze/Hotspots: ML Hotspots table | Plain `<table>`, unsortable | `DataTable`: sortable columns, same probability bar visual |
| Issues page | Row list, icon not a dot, no rule-disable | `SeverityDot` swapped in; rows now honour a real per-rule "disabled" toggle set on the Rules page (hides matching findings here and in Overview, never touches what the engine detects) |
| Rules page | Plain table, no enabled toggle, no sort/pagination | `DataTable` with sortable columns, pagination, and a real "Enabled" checkbox column wired to a persisted local filter |
| History page | **No pagination - 4337px tall, every row ever recorded** | Paginated, 25 rows/page, same filters |
| Repository (empty state) | URL input + static marketing paragraph, huge dead space, no path to past scans | Real "Recent scans" list (local-only, honestly labelled), clickable to reopen a saved scan or refill the URL |
| Repository Explorer | No fix-workflow affordance for repo files | Disabled "Generate Fix" button with a tooltip naming the Phase 3 dependency - never a silent no-op |
| Measures (Quality) page | One card, ~800px of empty background below it | Added a real "Overall risk" card (surfaces `report.risk.reasons`, real backend data that was already computed but never shown anywhere), a measures-over-time trend chart, and the Code Metrics grid |
| Models, Repository risky-files | Plain tables | Converted to `DataTable` (sortable, paginated where it matters) |

Deliberately **not** changed: Models' two small (2-3 row) summary tables
stay plain Tailwind-styled tables - sorting/pagination chrome on a
fixed 2-row table adds nothing and was judged not worth the churn.
