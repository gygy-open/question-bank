---
name: 'Frontend Vue & TypeScript'
description: 'Conventions for Nuxt 4 SPA, Vue 3 components, TypeScript, composables, and Vitest tests.'
applyTo: 'frontend/app/**/*.ts, frontend/app/**/*.vue, frontend/scripts/**/*.mts'
---
# Frontend Vue & TypeScript

- **SPA & KeepAlive**: `ssr: false` and `app.keepalive: true` are enabled in [nuxt.config.ts](../../frontend/nuxt.config.ts). Do not assume SSR or fresh component setup on every route visit; use `computed` for reactive derived values (including translated strings).
- **Vue style**: Use `<script setup lang="ts">`, prefer `ref` over `reactive`, and import via the `@/` alias (`app/` root).
- **API & forms**: Fetch via `useAPI` ([useAPI.ts](../../frontend/app/composables/useAPI.ts); auth headers are injected by [api.ts](../../frontend/app/plugins/api.ts)). Validate forms with `zod` and `vee-validate`.
- **Styling & icons**: Use Tailwind CSS v4 utility classes; avoid `<style scoped>` unless necessary. Use `@lucide/vue` for icons and [ui/](../../frontend/app/components/ui) Shadcn primitives.
- **Verification** (run from `frontend/`):
  - `pnpm typecheck` (`vue-tsc --noEmit -p .nuxt/tsconfig.app.json`)
  - `pnpm test` (`vitest run`, `happy-dom` environment; pass `-- <test-file>` for targeted runs)
  - `pnpm generate` to verify static SPA output for the desktop bundle
