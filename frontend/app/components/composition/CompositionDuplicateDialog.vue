<script setup lang="ts">
// 创建副本：整份克隆到“我的”或可编辑团队（可改名、选目录）。归属转移由共享面板负责。
// 被不变量 I 阻止时就地列出受阻来源：含私有来源时可“改为公开并继续”。
import { computed, ref, watch } from 'vue'
import { AlertTriangle } from '@lucide/vue'
import { toast } from 'vue-sonner'
import { Spinner } from '@/components/ui/spinner'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import { extractBlockedSources } from '@/composables/useCompositions'
import { useCompositionTargets } from '@/composables/useCompositionTargets'
import { buildFolderTree } from '@/lib/compositions'
import { getApiErrorDetail } from '@/lib/apiErrors'
import type {
  Composition, CompositionBlockedSource, CompositionFolder, CompositionFolderNode,
} from '@/types/composition'

const props = defineProps<{
  composition: Composition | null
  /** 稿件里有当前用户读不到的节点时，副本自动跳过它们（恢复路径）。 */
  hasRestricted?: boolean
}>()
const open = defineModel<boolean>('open', { default: false })
const emit = defineEmits<{ done: [result: Composition] }>()

const { t } = useI18n()
const api = useCompositions()
const { ownerChoices, ensureTeams, choiceFor } = useCompositionTargets()

const ROOT = '__root__'
const title = ref('')
const target = ref('me')
const targetFolder = ref<string>(ROOT)
const folders = ref<CompositionFolder[]>([])
const loadingFolders = ref(false)
const submitting = ref(false)
const blocked = ref<CompositionBlockedSource[] | null>(null)
const publishTried = ref(false)

const sourceOwnerValue = computed(() => {
  const comp = props.composition
  if (!comp) return 'me'
  return comp.owner_type === 'team' ? `team:${comp.owner_id}` : 'me'
})
const sameOwner = computed(() => target.value === sourceOwnerValue.value)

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

const hasPrivate = computed(() => !!blocked.value?.some((item) => item.reason === 'private'))
const hasNoAccess = computed(() => !!blocked.value?.some((item) => item.reason !== 'private'))

function sourceTypeLabel(type: string) {
  if (type === 'stimulus') return t('compositions.duplicate.typeStimulus')
  if (type === 'media') return t('compositions.duplicate.typeMedia')
  return t('compositions.duplicate.typeQuestion')
}

async function loadFolders() {
  loadingFolders.value = true
  try {
    folders.value = await api.listFoldersByOwner(target.value as 'me' | `team:${number}`)
  } catch {
    folders.value = []
    toast.error(t('compositions.toast.loadFoldersFailed'))
  } finally {
    loadingFolders.value = false
  }
}

function resetFolder() {
  const sourceFolder = props.composition?.folder_id
  targetFolder.value = sameOwner.value && sourceFolder != null ? String(sourceFolder) : ROOT
}

watch(open, async (v) => {
  if (!v || !props.composition) return
  blocked.value = null
  publishTried.value = false
  title.value = t('compositions.duplicate.defaultTitle', { title: props.composition.title })
  await ensureTeams()
  // 默认复制到源归属；源归属不可写（如只读团队、共享给我的稿件）时复制到“我的”。
  target.value = ownerChoices.value.some((choice) => choice.value === sourceOwnerValue.value)
    ? sourceOwnerValue.value
    : 'me'
  resetFolder()
  void loadFolders()
})

watch(target, () => {
  if (!open.value) return
  blocked.value = null
  publishTried.value = false
  resetFolder()
  void loadFolders()
})

