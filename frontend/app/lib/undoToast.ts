import { toast } from 'vue-sonner'
import { translate } from '@/lib/locale'

/**
 * Report a reversible action with an "Undo" button instead of asking for confirmation first.
 * `undo` performs the reversal; success/failure feedback is shown here.
 */
export function undoToast(message: string, undo: () => Promise<unknown>, onRestored?: () => unknown) {
  toast.success(message, {
    duration: 8000,
    action: {
      label: translate('undo.undo'),
      onClick: async () => {
        try {
          await undo()
          toast.success(translate('undo.restored'))
          await onRestored?.()
        } catch {
          toast.error(translate('undo.failed'))
        }
      },
    },
  })
}
