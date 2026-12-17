---
name: 'Frontend UI Guidelines'
description: 'Page templates, navigation, Inspector vs. AI panel, filtering, semantic tokens, accessibility, and shortcuts for QuestionBank UI.'
applyTo: 'frontend/app/pages/**/*.vue, frontend/app/components/**/*.vue, frontend/app/layouts/**/*.vue'
---
# Frontend UI Guidelines

Read [ui-guidelines.md](../../docs/development/ui-guidelines.md) before adding or reshaping a page.

- **Page templates**: Every page follows one of four templates — **A Collection** (toolbar → filters → list → `SelectionBar` → optional `Inspector`), **B Split view** (list/tree + detail), **C Document** (full-width canvas, `definePageMeta({ documentLayout: true })`, ≤ 1 primary action), or **D Focus** (`empty` layout).
- **Toolbar & navigation**: Start pages with `PageHeader` (`title`, `breadcrumbs`, `#actions`, `#leading`) with at most one primary (`default`) button; use a `ButtonGroup` split button when "New" has multiple kinds. Register destinations only in [appNav.ts](../../frontend/app/lib/appNav.ts) — no in-page tabs to sibling pages.
- **Subject vs. cross-bank scope**: The subject ("题库") selector in the nav group header scopes only questions, materials, media, knowledge points, and tags; never repeat the subject name or add subject tabs in those pages. Compositions, imports, and dashboard are cross-bank (see [question-bank-and-composition-ownership.md](../../docs/specs/question-bank-and-composition-ownership.md)).
- **Inspector vs. AI panel**: `<Inspector>` is a page-owned column under the toolbar (`⌥⌘I`, sheet on narrow screens, no toolbar toggle); the AI assistant is a global panel (`⌘J`, `useRightPane` folds Inspector when needed). Never merge them into tabs. Quick property edits save immediately in `<Inspector>`; rich-text editing uses a full page (`QuestionEditor`), not a large dialog; never nest dialogs (except confirmations).
- **Document blocks**: Blocks carry no inline toolbars — put selected block properties in the Inspector's "所选" segment ("文稿" = document settings), actions in `BlockMenu` (`⋯` + identical right-click menu), and status as persistent glyphs.
- **Filtering & actions**: Put frequent filters in `SearchField` + `FilterPill`, remaining filters in a Filter popover, active filters as `FilterBar` chips, and sync filter state to the URL. Delete immediately with `undoToast()`; confirm only irreversible actions via `confirmAction()` (never `window.confirm` / `alert`).
- **Tokens, type & accessibility**: Use semantic tokens (`tint`, `tint-soft`, `success`/`warning`/`info`/`destructive` + `-soft`, `muted-foreground`) — no palette classes (`text-blue-500`) or raw RGB; new tokens must pass [colorContrast.test.ts](../../frontend/app/lib/__tests__/colorContrast.test.ts). Status uses `StatusGlyph`/`DifficultyBars`, loading uses `Spinner`. Buttons are capsules (`shape="rect"` for full-width). Icon-only buttons require `aria-label` and ≥ 28px hit targets (`icon-sm` / `size-7`).
- **List rows & shortcuts**: Render questions with `QuestionSummary` / `QuestionDetails`; keep metadata to one secondary line and actions in `⋯` + right-click menus (`bg-selection` when checked). Register shortcuts in [shortcuts.ts](../../frontend/app/lib/shortcuts.ts), page "New" via `useNewShortcut()`, list keys via `matchListKey()` + `isListKeyTarget()`, and never hijack rich-editor keys.
- **Feedback & motion**: Empty states explain what to do and offer a CTA; errors avoid blaming and state data safety; key moments use `useMoments()` and respect `useReduceEffects()` / `prefers-reduced-motion`.
