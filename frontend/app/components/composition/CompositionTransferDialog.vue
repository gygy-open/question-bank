<script setup lang="ts">
import { Spinner } from '@/components/ui/spinner'
// 稿件跨空间：复制到任一空间（可改名、选目录），或把个人稿移动到共享空间。
// 被私有题目/材料阻止时就地列出，全部可公开时提供"改为共享可见并继续"。
import { computed, ref, watch } from 'vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from '@/components/ui/select'
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from '@/components/ui/dialog'
import { AlertTriangle } from '@lucide/vue'
import { toast } from 'vue-sonner'
import {
  useCompositions, extractPrivateItems, CompositionConflictError,
} from '~/composables/useCompositions'
import { buildFolderTree } from '~/lib/compositions'
import { getApiErrorDetail } from '@/lib/apiErrors'
import type {
  Composition, CompositionFolder, CompositionFolderNode, CompositionPrivateItems, CompositionScope,
} from '~/types'

const props = defineProps<{
  mode: 'copy' | 'move'
  subjectId: number | null
  sourceScope: CompositionScope
  composition: Composition | null
}>()
const open = defineModel<boolean>('open', { default: false })
const emit = defineEmits<{ done: [result: Composition, targetScope: CompositionScope] }>()

const { t } = useI18n()
const api = useCompositions()

const ROOT = '__root__'
const title = ref('')
const targetScope = ref<CompositionScope>('shared')
const targetFolder = ref<string>(ROOT)
const folders = ref<CompositionFolder[]>([])
const loadingFolders = ref(false)
const submitting = ref(false)
const blocked = ref<CompositionPrivateItems | null>(null)

const effectiveScope = computed<CompositionScope>(() =>
  props.mode === 'move' ? 'shared' : targetScope.value,
)
const sameSpace = computed(() => effectiveScope.value === props.sourceScope)

const folderOptions = computed(() => {
  const out: { id: number; label: string }[] = []
  const walk = (nodes: CompositionFolderNode[], depth: number) => {
    for (const n of nodes) {
      out.push({ id: n.id, label: `${'\u00A0\u00A0'.repeat(depth)}${n.name}` })
      walk(n.children, depth + 1)
    }
  }
  walk(buildFolderTree(folders.value), 0)
  return out
})

const allPublishable = computed(() => {
  const b = blocked.value
  return !!b && [...b.questions, ...b.stimuli].every((i) => i.publishable)
})

async function loadFolders() {
  if (!props.subjectId) return
  loadingFolders.value = true
  try {
    folders.value = await api.listFolders(props.subjectId, effectiveScope.value)
  } catch {
    folders.value = []
    toast.error(t('compositions.toast.loadFoldersFailed'))
  } finally {
    loadingFolders.value = false
  }
}

watch(open, (v) => {
  if (!v || !props.composition) return
  blocked.value = null
  title.value = t('compositions.transfer.defaultTitle', { title: props.composition.title })
  // 复制默认留在源空间与源目录（与旧"复制"行为一致）；移动默认共享根目录。
  targetScope.value = props.sourceScope
  const sourceFolder = props.composition.folder_id
  targetFolder.value = props.mode === 'copy' && sourceFolder != null ? String(sourceFolder) : ROOT
  loadFolders()
})

watch(targetScope, () => {
  if (!open.value) return
  blocked.value = null
  // 同空间默认沿用源目录，跨空间默认根目录。
  const sourceFolder = props.composition?.folder_id
  targetFolder.value = sameSpace.value && sourceFolder != null ? String(sourceFolder) : ROOT
  loadFolders()
})

