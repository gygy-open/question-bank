<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import type { SuggestionKeyDownProps } from '@tiptap/suggestion'
import type { SlashCommandItem } from './SlashCommand'
import { Search } from '@lucide/vue'
import { moveInGrid } from '@/lib/slashMenu'

const props = defineProps<{
    items: SlashCommandItem[]
    command: (item: SlashCommandItem) => void
    /** grid：分组双列网格，一次展示全部命令（未输入时）；list：单列（搜索结果）。 */
    layout?: 'list' | 'grid'
    /** 没有匹配项时的去处（如“从题库搜索 xxx”），↩ 也会触发。 */
    emptyAction?: { label: string; run: () => void }
}>()

const { t } = useI18n()

const selectedIndex = ref(0)
const itemRefs = ref<HTMLButtonElement[]>([])

watch(
    () => props.items.map((item) => item.title).join('\n'),
    () => {
        selectedIndex.value = 0
    },
)

// 键盘上下移动选中项时，让选中项滚动进可视区域
watch(selectedIndex, (index) => {
    nextTick(() => itemRefs.value[index]?.scrollIntoView({ block: 'nearest' }))
})

const isGrid = computed(() => props.layout === 'grid')
const groupedItems = computed(() => {
    const groups: { name?: string; entries: { item: SlashCommandItem; index: number }[] }[] = []
    props.items.forEach((item, index) => {
        const last = groups.at(-1)
        if (last && last.name === item.group) last.entries.push({ item, index })
        else groups.push({ name: item.group, entries: [{ item, index }] })
    })
    return groups
})

function selectItem(index: number) {
    const item = props.items[index]
    if (item) {
        props.command(item)
    }
}

function onKeyDown({ event }: SuggestionKeyDownProps): boolean {
    if (!props.items.length) {
        if (event.key === 'Enter' && props.emptyAction) {
            props.emptyAction.run()
            return true
        }
        return false
    }

    if (isGrid.value && ['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].includes(event.key)) {
        selectedIndex.value = moveInGrid(props.items.map((item) => item.group), selectedIndex.value, event.key)
        return true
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
        class="qb-scroll z-50 max-h-[min(70vh,30rem)] overflow-y-auto rounded-xl border border-border/60 bg-popover/85 backdrop-blur-xl p-1 text-popover-foreground shadow-float"
        :class="isGrid ? 'w-[26rem]!' : 'min-w-64'"
    >
        <template v-if="items.length">
            <template v-for="group in groupedItems" :key="group.name ?? ''">
                <div v-if="group.name && layout !== 'list'" class="px-2 pb-1 pt-2 text-caption font-medium text-muted-foreground">
                    {{ group.name }}
                </div>
                <div :class="isGrid ? 'grid grid-cols-2 gap-0.5' : ''">
                    <button
                        v-for="{ item, index } in group.entries"
                        :key="item.title"
                        type="button"
                        :ref="(el) => { if (el) itemRefs[index] = el as HTMLButtonElement }"
                        :class="[
                            'flex w-full items-center gap-2 rounded-sm px-2 py-1.5 text-left text-sm transition-colors',
                            index === selectedIndex ? 'bg-accent text-accent-foreground' : 'hover:bg-accent/50',
                        ]"
                        @click="selectItem(index)"
                        @mousemove="selectedIndex = index"
                    >
                        <component :is="item.icon" class="size-4 shrink-0" />
                        <span class="min-w-0 flex-1 truncate">{{ item.title }}</span>
                        <kbd v-if="item.hint" class="shrink-0 font-mono text-caption text-muted-foreground">{{ item.hint }}</kbd>
                    </button>
                </div>
            </template>
        </template>
        <template v-else>
            <div class="px-2 py-1.5 text-sm text-muted-foreground">{{ t('richEditor.slash.noResults') }}</div>
            <button
                v-if="emptyAction"
                type="button"
                class="flex w-full items-center gap-2 rounded-sm bg-accent px-2 py-1.5 text-left text-sm text-accent-foreground"
                @click="emptyAction.run"
            >
                <Search class="size-4 shrink-0" />
                <span class="min-w-0 flex-1 truncate">{{ emptyAction.label }}</span>
                <kbd class="shrink-0 text-caption text-muted-foreground">↩</kbd>
            </button>
        </template>
    </div>
</template>
