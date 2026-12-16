<script setup lang="ts">
import { Spinner } from '@/components/ui/spinner'
import { ref, watch } from 'vue'
import { Popover, PopoverAnchor, PopoverContent } from '@/components/ui/popover'
import { Badge } from '@/components/ui/badge'
import { Clock, Plus } from '@lucide/vue'
import { toast } from 'vue-sonner'
import { useCompositions, CompositionConflictError } from '@/composables/useCompositions'
import { useAddQuestionsToComposition } from '@/composables/useAddQuestionsToComposition'
import { useCompositionTargets, type CompositionTarget } from '@/composables/useCompositionTargets'
import { compositionDetailPath } from '@/lib/compositions'
import { formatDate } from '@/lib/locale'
import type { Composition } from '~/types'

// Opened by the caller (row menu / context menu); the default slot is the element it anchors to.
const props = defineProps<{
  questionId: number
  subjectId: number | null
}>()
const open = defineModel<boolean>('open', { default: false })
watch(open, (value) => { if (value) loadCompositions() }, { flush: 'post' })

const { t } = useI18n()
const { createCompositionForOwner } = useCompositions()
const { addQuestionsToComposition } = useAddQuestionsToComposition()
const { loadWritableTargets } = useCompositionTargets()

const loading = ref(false)
const adding = ref(false)
const targets = ref<CompositionTarget[]>([])

const loadCompositions = async () => {
  loading.value = true
  try {
    targets.value = (await loadWritableTargets()).slice(0, 3)
  } catch {
    toast.error(t('compositions.quickAdd.loadFailed'))
  } finally {
    loading.value = false
  }
}


const handleConflict = (err: unknown) => {
  if (err instanceof CompositionConflictError && err.kind === 'revision') {
    toast.error(t('compositions.quickAdd.conflict'))
  } else {
    toast.error(t('compositions.quickAdd.addFailed'), {
      description: err instanceof Error ? err.message : undefined,
    })
  }
}

// 加入成功后在 toast 里附上快捷跳转，无需再去组稿工作台里找该稿件。
const jumpAction = (composition: Composition) => ({
  action: {
    label: t('compositions.quickAdd.view'),
    onClick: () => navigateTo(compositionDetailPath(composition)),
  },
})

const addToComposition = async (composition: Composition) => {
  if (adding.value) return
  adding.value = true
  try {
    await addQuestionsToComposition(composition.id, [props.questionId])
    toast.success(t('compositions.quickAdd.added', { title: composition.title }), jumpAction(composition))
    open.value = false
  } catch (err) {
    handleConflict(err)
  } finally {
    adding.value = false
  }
}

const createAndAdd = async () => {
  if (adding.value) return
  adding.value = true
  try {
    const composition = await createCompositionForOwner({
      title: t('compositions.defaultTitle', { date: formatDate(new Date()) }),
      owner_type: 'user',
      default_subject_id: props.subjectId,
    })
    await addQuestionsToComposition(composition.id, [props.questionId])
    toast.success(t('compositions.quickAdd.createdAndAdded', { title: composition.title }), jumpAction(composition))
    open.value = false
  } catch (err) {
    handleConflict(err)
  } finally {
    adding.value = false
  }
}

const goToWorkspace = () => {
  open.value = false
  navigateTo('/compositions/me')
}

const onKey = (e: KeyboardEvent) => {
  const idx = ['1', '2', '3'].indexOf(e.key)
  const target = targets.value[idx]
  if (target) {
    e.preventDefault()
    addToComposition(target.composition)
  }
}
</script>

<template>
  <Popover v-model:open="open">
    <PopoverAnchor class="inline-flex"><slot /></PopoverAnchor>

    <PopoverContent class="w-80 p-0" align="end" @keydown="onKey">
      <div v-if="loading" class="p-6 flex items-center justify-center">
        <Spinner class="h-5 w-5 text-muted-foreground" />
      </div>

      <div v-else class="divide-y">
        <div class="p-2 space-y-1">
          <div class="px-2 py-1 text-xs font-medium text-muted-foreground flex items-center gap-1">
            <Clock class="h-3 w-3" />
            {{ t('compositions.quickAdd.recent') }}
          </div>

          <div v-if="targets.length === 0" class="px-2 py-3 text-sm text-muted-foreground text-center">
            {{ t('compositions.quickAdd.empty') }}
          </div>

          <button
            v-for="(target, idx) in targets"
            :key="target.composition.id"
            class="w-full flex items-center justify-between p-2 rounded hover:bg-accent transition-colors text-left group"
            :disabled="adding"
            @click="addToComposition(target.composition)"
          >
            <div class="flex-1 min-w-0">
              <div class="flex items-center gap-1.5">
                <span class="text-sm font-medium truncate">{{ target.composition.title }}</span>
                <Badge variant="secondary" class="max-w-[8rem] shrink-0 truncate text-[10px] px-1">{{ target.ownerLabel }}</Badge>
              </div>
            </div>
            <kbd class="hidden group-hover:inline-flex h-5 px-1.5 items-center rounded border bg-muted text-xs font-mono">
              {{ idx + 1 }}
            </kbd>
          </button>
        </div>

        <div class="p-2 space-y-1">
          <button
            class="w-full flex items-center gap-2 p-2 rounded hover:bg-accent transition-colors text-sm"
            :disabled="adding"
            @click="createAndAdd"
          >
            <Plus class="h-4 w-4" />
            {{ t('compositions.quickAdd.createAndAdd') }}
          </button>
          <button
            class="w-full flex items-center justify-between p-2 rounded hover:bg-accent transition-colors text-sm"
            @click="goToWorkspace"
          >
            <span>{{ t('compositions.quickAdd.goToWorkspace') }}</span>
          </button>
        </div>
      </div>
    </PopoverContent>
  </Popover>
</template>
