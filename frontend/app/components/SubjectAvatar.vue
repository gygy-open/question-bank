<script setup lang="ts">
import type { HTMLAttributes } from 'vue'
import { cn } from '@/lib/utils'
import { getSubjectColor, getSubjectIcon, getSubjectInitial } from '@/lib/subjectAvatar'

const props = withDefaults(defineProps<{
  id: number
  name: string
  icon?: string | null
  color?: string | null
  size?: 'sm' | 'md' | 'lg'
  class?: HTMLAttributes['class']
}>(), { size: 'md' })

const resolvedIcon = computed(() => getSubjectIcon(props.name, props.icon))
const resolvedColor = computed(() => getSubjectColor(props.id, props.color))

const boxSizeClass = computed(() => {
  if (props.size === 'lg') return 'size-12 rounded-xl text-base'
  if (props.size === 'md') return 'size-8 rounded-lg text-xs'
  return 'size-5 rounded-md text-[9px]'
})

const iconSizeClass = computed(() => {
  if (props.size === 'lg') return 'size-6'
  if (props.size === 'md') return 'size-4.5'
  return 'size-3'
})
</script>

<template>
  <div
    :class="cn(
      'flex shrink-0 items-center justify-center font-semibold text-white',
      boxSizeClass,
      resolvedColor,
      props.class,
    )"
    aria-hidden="true"
  >
    <component :is="resolvedIcon" v-if="resolvedIcon" :class="['text-white', iconSizeClass]" />
    <span v-else>{{ getSubjectInitial(name) }}</span>
  </div>
</template>
