---
name: i18n-workflow
description: Add, update, sync, translate, and validate frontend UI copy in QuestionBank. Use whenever UI strings or locale files under frontend/ are added or changed.
---
# Frontend i18n Workflow

All commands run from `frontend/`. Never edit `frontend/i18n/locales/en-US.json` by hand.

1. **Update source strings**:
   - Add or update keys in [zh-CN.json](../../../frontend/i18n/locales/zh-CN.json) grouped by feature (`nav.*`, `auth.login.*`, etc.).
   - For parallel batch work, write new `zh-CN` keys to `frontend/i18n/.fragments/<batch>.json` and run `pnpm i18n:merge` first (aborts without writing on key conflicts).
   - In Vue/TS code, use `t()` / `$t()` inside templates or `computed(() => ...)` (required for `keepalive: true`), `translate()` from `@/lib/locale` outside component setup, and `<i18n-t>` for inline markup. Escape `@` and `|` as `{'@'}` and `{'|'}`.
2. **Sync locales**:
   ```bash
   pnpm i18n:sync
   ```
   This updates `frontend/i18n/.translation-lock.json` and writes missing/stale entries to `frontend/i18n/.pending/<locale>.json`.
3. **Translate pending entries**:
   - Delegate to the `翻译` agent ([translator.agent.md](../../agents/translator.agent.md)) per locale. It reads `i18n/.pending/<locale>.json` and `i18n/glossary.json` and writes `i18n/.pending/<locale>.out.json`.
4. **Apply & validate**:
   ```bash
   pnpm i18n:apply
   pnpm i18n:check
   ```
   - `pnpm i18n:apply` validates keys, `{placeholders}`, vue-i18n syntax, and leftover Chinese before merging.
   - Ensure `frontend/i18n/.translation-lock.json` is committed alongside locale changes.
   - Optionally run `pnpm test -- app/lib/__tests__/i18n.test.ts`.
