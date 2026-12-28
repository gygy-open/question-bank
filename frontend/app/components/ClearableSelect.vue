<script setup lang="ts">
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { X } from '@lucide/vue'
import { computed } from 'vue'

const { t } = useI18n()

interface Option {
  label: string
  value: string
}

const props = defineProps<{
  modelValue?: string
  options: Option[]
  placeholder?: string
}>()

const emit = defineEmits(['update:modelValue'])

const showClear = computed(() => {
  return props.modelValue !== undefined && props.modelValue !== '' && props.modelValue !== '0'
})

const clear = (e: Event) => {
  e.stopPropagation()
  emit('update:modelValue', undefined)
}
</script>

<template>
  <div class="relative group">
    <Select :model-value="modelValue" @update:model-value="emit('update:modelValue', $event)">
      <!-- 清除按钮叠在下拉箭头的位置上；触屏上清除按钮常显，此时隐藏箭头避免重叠 -->
      <SelectTrigger class="w-full pr-8" :class="showClear && '[@media(hover:none)]:[&>svg]:invisible'">
        <SelectValue :placeholder="placeholder" />
      </SelectTrigger>
      <SelectContent>
        <SelectItem v-for="option in options" :key="option.value" :value="option.value">
          {{ option.label }}
        </SelectItem>
      </SelectContent>
    </Select>
    <button 
      v-if="showClear"
      @click="clear"
      class="absolute right-8 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground p-1 rounded-full hover:bg-muted z-10 opacity-0 group-hover:opacity-100 focus-visible:opacity-100 transition-opacity [@media(hover:none)]:right-6 [@media(hover:none)]:p-2.5 [@media(hover:none)]:opacity-100"
      type="button"
      :title="t('common.clear')"
      :aria-label="t('common.clear')"
    >
      <X class="h-3 w-3" />
    </button>
  </div>
</template>
