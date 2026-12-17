---
name: 'Frontend i18n'
description: 'Use when adding or updating UI copy, locale files, date/number formatting, or i18n scripts in frontend/.'
applyTo: 'frontend/i18n/**/*, frontend/app/**/*.vue, frontend/app/**/*.ts'
---
# Frontend i18n (`@nuxtjs/i18n`, `no_prefix`)

- **Single source of truth**: `zh-CN` ([zh-CN.json](../../frontend/i18n/locales/zh-CN.json)) is the source of truth and fallback. **Only edit `zh-CN.json` by hand** — never edit `en-US.json` directly.
- **No hardcoded UI text**: Use `const { t } = useI18n()` / `$t(...)` in components (grouped by feature: `nav.*`, `auth.login.*`, etc.), `translate(key, params)` from `@/lib/locale` outside component setup, and `<i18n-t keypath="...">` with named slots for inline markup.
- **KeepAlive reactivity**: Never cache `t(...)` results in module scope or plain `const`; use `t()` in templates or inside `computed(() => ...)` (including zod schemas and option lists).
- **Formatting & syntax**:
  - Use `formatRelativeTime` (`@/lib/utils`) and `formatDateTime` / `formatDate` / `formatNumber` (`@/lib/locale`) instead of `toLocaleString()`.
  - Avoid vue-i18n plural pipes; phrase counts to read naturally for any number (e.g. `已选 {count} 个`).
  - Escape literal `@` and `|` in messages as `{'@'}` and `{'|'}`.
  - Never translate content language (API enum values, exported paper/question data, parser constants) — only UI display labels.
- **Translation workflow** (run from `frontend/`):
  1. Update `zh-CN.json` (or write parallel-batch keys to `i18n/.fragments/<batch>.json` and run `pnpm i18n:merge`), then run `pnpm i18n:sync` (updates `i18n/.translation-lock.json` and `i18n/.pending/<locale>.json`).
  2. Delegate pending translations to the `翻译` agent ([translator.agent.md](../agents/translator.agent.md)) per locale.
  3. Run `pnpm i18n:apply`, then `pnpm i18n:check` (also enforced by [i18n.test.ts](../../frontend/app/lib/__tests__/i18n.test.ts)).
