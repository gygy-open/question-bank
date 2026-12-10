<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import type { SuggestionKeyDownProps } from '@tiptap/suggestion'
import type { SlashCommandItem } from './SlashCommand'

const props = defineProps<{
    items: SlashCommandItem[]
    command: (item: SlashCommandItem) => void
}>()

const { t } = useI18n()

const selectedIndex = ref(0)
const itemRefs = ref<HTMLButtonElement[]>([])

watch(
    () => props.items,
    () => {
        selectedIndex.value = 0
    },
)

// 键盘上下移动选中项时，让选中项滚动进可视区域
watch(selectedIndex, (index) => {
    nextTick(() => itemRefs.value[index]?.scrollIntoView({ block: 'nearest' }))
})

function selectItem(index: number) {
    const item = props.items[index]
    if (item) {
        props.command(item)
    }
}

function onKeyDown({ event }: SuggestionKeyDownProps): boolean {
    if (!props.items.length) {
        return false
    }

    if (event.key === 'ArrowUp') {
        selectedIndex.value = (selectedIndex.value + props.items.length - 1) % props.items.length
        return true
    }
    if (event.key === 'ArrowDown') {
        selectedIndex.value = (selectedIndex.value + 1) % props.items.length
        return true
    }
    if (event.key === 'Enter') {
        selectItem(selectedIndex.value)
        return true
    }
    return false
}

defineExpose({ onKeyDown })
</script>

<template>
    <div
        data-rich-overlay
        class="z-50 max-h-80 w-56 overflow-y-auto rounded-xl border border-border/60 bg-popover/85 backdrop-blur-xl p-1 text-popover-foreground shadow-float"
    >
        <template v-if="items.length">
            <template v-for="(item, index) in items" :key="item.title">
                <div
                    v-if="item.group && item.group !== items[index - 1]?.group"
                    class="px-2 pb-1 pt-2 text-xs font-medium text-muted-foreground"
                >
                    {{ item.group }}
                </div>
                <button
                    type="button"
                    :ref="(el) => { if (el) itemRefs[index] = el as HTMLButtonElement }"
                    :class="[
                        'flex w-full items-center gap-2 rounded-sm px-2 py-1.5 text-left text-sm transition-colors',
                        index === selectedIndex ? 'bg-accent text-accent-foreground' : 'hover:bg-accent/50',
                    ]"
                    @click="selectItem(index)"
                    @mouseenter="selectedIndex = index"
                >
                    <component :is="item.icon" class="size-4 shrink-0" />
                    <span>{{ item.title }}</span>
                </button>
            </template>
        </template>
        <div v-else class="px-2 py-1.5 text-sm text-muted-foreground">{{ t('richEditor.slash.noResults') }}</div>
    </div>
</template>
