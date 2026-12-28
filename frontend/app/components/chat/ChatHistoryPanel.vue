<script setup lang="ts">
import type { VNode } from 'vue'
import { Spinner } from '@/components/ui/spinner'
import { Plus, MessageSquare, Pencil, Trash2 } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { ScrollArea } from '@/components/ui/scroll-area'
import ActionMenu from '@/components/ActionMenu.vue'
import ActionContextMenu from '@/components/ActionContextMenu.vue'
import { useGlobalChat, type ChatSession } from '@/composables/useGlobalChat'
import type { MenuAction } from '@/composables/useActionMenu'

const { t } = useI18n()
const chat = useGlobalChat()

const selectSession = (id: string) => {
  chat.loadSession(id)
}

// 会话标题输入框是动态插入的，autofocus 属性不可靠，挂载后主动聚焦。
const focusOnMounted = (vnode: VNode) => (vnode.el as HTMLInputElement | null)?.focus()

// 「⋯」与右键菜单共用。标题输入框失焦即保存，所以重命名必须等菜单关闭后再开始。
const sessionActions = (session: ChatSession): MenuAction[] => [
  { key: 'rename', label: t('chat.history.rename'), icon: Pencil, afterClose: true, run: () => chat.startEditing(session) },
  { key: 'delete', label: t('common.delete'), icon: Trash2, destructive: true, separatorBefore: true, run: () => chat.deleteSession(session.id) },
]
</script>

<template>
  <div class="flex h-full flex-col">
    <div class="border-b p-2">
      <Button shape="rect" class="w-full justify-start gap-2" size="sm" @click="chat.createNewSession()">
        <Plus class="h-4 w-4" />
        {{ t('chat.newSession') }}
      </Button>
    </div>
    <ScrollArea class="min-h-0 flex-1">
      <div class="flex flex-col gap-1 p-2">
        <ActionContextMenu
          v-for="session in chat.sessions.value"
          :key="session.id"
          :actions="sessionActions(session)"
          :disabled="chat.editingSessionId.value === session.id"
        >
        <div
          :class="[
            'group flex cursor-pointer items-center gap-2 rounded-md p-2 text-sm transition-colors hover:bg-accent/50',
            chat.currentSessionId.value === session.id ? 'bg-accent text-accent-foreground' : 'text-muted-foreground',
          ]"
          @click="selectSession(session.id)"
        >
          <MessageSquare class="h-4 w-4 shrink-0" />

          <input
            v-if="chat.editingSessionId.value === session.id"
            v-model="chat.editTitle.value"
            class="h-6 w-full flex-1 rounded border border-input bg-background px-2 py-0.5 text-sm focus:outline-none focus:ring-1 focus:ring-ring"
            @vue:mounted="focusOnMounted"
            @click.stop
            @keydown.enter="chat.saveTitle()"
            @keydown.esc.stop="chat.cancelEditing()"
            @blur="chat.saveTitle()"
          />
          <span v-else class="flex-1 truncate">{{ session.title || t('chat.newSession') }}</span>

          <!-- 触屏用负外边距抵消放大的按钮，行高不变 -->
          <ActionMenu
            v-if="chat.editingSessionId.value !== session.id"
            :actions="sessionActions(session)"
            class="-my-1 [@media(hover:none)]:-my-2"
          />
        </div>
        </ActionContextMenu>

        <div v-if="chat.sessions.value.length === 0" class="py-8 text-center text-sm text-muted-foreground">
          {{ t('chat.history.empty') }}
        </div>

        <Button shape="rect"
          v-if="chat.hasMoreSessions.value"
          variant="ghost"
          size="sm"
          class="mt-2 w-full text-xs"
          :disabled="chat.isLoadingMoreSessions.value"
          @click="chat.fetchSessions(true)"
        >
          <Spinner v-if="chat.isLoadingMoreSessions.value" class="mr-2 h-3 w-3" />
          {{ chat.isLoadingMoreSessions.value ? t('common.loading') : t('common.loadMore') }}
        </Button>
      </div>
    </ScrollArea>
  </div>
</template>
