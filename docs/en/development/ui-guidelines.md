# UI Guidelines

This page describes the design principles and conventions of the frontend. Check it before adding or changing a page. Technical conventions (SPA, API calls, i18n) are in [Frontend Conventions](./frontend).

## Principles

The interface follows the spirit of Apple's Human Interface Guidelines and serves the teacher's core workflow:

1. **Capture**: import documents / images / text, or create questions by hand.
2. **Review**: review, de-duplicate and correct in the import queue, then add to the bank.
3. **Manage and find**: locate questions by knowledge point, tag or question type.
4. **Compose**: lay out, score and number a paper.
5. **Export**: produce a paper ready to use.

This leads to a few rules of thumb:

- **One step to the next step**: review done → see the imported questions; questions selected → add to a composition; finalized → download. Never send users back to the sidebar to find the next entry point.
- **Content first, controls recede**: keep decoration, shadows and colored blocks to a minimum; color only signals "interactive" and "status".
- **One expression per thing**: one kind of control per navigation level; never show the same information twice (the current subject is expressed only by the global selector).
- **Reassurance**: actions can be undone, work autosaves, AI results are reviewable; errors say what happened, whether data is safe, and what to do next.
- **Delight never costs efficiency**: no blocking, no extra clicks; celebrations and greetings can be turned off and are rate-limited.
- **Design for newcomers**: shortcuts and context menus are accelerators for experienced users, never the only way to reach a feature; everything needs a visible, clickable path.

## Page Templates

Every page belongs to one of four templates. Do not invent new layouts.

| Template | Structure | Pages |
|----------|-----------|-------|
| **A Collection** | Toolbar → common filters (search field + pills) → filter chips → list or grid → floating selection bar when items are selected → optional Inspector on the right | Questions, materials, media |
| **B Split view** | Narrow list or tree + wide detail; pushes level by level on narrow screens | Import queue, knowledge points, tags, composition folders; settings use "category / content" columns |
| **C Document** | Full-width canvas, sidebar collapses on entry; toolbar with back / breadcrumb, save status and at most one primary action; configuration in the Inspector, history in a Sheet | Composition editor, material editor, question editor (`/questions/new`, `/questions/[id]`) |
| **D Focus** | `empty` layout, one centered task, no global navigation | Sign-in, sign-up, setup, onboarding |

- Template C pages use `definePageMeta({ documentLayout: true })` so the sidebar collapses.
- Template C composition pages use a paper canvas: a white sheet about A4 wide on a gray desk (hairline border, no shadow), matching the export WYSIWYG; page breaks show as a gap between sheets; the format bar sticks under the page toolbar, with a split button for inserting (**Insert Question** + ▾); clicking the desk outside the sheet still places the caret. Metadata that isn't printed (name, description) stays off the sheet: rename in place from the toolbar title (`PageHeader` `titleEditable`), the rest goes in the Inspector's **Document** segment.
- In template C the save status is gray in normal use (Saving / Edited / Saved) and only turns into a warning when a save really failed. Actions that need saved content (Finalize, Sync) save pending edits first and then run — don't disable the button and make the user wait.
- Template C notices sit above the canvas, one per concern (e.g. "Question Bank content has been updated" covers both questions and material questions), ordered conflict → AI changes → source updates, all in the same style. History goes into one Sheet with segments (e.g. Versions | Activity). Never surface internal revision numbers (`r12`).
- Questions cannot be reduced to "title + summary", so the question bank uses a wide list (template A) with properties in the Inspector, not three columns.

## Shell and Navigation

