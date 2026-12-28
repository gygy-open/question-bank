<script setup lang="ts">
// 列表行尾的「⋯」按钮及其菜单。所在行需要带 `group` 类：
// 鼠标设备上悬停该行、键盘聚焦或菜单打开时出现；触屏没有悬停，因此常显并放大点击区域。
// 右键菜单用 ActionContextMenu 包住整行，传入同一份 actions。
import { MoreHorizontal } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { useActionMenu, type MenuAction } from '@/composables/useActionMenu'

// 根是 DropdownMenu（无自身元素），class 等透传到按钮上。
defineOptions({ inheritAttrs: false })

defineProps<{
  actions: MenuAction[]
  /** 某个动作正在执行，用加载图标代替「⋯」。 */
  loading?: boolean
}>()

const { t } = useI18n()
const { runAction, onCloseAutoFocus } = useActionMenu()
</script>

<template>
  <DropdownMenu v-if="actions.length">
    <DropdownMenuTrigger as-child>
      <!-- stop：行本身可点击（选中 / 打开），点「⋯」不应触发行的点击 -->
      <Button
        variant="ghost"
        size="icon"
        class="size-7 text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100 focus-visible:opacity-100 data-[state=open]:opacity-100 [@media(hover:none)]:size-10 [@media(hover:none)]:opacity-100"
        :title="t('common.moreActions')"
        :aria-label="t('common.moreActions')"
        v-bind="$attrs"
        @click.stop
      >
        <Spinner v-if="loading" class="size-3.5" />
        <MoreHorizontal v-else class="size-3.5" />
      </Button>
    </DropdownMenuTrigger>
    <DropdownMenuContent align="end" @close-auto-focus="onCloseAutoFocus">
      <template v-for="action in actions" :key="action.key">
        <DropdownMenuSeparator v-if="action.separatorBefore" />
        <DropdownMenuItem :variant="action.destructive ? 'destructive' : 'default'" :disabled="action.disabled" @select="runAction(action)">
          <component :is="action.icon" v-if="action.icon" />{{ action.label }}
        </DropdownMenuItem>
      </template>
    </DropdownMenuContent>
  </DropdownMenu>
</template>
