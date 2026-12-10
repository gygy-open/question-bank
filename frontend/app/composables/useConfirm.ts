// App-wide confirmation dialog (rendered once by GlobalConfirmDialog in app.vue).
// Replaces window.confirm(); usable from components and composables alike.
// Vue imports are explicit so the module works outside component setup.
import { reactive } from 'vue'

export interface ConfirmOptions {
  title: string
  description?: string
  /** Name the consequence, e.g. "永久删除 12 道题"; defaults to a generic confirm label. */
  confirmLabel?: string
  destructive?: boolean
}

export const confirmState = reactive({ open: false, options: { title: '' } as ConfirmOptions })
let resolver: ((ok: boolean) => void) | null = null

export function settleConfirm(ok: boolean) {
  const r = resolver
  resolver = null
  confirmState.open = false
  r?.(ok)
}

export function confirmAction(options: ConfirmOptions): Promise<boolean> {
  resolver?.(false)
  confirmState.options = options
  confirmState.open = true
  return new Promise((resolve) => { resolver = resolve })
}

export const useConfirm = () => confirmAction
