<script setup lang="ts">
import { useColorMode, useEventListener } from '@vueuse/core'
import { BookOpen, Moon, Settings, Sun, Upload } from '@lucide/vue'
import {
  CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList,
} from '@/components/ui/command'
import { APP_NAV } from '@/lib/appNav'
import { hasOpenModal } from '@/lib/shortcuts'

const open = useState('command-palette-open', () => false)
const { t } = useI18n()
const router = useRouter()
const colorMode = useColorMode()
const { openQuickGuide } = useOnboardingGuide()

useEventListener('keydown', (e: KeyboardEvent) => {
  if (e.code !== 'KeyK' || !(e.metaKey || e.ctrlKey) || e.altKey || e.shiftKey) return
  // Let editors keep their own ⌘K (e.g. insert link).
  const target = e.target as HTMLElement | null
  if (target?.closest('[contenteditable="true"], .ProseMirror, math-field')) return
  // Avoid stacking CommandPalette behind an already-open modal; still allow ⌘K to close itself.
  if (!open.value && hasOpenModal()) return
  e.preventDefault()
  open.value = !open.value
})

const toggleTheme = () => {
  colorMode.value = colorMode.value === 'dark' ? 'light' : 'dark'
}

const run = (fn: () => void) => {
  open.value = false
  fn()
}
</script>

<template>
  <CommandDialog v-model:open="open" :title="t('commandPalette.title')" :description="t('commandPalette.placeholder')">
    <CommandInput :placeholder="t('commandPalette.placeholder')" />
    <CommandList>
      <CommandEmpty>{{ t('commandPalette.empty') }}</CommandEmpty>
      <CommandGroup :heading="t('commandPalette.navigate')">
        <template v-for="group in APP_NAV" :key="group.key">
          <CommandItem
            v-for="item in group.items"
            :key="item.key"
            :value="`nav-${item.key} ${t(item.labelKey)}`"
            @select="run(() => router.push(item.to))"
          >
            <component :is="item.icon" class="text-tint" />
            {{ t(item.labelKey) }}
          </CommandItem>
        </template>
        <CommandItem :value="`nav-settings ${t('toolbar.settings')}`" @select="run(() => router.push('/settings'))">
          <Settings />
          {{ t('toolbar.settings') }}
        </CommandItem>
      </CommandGroup>
      <CommandGroup :heading="t('commandPalette.actions')">
        <CommandItem :value="`action-import ${t('commandPalette.newImport')}`" @select="run(() => router.push('/imports?new=1'))">
          <Upload />
          {{ t('commandPalette.newImport') }}
        </CommandItem>
        <CommandItem :value="`action-guide ${t('quickGuide.menuLabel')}`" @select="run(openQuickGuide)">
          <BookOpen />
          {{ t('quickGuide.menuLabel') }}
        </CommandItem>
        <CommandItem
          :value="`action-theme ${t('commandPalette.toggleTheme')}`"
          @select="run(toggleTheme)"
        >
          <component :is="colorMode === 'dark' ? Sun : Moon" />
          {{ t('commandPalette.toggleTheme') }}
        </CommandItem>
      </CommandGroup>
    </CommandList>
  </CommandDialog>
</template>
