<script setup lang="ts">
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarMenu,
  SidebarMenuBadge,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarRail,
} from '@/components/ui/sidebar'
import type { SidebarProps } from "@/components/ui/sidebar"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuSub,
  DropdownMenuSubContent,
  DropdownMenuSubTrigger,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar'
import { useColorMode, useIntervalFn } from '@vueuse/core'
import { ChevronsUpDown, LogOut, Settings, UserRound, Moon, Sun, Languages, Check, BookOpen, Users } from '@lucide/vue'
import { APP_NAV, isNavItemActive } from '@/lib/appNav'

const props = withDefaults(defineProps<SidebarProps>(), {
  collapsible: "icon",
})

const route = useRoute()
const { t, locale, locales, setLocale } = useI18n()
const { user, logout } = useAuth()
const router = useRouter()
const colorMode = useColorMode()
const { openQuickGuide } = useOnboardingGuide()
const toggleColorMode = () => {
  colorMode.value = colorMode.value === 'dark' ? 'light' : 'dark'
}

// 待审核的导入数;识别在后台完成,用户不在导入页时也要看得到。
const { reviewCount: importReviewCount, refreshSummary: refreshImportSummary } = useImportQueue()
const { teams, refreshTeams } = useTeams()
const { listCompositionsByOwner } = useCompositions()
const hasSharedWithMe = ref(false)
const showCollabNav = computed(() => teams.value.length > 0 || hasSharedWithMe.value)

useIntervalFn(() => { if (user.value) refreshImportSummary() }, 30_000)
watch(user, async (current) => {
  if (!current) return
  refreshImportSummary()
  try {
    await refreshTeams()
    const shared = await listCompositionsByOwner('shared-with-me')
    hasSharedWithMe.value = shared.length > 0
  } catch {
    // 非阻塞降级
  }
}, { immediate: true })

const handleLogout = () => {
  logout()
  router.push('/login')
}
</script>

