<script setup lang="ts">
import '../hig.css'
import { RouterLink, useRoute } from 'vue-router'
import { useColorMode, useLocalStorage } from '@vueuse/core'
import { ArrowLeft, Moon, Sun } from '@lucide/vue'
import { Switch } from '@/components/ui/switch'
import { TooltipProvider } from '@/components/ui/tooltip'
import SegmentedControl from './SegmentedControl.vue'

withDefaults(defineProps<{ fullBleed?: boolean }>(), { fullBleed: false })

const route = useRoute()
const colorMode = useColorMode()
const reduceMotion = useLocalStorage('hig-preview-reduce-motion', false)
const primaryVariant = useLocalStorage<'jade' | 'clear'>('hig-preview-primary', 'jade')

const pages = [
  { to: '/design', label: '基础' },
  { to: '/design/components', label: '组件' },
  { to: '/design/app', label: '应用框架' },
  { to: '/design/moments', label: '情绪时刻' },
  { to: '/design/settings', label: '设置中心' },
]
</script>

<template>
  <TooltipProvider :delay-duration="400">
    <div class="hig-root flex min-h-svh flex-col bg-background text-foreground" :class="{ 'hig-reduce-motion': reduceMotion, 'hig-primary-clear': primaryVariant === 'clear' }">
      <header class="hig-material sticky top-0 z-40 flex h-12 shrink-0 items-center gap-3 border-b px-4">
        <a href="/" class="flex items-center gap-1.5 text-muted-foreground hover:text-foreground hig-callout">
          <ArrowLeft class="size-4" />返回应用
        </a>
        <span class="h-4 w-px bg-border" />
        <span class="hig-headline">设计系统预览</span>
        <nav class="ml-4 flex items-center gap-0.5 rounded-lg bg-muted p-0.5">
          <RouterLink
            v-for="p in pages"
            :key="p.to"
            :to="p.to"
            class="rounded-md px-3 py-1 hig-callout transition-colors"
            :class="route.path === p.to ? 'bg-background font-medium shadow-sm' : 'text-muted-foreground hover:text-foreground'"
          >
            {{ p.label }}
          </RouterLink>
        </nav>
        <div class="ml-auto flex items-center gap-4">
          <div class="flex items-center gap-2 hig-callout text-muted-foreground">
            主色
            <SegmentedControl v-model="primaryVariant" size="sm" :options="[{ value: 'jade', label: '霁青 #1B7076' }, { value: 'clear', label: '清透 #007C84' }]" />
          </div>
          <label class="flex items-center gap-2 hig-callout text-muted-foreground">
            减少动效
            <Switch v-model="reduceMotion" />
          </label>
          <button
            type="button"
            class="flex size-8 items-center justify-center rounded-md text-muted-foreground hover:bg-accent hover:text-foreground"
            :aria-label="colorMode === 'dark' ? '切换到浅色' : '切换到深色'"
            @click="colorMode = colorMode === 'dark' ? 'light' : 'dark'"
          >
            <Sun v-if="colorMode === 'dark'" class="size-4" />
            <Moon v-else class="size-4" />
          </button>
        </div>
      </header>
      <main v-if="fullBleed" class="flex min-h-0 flex-1">
        <slot />
      </main>
      <main v-else class="mx-auto w-full max-w-5xl px-8 pt-10 pb-24">
        <slot />
      </main>
    </div>
  </TooltipProvider>
</template>
