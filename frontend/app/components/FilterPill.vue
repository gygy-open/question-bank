<script setup lang="ts">
import { Select, SelectContent, SelectItem, SelectTrigger } from '@/components/ui/select'

interface Option {
  label: string
  value: string
}

// Capsule select for high-frequency filters: shows the field name when empty and the chosen
// value (tinted) when set. Options may include a '0' "any" entry, which clears the filter.
const props = defineProps<{ label: string; options: Option[] }>()
const model = defineModel<string | undefined>()

const active = computed(() => model.value !== undefined && model.value !== '' && model.value !== '0')
const selectedLabel = computed(() => props.options.find((o) => o.value === model.value)?.label)
const value = computed({
  get: () => (active.value ? model.value! : '0'),
  set: (v: string) => { model.value = v === '0' ? undefined : v },
})
</script>

<template>
  <Select v-model="value">
    <SelectTrigger
      size="sm"
      class="h-8 w-auto gap-1 rounded-full border-transparent px-3 text-callout"
      :class="active ? 'bg-tint-soft text-tint-soft-foreground' : 'bg-muted text-foreground hover:bg-accent'"
      :aria-label="label"
    >
      <span class="truncate">{{ active ? selectedLabel : label }}</span>
    </SelectTrigger>
    <SelectContent>
      <SelectItem v-for="o in options" :key="o.value" :value="o.value">{{ o.label }}</SelectItem>
    </SelectContent>
  </Select>
</template>
