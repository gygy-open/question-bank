<script setup lang="ts">
import { SidebarProvider, SidebarInset } from '~/components/ui/sidebar'
import AppSidebar from '~/components/AppSidebar.vue'
import ChatSidePanel from '~/components/chat/ChatSidePanel.vue'
import SidebarToggle from '~/components/SidebarToggle.vue'
import CommandPalette from '~/components/CommandPalette.vue'
import QuickGuideDialog from '~/components/QuickGuideDialog.vue'
import DesktopUpdateOverlay from '~/components/DesktopUpdateOverlay.vue'
import { INSPECTOR_TARGET_ID, PAGE_TOOLBAR_KEY, TOOLBAR_TARGET_ID } from '@/composables/useRightPane'
import { toast } from 'vue-sonner'
import { useLocalStorage, useSessionStorage, useWindowSize } from '@vueuse/core'

const { t } = useI18n()
const { fetchUser, token, user } = useAuth()
const { hasSubjects } = useSubjectContext()
const {
  state: updateState,
  check: checkUpdate,
  fetchUpdaterStatus,
  openReleaseNotesDialog,
  consumeJustUpdatedVersion,
} = useUpdateCheck()
const ignoredVersion = useLocalStorage('ignored-update-version', '')
const hasPrompted = useSessionStorage('update-prompted', false)

// 按可用宽度逐级收起:窄屏常驻图标栏;中等宽度打开右侧栏时让出侧栏宽度。
const { width } = useWindowSize()
const rightPane = useRightPane()
const route = useRoute()
// Document pages (definePageMeta({ documentLayout: true })) give the canvas the full width.
const autoCollapseSidebar = computed(() =>
  !!route.meta.documentLayout || width.value < 1280 || (width.value < 1440 && rightPane.isOpen.value),
)

// 普通用户未被分配任何学科时的空状态提示(管理员不受限)。
const showNoSubjectHint = computed(
  () => !!token.value && !user.value?.is_superuser && !hasSubjects.value,
)

onMounted(async () => {
  // 学科上下文已由 auth.global.ts 中间件在进入本布局前初始化完毕
  if (token.value) {
    await fetchUser()
  }
  // 让所有登录用户都能检查更新，以便进行对应权限的弹窗提示
  await checkUpdate()

  // 刚完成桌面端自动更新重启时给出明确成功提示。
  const justUpdated = consumeJustUpdatedVersion()
  if (justUpdated) {
    toast.success(t('layout.update.updatedSuccess', { version: justUpdated }))
  }

  // 若本机桌面端有进行中或已就绪的更新下载，自动续接状态卡片。
  if (user.value?.is_superuser && updateState.value.desktopUpdaterSupported) {
    await fetchUpdaterStatus()
  }

  const latest = updateState.value.latest
  if (updateState.value.hasUpdate && latest !== ignoredVersion.value && !hasPrompted.value) {
    hasPrompted.value = true

    if (user.value?.is_superuser) {
      // 管理员提示更新步骤与更新内容弹窗
      toast.info(t('layout.update.adminTitle', { version: latest }), {
        description: t('layout.update.adminDescription', { current: updateState.value.current }),
        // 带操作按钮的更新提示需用户手动处理，不自动消失
        duration: Infinity,
        closeButton: true,
        action: {
          label: t('layout.update.viewNotes'),
          onClick: () => {
            openReleaseNotesDialog()
          },
        },
        cancel: {
          label: t('layout.update.ignore'),
          onClick: () => {
            ignoredVersion.value = latest
          }
        }
      })
    } else {
      // 普通用户仅提示联系管理员
      toast.info(t('layout.update.userTitle', { version: latest }), {
        description: t('layout.update.userDescription', { current: updateState.value.current }),
        duration: Infinity,
        closeButton: true,
        cancel: {
          label: t('layout.update.acknowledge'),
          onClick: () => {
            ignoredVersion.value = latest
          }
        }
      })
    }
  }
})
useGlobalShortcuts()
provide(PAGE_TOOLBAR_KEY, true)

// The window doesn't scroll: the content column and the inspector each scroll on their own (like Mail / Finder panes).
// The router only restores window scroll, so remember the content column's position per page here.
const contentScroller = ref<HTMLElement | null>(null)
const scrollPositions = new Map<string, number>()
const router = useRouter()
const removeBefore = router.beforeEach((to, from) => {
  if (to.path !== from.path && contentScroller.value) scrollPositions.set(from.path, contentScroller.value.scrollTop)
})
const removeAfter = router.afterEach((to, from) => {
  if (to.path === from.path) return
  nextTick(() => {
    if (contentScroller.value) contentScroller.value.scrollTop = scrollPositions.get(to.path) ?? 0
  })
})
onBeforeUnmount(() => { removeBefore(); removeAfter() })
</script>

<template>
  <SidebarProvider :auto-collapse="autoCollapseSidebar">
    <SidebarToggle />
    <CommandPalette />
    <QuickGuideDialog />
    <DesktopUpdateOverlay />
    <AppSidebar />
    <SidebarInset class="h-svh min-w-0 overflow-hidden">
      <!-- Page area: the page toolbar spans the content and its inspector; global surfaces (sidebar, AI) run full height. -->
      <div :id="TOOLBAR_TARGET_ID" class="relative z-20 shrink-0" />
      <div
        v-if="showNoSubjectHint"
        class="m-4 rounded-md border border-warning/30 bg-warning-soft px-4 py-3 text-sm text-warning-soft-foreground"
      >
        {{ t('layout.noSubjectHint') }}
      </div>
      <div class="flex min-h-0 flex-1">
        <div ref="contentScroller" data-page-scroller class="qb-scroll flex min-w-0 flex-1 flex-col overflow-y-auto [scrollbar-gutter:stable]"><slot /></div>
        <!-- The active page's inspector: part of the page, below its toolbar. -->
        <aside
          v-show="rightPane.inspectorShown.value"
          :id="INSPECTOR_TARGET_ID"
          :aria-label="t('rightPane.inspector')"
          class="qb-scroll w-80 shrink-0 overflow-y-auto border-l border-border/60 bg-background"
        />
      </div>
    </SidebarInset>
    <ChatSidePanel />
  </SidebarProvider>
</template>