async function submit(publishPrivate = false) {
  const comp = props.composition
  if (!props.subjectId || !comp) return
  if (props.mode === 'copy' && !title.value.trim()) {
    toast.error(t('compositions.toast.titleRequired'))
    return
  }
  const folderId = targetFolder.value === ROOT ? null : Number(targetFolder.value)
  submitting.value = true
  try {
    const result = props.mode === 'copy'
      ? await api.duplicateComposition(props.subjectId, props.sourceScope, comp.id, {
        target_scope: effectiveScope.value,
        target_folder_id: folderId,
        title: title.value.trim(),
        publish_private: publishPrivate,
      })
      : await api.moveToShared(props.subjectId, comp.id, {
        expected_revision: comp.revision,
        target_folder_id: folderId,
        publish_private: publishPrivate,
      })
    open.value = false
    emit('done', result, effectiveScope.value)
  } catch (err) {
    const items = extractPrivateItems(err)
    if (items) {
      blocked.value = items
    } else if (err instanceof CompositionConflictError && err.kind === 'revision') {
      toast.error(t('compositions.conflict.revision'))
    } else {
      const fallback = props.mode === 'copy'
        ? t('compositions.toast.duplicateFailed')
        : t('compositions.transfer.moveFailed')
      toast.error(getApiErrorDetail(err, fallback))
    }
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="sm:max-w-[500px]">
      <DialogHeader>
        <DialogTitle>
          {{ mode === 'copy' ? t('compositions.transfer.copyTitle') : t('compositions.transfer.moveTitle') }}
        </DialogTitle>
        <DialogDescription>
          {{ mode === 'copy' ? t('compositions.transfer.copyDescription') : t('compositions.transfer.moveDescription') }}
        </DialogDescription>
      </DialogHeader>

      <div class="space-y-4 py-2">
        <div v-if="mode === 'copy'" class="space-y-2">
          <Label>{{ t('compositions.form.title') }}</Label>
          <Input v-model="title" :placeholder="t('compositions.form.titlePlaceholder')" />
        </div>

        <div v-if="mode === 'copy'" class="space-y-2">
          <Label>{{ t('compositions.transfer.targetScope') }}</Label>
          <Select v-model="targetScope">
            <SelectTrigger>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="shared">{{ t('compositions.scope.shared') }}</SelectItem>
              <SelectItem value="personal">{{ t('compositions.scope.personal') }}</SelectItem>
            </SelectContent>
          </Select>
        </div>

        <div class="space-y-2">
          <Label>{{ t('compositions.transfer.targetFolder') }}</Label>
          <Select v-model="targetFolder" :disabled="loadingFolders">
            <SelectTrigger>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem :value="ROOT">{{ t('compositions.root') }}</SelectItem>
              <SelectItem v-for="o in folderOptions" :key="o.id" :value="String(o.id)">
                {{ o.label }}
              </SelectItem>
            </SelectContent>
          </Select>
        </div>

        <Alert v-if="blocked" variant="destructive">
          <AlertTriangle class="h-4 w-4" />
          <AlertTitle>{{ t('compositions.transfer.blockedTitle', { count: blocked.count }) }}</AlertTitle>
          <AlertDescription class="space-y-2">
            <ul class="max-h-40 list-disc space-y-0.5 overflow-y-auto pl-4 text-xs">
              <li v-for="q in blocked.questions" :key="`q-${q.id}`">
                {{ t('compositions.transfer.blockedQuestion', { id: q.id, preview: q.preview || '—' }) }}
                <span v-if="q.deleted">{{ t('compositions.transfer.deletedSuffix') }}</span>
                <span v-if="!q.publishable">{{ t('compositions.transfer.notYoursSuffix') }}</span>
              </li>
              <li v-for="s in blocked.stimuli" :key="`s-${s.id}`">
                {{ t('compositions.transfer.blockedStimulus', { id: s.id, preview: s.preview || '—' }) }}
                <span v-if="s.deleted">{{ t('compositions.transfer.deletedSuffix') }}</span>
                <span v-if="!s.publishable">{{ t('compositions.transfer.notYoursSuffix') }}</span>
              </li>
            </ul>
            <p class="text-xs">
              {{ allPublishable ? t('compositions.transfer.publishHint') : t('compositions.transfer.cannotPublishHint') }}
            </p>
          </AlertDescription>
        </Alert>
      </div>

      <DialogFooter>
        <Button variant="outline" @click="open = false">{{ t('common.cancel') }}</Button>
        <Button v-if="blocked && allPublishable" :disabled="submitting" @click="submit(true)">
          <Spinner v-if="submitting" class="mr-2 h-4 w-4" />
          {{ t('compositions.transfer.publishAndContinue') }}
        </Button>
        <Button v-else :disabled="submitting || !!blocked" @click="submit()">
          <Spinner v-if="submitting" class="mr-2 h-4 w-4" />
          {{ mode === 'copy' ? t('compositions.actions.duplicate') : t('compositions.actions.moveToShared') }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