<template>
  <Sidebar v-bind="props">
    <SidebarContent class="qb-scroll gap-5 pt-13 pb-3">
      <SidebarGroup v-for="group in APP_NAV" :key="group.key" class="py-0">
        <!-- 题库导航组头：内嵌题库选择器（仅作用于该组页面），替代原顶部全局选择器 -->
        <SidebarMenu v-if="group.header === 'subject-selector'" class="mb-1">
          <SidebarMenuItem>
            <SubjectSelector
              variant="group-header"
              :group-label="group.labelKey ? t(group.labelKey) : undefined"
            />
          </SidebarMenuItem>
        </SidebarMenu>
        <SidebarGroupLabel v-else-if="group.labelKey">{{ t(group.labelKey) }}</SidebarGroupLabel>
        <SidebarGroupContent>
          <SidebarMenu>
            <template v-for="item in group.items" :key="item.key">
              <!-- 单人模式降噪：无团队且无“与我共享”稿件时隐藏“与我共享”入口 -->
              <SidebarMenuItem v-if="!(item.key === 'shared-with-me' && !showCollabNav)">
                <SidebarMenuButton as-child :is-active="isNavItemActive(item, route.path)" :tooltip="t(item.labelKey)">
                  <NuxtLink :to="item.to">
                    <component :is="item.icon" />
                    <span>{{ t(item.labelKey) }}</span>
                  </NuxtLink>
                </SidebarMenuButton>
                <SidebarMenuBadge
                  v-if="item.key === 'imports' && importReviewCount"
                  :title="t('nav.importReviewBadge', { count: importReviewCount })"
                >
                  {{ importReviewCount }}
                </SidebarMenuBadge>
              </SidebarMenuItem>
            </template>
            <!-- 组稿工作台末尾分组列出用户所在的全部团队；关联题库团队以题库命名，需标注来源避免误认为题库 -->
            <template v-if="group.key === 'compositions' && teams.length">
              <li class="px-2.5 pt-2 pb-1 text-caption text-muted-foreground group-data-[collapsible=icon]:hidden">
                {{ t('nav.teams') }}
              </li>
              <SidebarMenuItem v-for="team in teams" :key="`team-${team.id}`">
                <SidebarMenuButton
                  as-child
                  :is-active="route.path === `/compositions/team/${team.id}`"
                  :tooltip="team.is_legacy ? `${team.name} · ${t('teams.legacyBadge')}` : team.name"
                >
                  <NuxtLink :to="`/compositions/team/${team.id}`">
                    <Users />
                    <span :class="team.is_legacy && 'pr-12'">{{ team.name }}</span>
                  </NuxtLink>
                </SidebarMenuButton>
                <SidebarMenuBadge v-if="team.is_legacy" class="bg-transparent font-normal text-muted-foreground">
                  {{ t('teams.legacyShortBadge') }}
                </SidebarMenuBadge>
              </SidebarMenuItem>
            </template>
          </SidebarMenu>
        </SidebarGroupContent>
      </SidebarGroup>
    </SidebarContent>
    <SidebarFooter class="gap-1 border-t border-sidebar-border">
      <SidebarMenu>
        <LanShareDialog />
      </SidebarMenu>

      <SidebarMenu>
        <SidebarMenuItem class="flex items-center gap-1 group-data-[collapsible=icon]:flex-col">
          <DropdownMenu>
            <DropdownMenuTrigger as-child>
              <SidebarMenuButton class="min-w-0 flex-1 data-[state=open]:bg-black/5 dark:data-[state=open]:bg-white/6">
                <Avatar class="size-6 rounded-full">
                  <AvatarImage :src="user?.avatar_url || ''" :alt="user?.username" />
                  <AvatarFallback class="rounded-full text-caption">{{ user?.username?.slice(0, 2).toUpperCase() }}</AvatarFallback>
                </Avatar>
                <span class="min-w-0 flex-1 truncate font-medium">{{ user?.full_name || user?.username }}</span>
                <ChevronsUpDown class="ml-auto size-4! text-muted-foreground!" />
              </SidebarMenuButton>
            </DropdownMenuTrigger>
            <DropdownMenuContent class="min-w-56" side="top" align="start" :side-offset="4">
              <DropdownMenuLabel class="font-normal">
                <div class="truncate font-medium">{{ user?.full_name || user?.username }}</div>
                <div class="truncate text-footnote text-muted-foreground">{{ user?.username }}</div>
              </DropdownMenuLabel>
              <DropdownMenuSeparator />
              <DropdownMenuItem @click="router.push('/settings/account')">
                <UserRound class="mr-2 size-4" />
                {{ t('settings.nav.account') }}
              </DropdownMenuItem>
              <DropdownMenuItem @click="router.push('/settings')">
                <Settings class="mr-2 size-4" />
                {{ t('toolbar.settings') }}
              </DropdownMenuItem>
              <DropdownMenuItem @click="openQuickGuide">
                <BookOpen class="mr-2 size-4" />
                {{ t('quickGuide.menuLabel') }}
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem @click="toggleColorMode">
                <component :is="colorMode === 'dark' ? Sun : Moon" class="mr-2 size-4" />
                {{ colorMode === 'dark' ? t('userMenu.lightMode') : t('userMenu.darkMode') }}
              </DropdownMenuItem>
              <DropdownMenuSub>
                <DropdownMenuSubTrigger>
                  <Languages class="mr-2 size-4" />
                  {{ t('language.label') }}
                </DropdownMenuSubTrigger>
                <DropdownMenuSubContent>
                  <DropdownMenuItem v-for="l in locales" :key="l.code" @click="setLocale(l.code)">
                    <Check class="mr-2 size-4" :class="l.code === locale ? 'opacity-100' : 'opacity-0'" />
                    {{ l.name }}
                  </DropdownMenuItem>
                </DropdownMenuSubContent>
              </DropdownMenuSub>
              <DropdownMenuSeparator />
              <DropdownMenuItem @click="handleLogout">
                <LogOut class="mr-2 size-4" />
                {{ t('userMenu.logout') }}
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
          <SidebarMenuButton
            as-child
            class="size-8 shrink-0 justify-center p-0!"
            :is-active="route.path.startsWith('/settings')"
            :tooltip="t('toolbar.settings')"
          >
            <NuxtLink to="/settings" :aria-label="t('toolbar.settings')">
              <Settings class="size-4! text-muted-foreground!" />
            </NuxtLink>
          </SidebarMenuButton>
        </SidebarMenuItem>
      </SidebarMenu>
    </SidebarFooter>
    <SidebarRail />
  </Sidebar>
</template>
