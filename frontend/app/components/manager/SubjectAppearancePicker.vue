<script setup lang="ts">
import { Check, Sparkles, Type } from '@lucide/vue'
import SubjectAvatar from '~/components/SubjectAvatar.vue'
import { SUBJECT_COLOR_OPTIONS, SUBJECT_ICON_OPTIONS } from '@/lib/subjectAvatar'

// 题库外观选择器：支持实时预览、精选色块与常见教学/通用图标（均支持“自动”回退）。
const props = withDefaults(defineProps<{
  subjectId?: number
  name: string
  icon: string | null
  color: string | null
  disabled?: boolean
}>(), {
  subjectId: 0,
  disabled: false,
})

const emit = defineEmits<{
  'update:icon': [value: string | null]
  'update:color': [value: string | null]
}>()

const { t } = useI18n()

const selectColor = (key: string | null) => {
  if (props.disabled) return
  emit('update:color', key)
}

const selectIcon = (key: string | null) => {
  if (props.disabled) return
  emit('update:icon', key)
}
</script>

<template>
  <div class="grid gap-4">
    <!-- 实时预览 + 提示 -->
    <div class="flex items-center gap-3.5">
      <SubjectAvatar
        :id="subjectId"
        :name="name || t('subjects.appearance.previewFallback')"
        :icon="icon"
        :color="color"
        size="lg"
      />
      <div class="min-w-0">
        <div class="text-body font-medium truncate">
          {{ name || t('subjects.appearance.previewFallback') }}
        </div>
        <div class="text-footnote text-muted-foreground">
          {{ t('subjects.appearance.hint') }}
        </div>
      </div>
    </div>

    <!-- 色块选择 -->
    <div class="grid gap-2">
      <div class="text-footnote font-medium text-muted-foreground">
        {{ t('subjects.appearance.colorLabel') }}
      </div>
      <div class="flex flex-wrap items-center gap-2">
        <button
          type="button"
          :disabled="disabled"
          :aria-label="t('subjects.appearance.colorAuto')"
          :aria-pressed="!color"
          :title="t('subjects.appearance.colorAuto')"
          class="inline-flex h-7 items-center gap-1 rounded-full border px-2.5 text-caption transition-colors disabled:opacity-50"
          :class="!color
            ? 'border-tint bg-tint-soft text-tint-soft-foreground font-medium'
            : 'border-border bg-background text-muted-foreground hover:bg-muted'"
          @click="selectColor(null)"
        >
          <Sparkles class="size-3" aria-hidden="true" />
          {{ t('subjects.appearance.auto') }}
        </button>

        <button
          v-for="opt in SUBJECT_COLOR_OPTIONS"
          :key="opt.key"
          type="button"
          :disabled="disabled"
          :aria-label="t(`subjects.appearance.colors.${opt.key}`)"
          :aria-pressed="color === opt.key"
          :title="t(`subjects.appearance.colors.${opt.key}`)"
          class="flex size-7 items-center justify-center rounded-full transition-transform hover:scale-105 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50"
          :class="[opt.bgClass, color === opt.key ? 'ring-2 ring-ring ring-offset-2 ring-offset-background' : '']"
          @click="selectColor(opt.key)"
        >
          <Check v-if="color === opt.key" class="size-3.5 text-white" aria-hidden="true" />
        </button>
      </div>
    </div>

    <!-- 图标选择 -->
    <div class="grid gap-2">
      <div class="text-footnote font-medium text-muted-foreground">
        {{ t('subjects.appearance.iconLabel') }}
      </div>
      <div class="flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          :disabled="disabled"
          :aria-label="t('subjects.appearance.iconAuto')"
          :aria-pressed="!icon"
          :title="t('subjects.appearance.iconAuto')"
          class="inline-flex h-8 items-center gap-1 rounded-lg border px-2.5 text-caption transition-colors disabled:opacity-50"
          :class="!icon
            ? 'border-tint bg-tint-soft text-tint-soft-foreground font-medium'
            : 'border-border bg-background text-muted-foreground hover:bg-muted'"
          @click="selectIcon(null)"
        >
          <Sparkles class="size-3.5" aria-hidden="true" />
          {{ t('subjects.appearance.auto') }}
        </button>

        <button
          type="button"
          :disabled="disabled"
          :aria-label="t('subjects.appearance.iconInitial')"
          :aria-pressed="icon === 'initial'"
          :title="t('subjects.appearance.iconInitial')"
          class="inline-flex h-8 items-center gap-1 rounded-lg border px-2.5 text-caption transition-colors disabled:opacity-50"
          :class="icon === 'initial'
            ? 'border-tint bg-tint-soft text-tint-soft-foreground font-medium'
            : 'border-border bg-background text-muted-foreground hover:bg-muted'"
          @click="selectIcon('initial')"
        >
          <Type class="size-3.5" aria-hidden="true" />
          {{ t('subjects.appearance.initial') }}
        </button>

        <button
          v-for="opt in SUBJECT_ICON_OPTIONS"
          :key="opt.key"
          type="button"
          :disabled="disabled"
          :aria-label="t(`subjects.appearance.icons.${opt.key}`)"
          :aria-pressed="icon === opt.key"
          :title="t(`subjects.appearance.icons.${opt.key}`)"
          class="flex size-8 items-center justify-center rounded-lg border transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50"
          :class="icon === opt.key
            ? 'border-tint bg-tint-soft text-tint-soft-foreground'
            : 'border-border bg-background text-muted-foreground hover:bg-muted hover:text-foreground'"
          @click="selectIcon(opt.key)"
        >
          <component :is="opt.component" class="size-4" aria-hidden="true" />
        </button>
      </div>
    </div>
  </div>
</template>
