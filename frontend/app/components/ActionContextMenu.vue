<script setup lang="ts">
// 给一行内容加上右键菜单，内容与行尾的 ActionMenu 相同。默认插槽必须是单个元素（作为触发区）。
import { ContextMenu, ContextMenuContent, ContextMenuItem, ContextMenuSeparator, ContextMenuTrigger } from '@/components/ui/context-menu'
import { useActionMenu, type MenuAction } from '@/composables/useActionMenu'

defineProps<{
  actions: MenuAction[]
  /** 行内正在编辑时停用，让输入框保留浏览器自带的右键菜单（复制 / 粘贴）。 */
  disabled?: boolean
}>()

const { runAction, onCloseAutoFocus } = useActionMenu()
</script>

<template>
  <ContextMenu>
    <ContextMenuTrigger as-child :disabled="disabled || !actions.length">
      <slot />
    </ContextMenuTrigger>
    <ContextMenuContent @close-auto-focus="onCloseAutoFocus">
      <template v-for="action in actions" :key="action.key">
        <ContextMenuSeparator v-if="action.separatorBefore" />
        <ContextMenuItem :variant="action.destructive ? 'destructive' : 'default'" :disabled="action.disabled" @select="runAction(action)">
          <component :is="action.icon" v-if="action.icon" />{{ action.label }}
        </ContextMenuItem>
      </template>
    </ContextMenuContent>
  </ContextMenu>
</template>