- **Sidebar**: destinations are defined in `lib/appNav.ts`, each appearing exactly once; do not add in-page tabs pointing to sibling pages. The command palette (⌘K) reads the same definition.
- **Toolbar**: every page starts with `PageHeader` (`title`, `description`, `breadcrumbs`; `#actions` for page actions, `#leading` for status next to the title). At most one primary action uses the default button; the rest use `outline` / `ghost` or go into a "More" menu. When "New" has several kinds, use a split button (`ButtonGroup`): the main part runs the most common kind directly and the ▾ opens the others, so users never have to open a menu first every time.
- **Subject**: the current subject is expressed only by the global selector at the top of the sidebar. Pages do not show the subject name or add subject tabs; switching subject clears subject-specific filters with a notice.
- **Inspector and AI assistant are different layers**: the Inspector belongs to the page — a column to the right of the content, below the page toolbar (the toolbar spans content and Inspector; only global surfaces — sidebar, AI assistant — run the full window height; the window itself doesn't scroll — content and Inspector each scroll on their own, with the scrollbar next to what it scrolls; scrollbars are thin and quiet, and panes — content, Inspector, sidebar, AI — use `qb-scroll` so the thumb only shows while the pointer is over them) (pages provide it with `<Inspector>`; always shown on wide screens, with a hint when nothing is selected; a slide-in panel on narrow screens). Do not put an Inspector toggle in the toolbar; hiding/showing is <kbd>⌥⌘I</kbd> only. The AI assistant is global, docked at the window's right edge, opened from the toolbar AI button or <kbd>⌘J</kbd>. Never present them as segments of one pane; when both don't fit, the layout temporarily folds the Inspector away while AI is open and restores it afterwards (`useRightPane`).
- **Settings**: sections are registered in `lib/settingsSections.ts`, grouped as Personal / Subject / System, with visibility decided by `usePermissions()`; section content uses `SettingsGroup` + `SettingsRow`.

## Interaction Patterns

- **Filtering**: frequent conditions stay visible (`SearchField` + `FilterPill`), rare ones go into the Filter popover; active conditions show as removable chips in `FilterBar`. Filter state is synced to the URL.
- **Batch actions**: selecting items brings up `SelectionBar` at the bottom; do not insert a button row above the list.
- **List rows**: content first; metadata is one line of secondary text (`type · difficulty bars · status · …`), not a row of badges. The trailing edge carries one or two quiet marks (difficulty bars, status shape), never a full column of properties. No button rows inside a row: actions live in a **⋯** menu shown on hover / focus / selection and an identical right-click menu (one action list, with shortcuts shown); only state that must be seen at a glance (in basket, **Approve** for pending items) stays visible. Checked items get the tinted `bg-selection` fill; the focused (clicked) item gets a neutral gray fill plus a tinted leading bar — never the same treatment. The stem is content: list rows show it in full and the Inspector does not repeat it. Only rare stems taller than most of a screen (about 14 lines, at most 60vh) are cut, with a fade and a "Show all" link right below that expands / collapses in place. Images in rows scale down to fit (never cropped). Details (answer, explanation, audit info) go in the Inspector's **Content** segment or the <kbd>Space</kbd> Quick Look, not expanded inside the list. Questions are always rendered with `QuestionSummary` / `QuestionDetails`.
- **List keyboard**: ↑↓ move focus, ⇧↑↓ / ⇧-click extend the selection, ⌘-click toggles one item, ⌘A selects the page, Esc clears the selection, ↩ / double-click opens, Space Quick Look, ⌫ deletes (undoable). Map keys with `matchListKey()` and only react when `isListKeyTarget()` is true (focus on the page or the row itself, never in fields, menus or editors).
- **Properties vs. content**: properties such as difficulty, status, knowledge points and tags are edited in place in the Inspector and saved immediately; rich text such as the stem is edited on a full page. Do not host editors in large dialogs, and never open a dialog from a dialog (confirmations excepted). Question editing always uses `QuestionEditor`: new / derived / edit are full pages, and import review embeds it in the review pane.
- **Blocks in documents**: question, material-question and answer-key blocks in a document editor follow the list-row rules. Block properties (option layout, field visibility, scope…) are not on the block: selecting a block switches the Inspector to its **Selection** segment (with nothing selected it shows the **Document** segment for document-wide settings), and **Show Properties** in the menu brings the Inspector up. Actions (edit, sync, open in the bank, delete…) live only in the **⋯** shown on hover / selection and an identical right-click menu (`BlockMenu`); status (updated in the bank, deleted, edited in this composition) is a persistent quiet glyph. Starting a new line between blocks is direct manipulation: click the gap between two blocks for a horizontal caret and type, press ↩ / ⇧↩ on a selected block, or use **Insert Paragraph Below / Above** in its menu; the end of the document always keeps a writing spot (not saved as content). No floating toolbars, hover insert lines / "+" buttons or badge rows; with nested blocks (sub-questions in a material question) only the innermost one reacts to hover and selection.
- **Deleting**: delete immediately and offer undo with `undoToast()`; only irreversible actions ask first, using `confirmAction()` (never `window.confirm`) with a button that names the consequence.
- **Modality**: destructive confirmation → compact confirm dialog; short creation tasks → centered `Dialog`; auxiliary properties and history → Inspector or `Sheet`.
- **Slash menu**: with nothing typed it lists every command, grouped (e.g. Paper / Text / Insert) in a two-column icon + label grid that fits on screen with fixed positions; arrow keys move within the grid. Typing filters in place to a single ranked column (aliases include pinyin and its initials). Items with a Markdown shortcut show it faintly on the right (e.g. `##`); no match offers a next step (e.g. search the Question Bank). Never icons alone. Ranking and grid movement live in `lib/slashMenu.ts`.
- **Shortcuts**: global shortcuts live in `lib/shortcuts.ts`; a page's "New" is registered with `useNewShortcut()`. Hints follow the platform (`modKey()` / `altModKey()`). Editable areas take precedence; never claim editor shortcuts such as ⌘B or ⌘I.

## Visual Style

- **Color**: use semantic tokens only, never palette colors (`text-blue-500`) or RGB values.
  - Accent and selection: `text-tint`, `bg-tint-soft text-tint-soft-foreground`; primary buttons use `primary`.
  - Status: `success` / `warning` / `info` / `destructive`, with `*-soft` + `*-soft-foreground` for tinted backgrounds.
  - Secondary text: `text-muted-foreground`; dividers: `border-border` / `border-border-muted`.
- **Status needs a shape**: use `StatusGlyph` (todo / progress / done / attention / failed) and `DifficultyBars` for difficulty; never rely on color alone.
- **Type**: use the text styles `text-large-title`, `text-title`, `text-headline`, `text-body`, `text-callout`, `text-footnote`, `text-caption`; `text-reading` for long reading text and `font-id` for IDs.
- **Shape**: buttons are capsules by default; full-width buttons use `shape="rect"`. Cards and groups use `rounded-xl`, dialogs `rounded-2xl`; lists do not use shadowed cards; floating surfaces use `shadow-float`.
- **Badges**: use the `tint` / `success` / `warning` / `info` / `danger` variants of `Badge`.
- **Loading**: use `Spinner`; `Skeleton` for first loads.

## Accessibility

- Icon-only buttons need an `aria-label` (it may match the `title` or Tooltip text).
- Hit targets are at least 28px: use `icon-sm` (32px) or `size-7` for icon buttons; do not use `icon-xs` as a standalone button.
- Focus rings must stay visible (`focus-visible:ring-ring`); do not remove outlines.
- New semantic colors must reach 4.5:1 contrast in light and dark mode; `lib/__tests__/colorContrast.test.ts` checks the main token pairs.
- Below 1024px, the sidebar, Inspector and AI panel open as drawers.

## Copy and Delight

- **Empty states** explain what can be done and offer a button, rather than a bare "No data".
- **Errors** never blame the user: say what happened, whether data is safe, and what to do next.
- **Key moments** (first import, recognition finished, finalizing, milestones, successful undo) use `useMoments()` for feedback with a next step; repeated actions only celebrate the first time or at milestones.
- **Reduce prompts and motion**: animations, greetings and celebrations respect `useReduceEffects()` and the system's `prefers-reduced-motion`.
- All copy goes through i18n; see [Frontend Conventions · Internationalization](./frontend#internationalization).
