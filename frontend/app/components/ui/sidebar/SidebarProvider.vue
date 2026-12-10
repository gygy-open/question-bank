<script setup lang="ts">
import type { HTMLAttributes, Ref } from "vue"
import { defaultDocument, useEventListener, useMediaQuery, useVModel } from "@vueuse/core"
import { TooltipProvider } from "reka-ui"
import { computed, ref, watch } from "vue"
import { isMacPlatform } from "@/lib/platform"
import { cn } from "@/lib/utils"
import { provideSidebarContext, SIDEBAR_COOKIE_MAX_AGE, SIDEBAR_COOKIE_NAME, SIDEBAR_WIDTH, SIDEBAR_WIDTH_ICON } from "./utils"

const props = withDefaults(defineProps<{
  defaultOpen?: boolean
  open?: boolean
  /** Collapse to the icon rail for layout reasons without touching the user's saved preference. */
  autoCollapse?: boolean
  class?: HTMLAttributes["class"]
}>(), {
  defaultOpen: !defaultDocument?.cookie.includes(`${SIDEBAR_COOKIE_NAME}=false`),
  open: undefined,
})

const emits = defineEmits<{
  "update:open": [open: boolean]
}>()

const isMobile = useMediaQuery("(max-width: 1023px)")
const openMobile = ref(false)

const open = useVModel(props, "open", emits, {
  defaultValue: props.defaultOpen ?? false,
  passive: (props.open === undefined) as false,
}) as Ref<boolean>

function setOpen(value: boolean) {
  open.value = value // emits('update:open', value)

  // This sets the cookie to keep the sidebar state.
  document.cookie = `${SIDEBAR_COOKIE_NAME}=${open.value}; path=/; max-age=${SIDEBAR_COOKIE_MAX_AGE}`
}

function setOpenMobile(value: boolean) {
  openMobile.value = value
}

// A manual toggle while auto-collapsed wins until the layout condition changes.
const autoOverride = ref(false)
watch(() => props.autoCollapse, () => { autoOverride.value = false })
const autoCollapsed = computed(() => !!props.autoCollapse && !autoOverride.value)
const effectiveOpen = computed(() => open.value && !autoCollapsed.value)

// Helper to toggle the sidebar.
function toggleSidebar() {
  if (isMobile.value) return setOpenMobile(!openMobile.value)
  if (props.autoCollapse) {
    autoOverride.value = !autoOverride.value
    if (autoOverride.value && !open.value) setOpen(true)
    return
  }
  setOpen(!open.value)
}

// ⌃⌘S follows the macOS show/hide sidebar convention; ⌘B/Ctrl+B is left to editors (bold).
useEventListener("keydown", (event: KeyboardEvent) => {
  if (event.code === "KeyS" && event.metaKey && event.ctrlKey && !event.altKey && !event.shiftKey && isMacPlatform()) {
    event.preventDefault()
    toggleSidebar()
  }
})

// We add a state so that we can do data-state="expanded" or "collapsed".
// This makes it easier to style the sidebar with Tailwind classes.
const state = computed(() => effectiveOpen.value ? "expanded" : "collapsed")

provideSidebarContext({
  state,
  open: effectiveOpen,
  setOpen,
  isMobile,
  openMobile,
  setOpenMobile,
  toggleSidebar,
  autoCollapsed,
})
</script>

<template>
  <TooltipProvider :delay-duration="0">
    <div
      data-slot="sidebar-wrapper"
      :style="{
        '--sidebar-width': SIDEBAR_WIDTH,
        '--sidebar-width-icon': SIDEBAR_WIDTH_ICON,
      }"
      :class="cn('group/sidebar-wrapper has-data-[variant=inset]:bg-sidebar flex min-h-svh w-full', props.class)"
      v-bind="$attrs"
    >
      <slot />
    </div>
  </TooltipProvider>
</template>
