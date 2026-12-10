<script setup lang="ts">
import type { Editor } from '@tiptap/vue-3'
import type { Editor as CoreEditor } from '@tiptap/core'
import { BubbleMenu } from '@tiptap/vue-3/menus'
import { Button } from '@/components/ui/button'
import { getInlineFormatItems } from './inlineFormatItems'
import { getImageAlignFormatItems } from './imageAlignFormatItems'
import { getTableFormatItemGroups } from './tableFormatItems'
import RichEditorAlignMenu from './RichEditorAlignMenu.vue'

const props = defineProps<{ editor: Editor }>()
const { t } = useI18n()

const items = getInlineFormatItems(props.editor)
const imageAlignItems = getImageAlignFormatItems(props.editor)
const tableItemGroups = getTableFormatItemGroups(props.editor)

// 图片/表格选中时只展示对应操作按钮；question/questionDetails 等模块节点不展示气泡菜单。
const NO_BUBBLE_NODES = ['question', 'questionDetails']
function shouldShow({ editor, from, to }: { editor: CoreEditor; from: number; to: number }): boolean {
    if (editor.isActive('image')) {
        return true
    }
    if (editor.isActive('table')) {
        return true
    }
    if (from === to) {
        return false
    }
    if (NO_BUBBLE_NODES.some((name) => editor.isActive(name))) {
        return false
    }
    return true
}
</script>

<template>
    <BubbleMenu
        :editor="editor"
        :should-show="shouldShow"
        :options="{ placement: 'top', offset: 8 }"
    >
        <div
            class="flex items-center gap-0.5 rounded-xl border border-border/60 bg-popover/85 backdrop-blur-xl p-1 text-popover-foreground shadow-float"
        >
            <template v-if="editor.isActive('image')">
                <Button
                    v-for="item in imageAlignItems"
                    :key="item.labelKey"
                    type="button"
                    size="icon"
                    class="size-8"
                    :variant="item.isActive?.() ? 'secondary' : 'ghost'"
                    :title="t(item.labelKey)" :aria-label="t(item.labelKey)"
                    @click="item.action"
                >
                    <component :is="item.icon" class="size-4" />
                </Button>
            </template>
            <template v-else-if="editor.isActive('table')">
                <template v-for="(group, groupIndex) in tableItemGroups" :key="groupIndex">
                    <div v-if="groupIndex > 0" aria-hidden="true" class="mx-0.5 h-6 w-px shrink-0 bg-border" />
                    <Button
                        v-for="item in group"
                        :key="item.labelKey"
                        type="button"
                        size="icon"
                        class="size-8"
                        variant="ghost"
                        :disabled="item.disabled?.()"
                        :title="t(item.labelKey)" :aria-label="t(item.labelKey)"
                        @click="item.action"
                    >
                        <component :is="item.icon" class="size-4" />
                    </Button>
                </template>
            </template>
            <template v-else>
                <Button
                    v-for="item in items"
                    :key="item.labelKey"
                    type="button"
                    size="icon"
                    class="size-8"
                    :variant="item.isActive?.() ? 'secondary' : 'ghost'"
                    :title="t(item.labelKey)" :aria-label="t(item.labelKey)"
                    @click="item.action"
                >
                    <component :is="item.icon" class="size-4" />
                </Button>
                <RichEditorAlignMenu :editor="editor" />
            </template>
        </div>
    </BubbleMenu>
</template>

