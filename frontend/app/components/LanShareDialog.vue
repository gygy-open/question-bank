<script setup lang="ts">
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { SidebarMenuButton, SidebarMenuItem } from '@/components/ui/sidebar'
import { Wifi } from '@lucide/vue'
import LanShareInfo from '~/components/LanShareInfo.vue'

const { t } = useI18n()
const { info, sharing, refresh } = useLanShare()
const open = ref(false)
onMounted(refresh)
</script>

<template>
  <!-- Persistent status while sharing: the whole LAN can reach this instance. -->
  <SidebarMenuItem v-if="sharing && info">
    <SidebarMenuButton :tooltip="t('lanShare.tooltip')" @click="open = true">
      <Wifi />
      <span class="flex-1">{{ t('lanShare.menu') }}</span>
      <span class="relative flex size-2 shrink-0" aria-hidden="true">
        <span class="absolute inset-0 animate-ping rounded-full bg-success opacity-60" />
        <span class="relative size-2 rounded-full bg-success" />
      </span>
    </SidebarMenuButton>

    <Dialog v-model:open="open">
      <DialogContent class="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{{ t('lanShare.title') }}</DialogTitle>
          <DialogDescription>{{ t('lanShare.description') }}</DialogDescription>
        </DialogHeader>
        <LanShareInfo :info="info" />
      </DialogContent>
    </Dialog>
  </SidebarMenuItem>
</template>