async function submit(publishPrivate = false) {
  const comp = props.composition
  if (!comp) return
  if (!title.value.trim()) {
    toast.error(t('compositions.toast.titleRequired'))
    return
  }
  const choice = choiceFor(target.value)
  submitting.value = true
  try {
    const result = await api.duplicateComposition(0, 'personal', comp.id, {
      target_owner_type: choice.owner_type,
      // 个人归属不传 id，由后端注入当前用户。
      ...(choice.owner_id != null ? { target_owner_id: choice.owner_id } : {}),
      target_folder_id: targetFolder.value === ROOT ? null : Number(targetFolder.value),
      title: title.value.trim(),
      publish_private: publishPrivate,
      skip_restricted: !!props.hasRestricted,
    })
    open.value = false
    emit('done', result)
  } catch (err) {
    const params = extractBlockedSources(err)
    if (params) {
      blocked.value = params.blocked
      if (publishPrivate) publishTried.value = true
    } else {
      toast.error(getApiErrorDetail(err, t('compositions.duplicate.failed')))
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
        <DialogTitle>{{ t('compositions.duplicate.title') }}</DialogTitle>
        <DialogDescription>{{ t('compositions.duplicate.description') }}</DialogDescription>
      </DialogHeader>

      <div class="space-y-4 py-2">
        <div class="space-y-2">
          <Label for="duplicate-title">{{ t('compositions.form.title') }}</Label>
          <Input id="duplicate-title" v-model="title" :placeholder="t('compositions.form.titlePlaceholder')" />
        </div>

        <div class="grid grid-cols-2 gap-3">
          <div class="space-y-2">
            <Label>{{ t('compositions.duplicate.target') }}</Label>
            <Select v-model="target">
              <SelectTrigger class="w-full"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem v-for="choice in ownerChoices" :key="choice.value" :value="choice.value">
                  {{ choice.label }}
                </SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div class="space-y-2">
            <Label>{{ t('compositions.duplicate.folder') }}</Label>
            <Select v-model="targetFolder" :disabled="loadingFolders">
              <SelectTrigger class="w-full"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem :value="ROOT">{{ t('compositions.root') }}</SelectItem>
                <SelectItem v-for="o in folderOptions" :key="o.id" :value="String(o.id)">{{ o.label }}</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </div>

        <p v-if="hasRestricted" class="text-footnote text-muted-foreground">
          {{ t('compositions.duplicate.skipRestrictedHint') }}
        </p>

        <Alert v-if="blocked" variant="destructive">
          <AlertTriangle class="size-4" />
          <AlertTitle>{{ t('compositions.duplicate.blockedTitle', { count: blocked.length }) }}</AlertTitle>
          <AlertDescription class="space-y-2">
            <ul class="max-h-40 list-disc space-y-0.5 overflow-y-auto pl-4 text-footnote">
              <li v-for="item in blocked" :key="`${item.holder_id}-${item.source_type}-${item.source_id}`">
                {{
                  item.reason === 'private'
                    ? t('compositions.duplicate.blockedPrivate', { type: sourceTypeLabel(item.source_type), id: item.source_id, bank: item.subject_name || '—' })
                    : t('compositions.duplicate.blockedNoAccess', { type: sourceTypeLabel(item.source_type), id: item.source_id, bank: item.subject_name || '—' })
                }}
              </li>
            </ul>
            <p v-if="hasPrivate" class="text-footnote">
              {{ publishTried ? t('compositions.duplicate.publishFailedHint') : t('compositions.duplicate.publishHint') }}
            </p>
            <p v-if="hasNoAccess" class="text-footnote">{{ t('compositions.duplicate.noAccessHint') }}</p>
          </AlertDescription>
        </Alert>
      </div>

      <DialogFooter>
        <Button variant="outline" @click="open = false">{{ t('common.cancel') }}</Button>
        <Button v-if="hasPrivate && !hasNoAccess && !publishTried" :disabled="submitting" @click="submit(true)">
          <Spinner v-if="submitting" class="mr-2 size-4" />
          {{ t('compositions.duplicate.publishAndContinue') }}
        </Button>
        <Button v-else :disabled="submitting || !title.trim()" @click="submit()">
          <Spinner v-if="submitting" class="mr-2 size-4" />
          {{ t('compositions.duplicate.confirm') }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
