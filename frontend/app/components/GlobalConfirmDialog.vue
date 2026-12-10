<script setup lang="ts">
import {
  AlertDialog, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { confirmState, settleConfirm } from '@/composables/useConfirm'

const { t } = useI18n()
const open = computed({
  get: () => confirmState.open,
  set: (v: boolean) => { if (!v) settleConfirm(false) },
})
</script>

<template>
  <AlertDialog v-model:open="open">
    <AlertDialogContent>
      <AlertDialogHeader>
        <AlertDialogTitle>{{ confirmState.options.title }}</AlertDialogTitle>
        <AlertDialogDescription v-if="confirmState.options.description" class="whitespace-pre-line">
          {{ confirmState.options.description }}
        </AlertDialogDescription>
      </AlertDialogHeader>
      <AlertDialogFooter>
        <AlertDialogCancel @click="settleConfirm(false)">{{ t('common.cancel') }}</AlertDialogCancel>
        <Button :variant="confirmState.options.destructive ? 'destructive' : 'default'" @click="settleConfirm(true)">
          {{ confirmState.options.confirmLabel ?? t('common.confirm') }}
        </Button>
      </AlertDialogFooter>
    </AlertDialogContent>
  </AlertDialog>
</template>
