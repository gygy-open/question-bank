<script setup lang="ts">
// 稿件块的统一外壳：内容 + 右上角安静的状态标记 + 悬浮/选中时出现的“⋯”，右键打开同一份操作。
// 根是 ContextMenu（无自身元素），class 等透传到触发区 div：块的内边距要放在这里，右键整块都有效。
// 操作只在菜单里，块上不放按钮组（docs/development/ui-guidelines.md「文档页里的块」）。
import { computed, ref } from 'vue'
import type { Component } from 'vue'
import { Ellipsis } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuSub,
  DropdownMenuShortcut, DropdownMenuSubContent, DropdownMenuSubTrigger, DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import {
  ContextMenu, ContextMenuContent, ContextMenuItem, ContextMenuSeparator, ContextMenuSub,
  ContextMenuShortcut, ContextMenuSubContent, ContextMenuSubTrigger, ContextMenuTrigger,
} from '@/components/ui/context-menu'

export interface BlockAction {
  key: string
  label: string
  icon?: Component
  /** 快捷键提示（只展示，按键由编辑器处理）。 */
  kbd?: string
  destructive?: boolean
  disabled?: boolean
  separatorBefore?: boolean
  run?: () => void
  /** 子菜单：打开时回调 onOpen 懒加载 children。 */
  children?: BlockAction[]
  loading?: boolean
  emptyLabel?: string
  onOpen?: () => void
}

defineOptions({ inheritAttrs: false })

const props = defineProps<{
  actions: BlockAction[]
  /** 块处于选中/聚焦，⋯ 常显。 */
  active?: boolean
}>()

const { t } = useI18n()
const dropdownOpen = ref(false)
const contextOpen = ref(false)
const menuOpen = computed(() => dropdownOpen.value || contextOpen.value)

// 只在指针位于“最内层”块上时显示 ⋯（材料题内的小题不让外层材料题的 ⋯ 一起出现）。
const rootRef = ref<HTMLElement | null>(null)
const hovered = ref(false)
function onPointerOver(event: PointerEvent) {
  hovered.value = (event.target as HTMLElement | null)?.closest('[data-block-menu]') === rootRef.value
}

function onSubOpen(action: BlockAction, open: boolean) {
  if (open) action.onOpen?.()
}
</script>

<template>
  <ContextMenu v-model:open="contextOpen">
    <ContextMenuTrigger as-child>
      <!-- stop：材料题内小题右键只打开小题自己的菜单，不再冒泡到外层材料题 -->
      <div ref="rootRef" data-block-menu class="relative" v-bind="$attrs" @contextmenu.stop @pointerover="onPointerOver" @pointerleave="hovered = false">
        <slot />
        <div class="absolute right-2 top-2 flex items-center gap-1">
          <slot name="marks" />
          <DropdownMenu v-if="actions.length" v-model:open="dropdownOpen">
            <DropdownMenuTrigger as-child>
              <Button
                variant="ghost" size="icon-sm"
                class="transition-opacity"
                :class="active || menuOpen || hovered ? 'opacity-100' : 'opacity-0 focus-visible:opacity-100'"
                :aria-label="t('common.moreActions')"
                :title="t('common.moreActions')"
              >
                <Ellipsis />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" class="w-52" data-rich-overlay>
              <template v-for="action in props.actions" :key="action.key">
                <DropdownMenuSeparator v-if="action.separatorBefore" />
                <DropdownMenuSub v-if="action.children" @update:open="onSubOpen(action, $event)">
                  <DropdownMenuSubTrigger :disabled="action.disabled">
                    <component :is="action.icon" v-if="action.icon" />{{ action.label }}
                  </DropdownMenuSubTrigger>
                  <DropdownMenuSubContent class="max-w-80">
                    <div v-if="action.loading" class="flex justify-center py-3"><Spinner class="size-4" /></div>
                    <p v-else-if="!action.children.length" class="px-2 py-2 text-footnote text-muted-foreground">{{ action.emptyLabel }}</p>
                    <DropdownMenuItem v-for="child in action.children" v-else :key="child.key" :disabled="child.disabled" @click="child.run?.()">
                      <span class="truncate">{{ child.label }}</span>
                    </DropdownMenuItem>
                  </DropdownMenuSubContent>
                </DropdownMenuSub>
                <DropdownMenuItem v-else :variant="action.destructive ? 'destructive' : 'default'" :disabled="action.disabled" @click="action.run?.()">
                  <component :is="action.icon" v-if="action.icon" />{{ action.label }}
                  <DropdownMenuShortcut v-if="action.kbd">{{ action.kbd }}</DropdownMenuShortcut>
                </DropdownMenuItem>
              </template>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>
    </ContextMenuTrigger>
    <ContextMenuContent v-if="actions.length" class="w-52" data-rich-overlay>
      <template v-for="action in props.actions" :key="action.key">
        <ContextMenuSeparator v-if="action.separatorBefore" />
        <ContextMenuSub v-if="action.children" @update:open="onSubOpen(action, $event)">
          <ContextMenuSubTrigger :disabled="action.disabled">
            <component :is="action.icon" v-if="action.icon" />{{ action.label }}
          </ContextMenuSubTrigger>
          <ContextMenuSubContent class="max-w-80">
            <div v-if="action.loading" class="flex justify-center py-3"><Spinner class="size-4" /></div>
            <p v-else-if="!action.children.length" class="px-2 py-2 text-footnote text-muted-foreground">{{ action.emptyLabel }}</p>
            <ContextMenuItem v-for="child in action.children" v-else :key="child.key" :disabled="child.disabled" @select="child.run?.()">
              <span class="truncate">{{ child.label }}</span>
            </ContextMenuItem>
          </ContextMenuSubContent>
        </ContextMenuSub>
        <ContextMenuItem v-else :variant="action.destructive ? 'destructive' : 'default'" :disabled="action.disabled" @select="action.run?.()">
          <component :is="action.icon" v-if="action.icon" />{{ action.label }}
          <ContextMenuShortcut v-if="action.kbd">{{ action.kbd }}</ContextMenuShortcut>
        </ContextMenuItem>
      </template>
    </ContextMenuContent>
  </ContextMenu>
</template>
