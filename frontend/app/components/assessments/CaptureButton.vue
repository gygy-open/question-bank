<script setup lang="ts">
// “拍照收卷 ▾”拆分按钮:主体打开收卷二维码,菜单里上传整叠答卷后进入核对页。
import { ref } from 'vue'
import { Camera, ChevronDown, Layers } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { ButtonGroup } from '@/components/ui/button-group'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { setPendingStackFiles } from '@/composables/useStackUpload'
import { stackRoute } from '@/lib/captureStack'

const props = defineProps<{ sessionId: number }>()
const emit = defineEmits<{ capture: [] }>()

const { t } = useI18n()
const router = useRouter()
const input = ref<HTMLInputElement | null>(null)

function onFiles(event: Event) {
  const target = event.target as HTMLInputElement
  const files = Array.from(target.files ?? [])
  target.value = ''
  if (!files.length) return
  setPendingStackFiles(files)
  void router.push(stackRoute(props.sessionId))
}

defineExpose({ pickFiles: () => input.value?.click() })
</script>

<template>
  <ButtonGroup class="shrink-0">
    <Button size="sm" variant="outline" :title="t('assessmentSession.actions.captureTitle')" @click="emit('capture')">
      <Camera class="size-4" />
      <span class="hidden sm:inline">{{ t('assessmentSession.actions.capture') }}</span>
    </Button>
    <DropdownMenu>
      <DropdownMenuTrigger as-child>
        <Button size="sm" variant="outline" class="w-8 px-0" :aria-label="t('captureStack.entry.upload')">
          <ChevronDown class="size-4" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuItem @select="input?.click()"><Layers />{{ t('captureStack.entry.upload') }}</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
    <input ref="input" type="file" accept="image/*,application/pdf,.pdf" multiple class="hidden" @change="onFiles">
  </ButtonGroup>
</template>
