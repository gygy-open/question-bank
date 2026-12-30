<script setup lang="ts">
// “拍照收卷”弹窗:签发收卷凭证并显示二维码,打开期间轮询收卷进度。
// 关闭弹窗不影响正在收卷的手机;“停止收卷”会让已扫的二维码全部失效。
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { renderSVG } from 'uqr'
import { toast } from 'vue-sonner'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Progress } from '@/components/ui/progress'
import { Spinner } from '@/components/ui/spinner'
import { Switch } from '@/components/ui/switch'
import { getApiErrorDetail } from '@/lib/apiErrors'
import { stackRoute } from '@/lib/captureStack'
import { formatDateTime } from '@/lib/locale'
import { captureUrl, collectState } from '@/lib/submissions'
import type { CaptureTicket, SubmissionOverview } from '@/types/submission'

const POLL_MS = 4000

const props = withDefaults(defineProps<{
  sessionId: number
  /** 题目不在系统里的作业不能用 AI 阅卷。 */
  aiAvailable?: boolean
}>(), { aiAvailable: true })
const emit = defineEmits<{ progress: [overview: SubmissionOverview] }>()
const open = defineModel<boolean>('open', { default: false })

const { t } = useI18n()
const api = useSubmissions()
const { info, refresh: refreshNetwork } = useLanShare()

const ticket = ref<CaptureTicket | null>(null)
const status = ref<'loading' | 'ready' | 'unreachable' | 'failed' | 'stopped'>('loading')
const overview = ref<SubmissionOverview | null>(null)
const stopping = ref(false)

// 拍完自动交给 AI:关闭时只收照片,由老师打分
const aiSwitch = useAiGradingSwitch(() => props.sessionId)
async function toggleAi(on: boolean) {
  if (await (on ? aiSwitch.enable() : aiSwitch.disable())) await poll()
}

const url = computed(() => (ticket.value ? captureUrl(ticket.value.token, window.location, info.value?.lan_url ?? null) : null))
// 二维码固定黑白:深色模式下反色会让部分手机识别失败
const qrSvg = computed(() => (url.value ? renderSVG(url.value, { border: 2 }) : ''))
// 后端时间为不带时区的 UTC
const expiresAt = computed(() => {
  const iso = ticket.value?.expires_at
  if (!iso) return ''
  return formatDateTime(iso.endsWith('Z') ? iso : `${iso}Z`, { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' })
})
const total = computed(() => overview.value?.participants.length ?? 0)
const done = computed(() => overview.value?.participants.filter((p) => collectState(p) === 'done').length ?? 0)

async function start() {
  status.value = 'loading'
  ticket.value = null
  try {
    await refreshNetwork()
    // 先确认地址手机能打开,再签发凭证,避免留下用不上的凭证
    if (captureUrl('', window.location, info.value?.lan_url ?? null) == null) {
      status.value = 'unreachable'
      return
    }
    ticket.value = await api.createTicket(props.sessionId)
    status.value = 'ready'
    await poll()
  } catch (error) {
    status.value = 'failed'
    toast.error(getApiErrorDetail(error, t('captureDialog.createFailed')))
  }
}

async function poll() {
  try {
    overview.value = await api.getOverview(props.sessionId)
    emit('progress', overview.value)
  } catch {
    // 进度只是辅助信息,下一轮再试
  }
}

async function stop() {
  stopping.value = true
  try {
    await api.revokeTickets(props.sessionId)
    ticket.value = null
    status.value = 'stopped'
  } catch (error) {
    toast.error(getApiErrorDetail(error, t('captureDialog.stopFailed')))
  } finally {
    stopping.value = false
  }
}

let timer: ReturnType<typeof setInterval> | null = null
function stopPolling() {
  if (timer) clearInterval(timer)
  timer = null
}

watch(open, (value) => {
  stopPolling()
  if (!value) return
  void start()
  timer = setInterval(() => {
    if (status.value === 'ready') void poll()
  }, POLL_MS)
}, { immediate: true })
onBeforeUnmount(stopPolling)
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="sm:max-w-md">
      <DialogHeader>
        <DialogTitle>{{ t('captureDialog.title') }}</DialogTitle>
        <DialogDescription>{{ t('captureDialog.description') }}</DialogDescription>
      </DialogHeader>

      <div v-if="status === 'loading'" class="flex h-64 items-center justify-center"><Spinner class="size-6" /></div>

      <div v-else-if="status === 'ready' && ticket" class="space-y-4">
        <!-- eslint-disable-next-line vue/no-v-html -- 由本地库生成的 SVG,不含外部输入 -->
        <div class="mx-auto size-60 rounded-xl border bg-white p-2 [&>svg]:size-full" role="img" :aria-label="t('captureDialog.qrLabel')" v-html="qrSvg" />
        <p class="text-center text-footnote text-muted-foreground">
          {{ t('captureDialog.expires', { time: expiresAt }) }}
        </p>
        <div class="space-y-1.5">
          <Progress :model-value="total ? (done / total) * 100 : 0" />
          <p class="text-center text-callout" aria-live="polite">{{ t('captureDialog.progress', { done, total }) }}</p>
        </div>
        <div v-if="overview && aiAvailable" class="flex items-center gap-3 rounded-xl border px-3 py-2.5">
          <label for="capture-ai-grading" class="flex-1">
            <span class="block text-callout font-medium">{{ t('aiGrading.auto.title') }}</span>
            <span class="block text-footnote text-muted-foreground">{{ t('aiGrading.auto.hint') }}</span>
          </label>
          <Switch
            id="capture-ai-grading"
            :model-value="overview.ai_grading"
            :disabled="aiSwitch.switching.value"
            @update:model-value="toggleAi"
          />
        </div>
        <NuxtLink
          v-if="overview?.pending_stacks.batches"
          :to="stackRoute(sessionId)"
          class="block rounded-xl bg-info-soft px-3 py-2 text-center text-callout text-info-soft-foreground hover:underline"
        >{{ t('captureDialog.stack', overview.pending_stacks) }}</NuxtLink>
        <ul class="list-disc space-y-1 pl-5 text-footnote text-muted-foreground">
          <li>{{ t('captureDialog.tips.network') }}</li>
          <li>{{ t('captureDialog.tips.stack') }}</li>
          <li>{{ t('captureDialog.tips.scope') }}</li>
        </ul>
      </div>

      <div v-else class="space-y-3 py-8 text-center">
        <p class="text-headline">{{ t(`captureDialog.${status}.title`) }}</p>
        <p class="text-callout text-muted-foreground">{{ t(`captureDialog.${status}.hint`) }}</p>
        <Button variant="outline" @click="start">{{ t(`captureDialog.${status}.action`) }}</Button>
      </div>

      <DialogFooter v-if="status === 'ready'">
        <Button variant="outline" :disabled="stopping" @click="stop">
          <Spinner v-if="stopping" class="size-4" />
          {{ t('captureDialog.stop') }}
        </Button>
        <Button @click="open = false">{{ t('captureDialog.close') }}</Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
