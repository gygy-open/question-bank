<script setup lang="ts">
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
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
import UserProfileDialog from '~/components/UserProfileDialog.vue'
import ChangePasswordDialog from '~/components/ChangePasswordDialog.vue'
import { useColorMode, useIntervalFn } from '@vueuse/core'
import { ChevronsUpDown, LogOut, Settings, User, Users, Library, KeyRound, Activity, Info, Moon, Sun, Languages, Check } from '@lucide/vue'
import { APP_NAV, isNavItemActive } from '@/lib/appNav'

const props = withDefaults(defineProps<SidebarProps>(), {
  collapsible: "icon",
})

const route = useRoute()
const { t, locale, locales, setLocale } = useI18n()
const { user, logout } = useAuth()
const { isAdmin, isManagerSomewhere, canViewActivityLogs } = usePermissions()
const router = useRouter()
const isProfileOpen = ref(false)
const isChangePasswordOpen = ref(false)
const colorMode = useColorMode()
const toggleColorMode = () => {
  colorMode.value = colorMode.value === 'dark' ? 'light' : 'dark'
}

// 待审核的导入数;识别在后台完成,用户不在导入页时也要看得到。
const { reviewCount: importReviewCount, refreshSummary: refreshImportSummary } = useImportQueue()
useIntervalFn(() => { if (user.value) refreshImportSummary() }, 30_000)
watch(user, (current) => { if (current) refreshImportSummary() }, { immediate: true })

// 管理入口在设置中心落地前暂放用户菜单。
const showManage = computed(() => isAdmin.value || isManagerSomewhere.value)

const handleLogout = () => {
  logout()
  router.push('/login')
}
</script>

<template>
  <Sidebar v-bind="props">
    <SidebarHeader class="gap-0 pt-13">
      <SidebarMenu>
        <SidebarMenuItem>
          <SubjectSelector />
        </SidebarMenuItem>
      </SidebarMenu>
    </SidebarHeader>
    <SidebarContent class="gap-5 pb-3">
      <SidebarGroup v-for="group in APP_NAV" :key="group.key" class="py-0">
        <SidebarGroupLabel v-if="group.labelKey">{{ t(group.labelKey) }}</SidebarGroupLabel>
        <SidebarGroupContent>
          <SidebarMenu>
            <SidebarMenuItem v-for="item in group.items" :key="item.key">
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
              <DropdownMenuItem @click="isProfileOpen = true">
                <User class="mr-2 size-4" />
                {{ t('userMenu.profile') }}
              </DropdownMenuItem>
              <DropdownMenuItem @click="isChangePasswordOpen = true">
                <KeyRound class="mr-2 size-4" />
                {{ t('userMenu.changePassword') }}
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
              <template v-if="showManage">
                <DropdownMenuSeparator />
                <DropdownMenuLabel class="text-footnote font-semibold text-muted-foreground">{{ t('nav.manage') }}</DropdownMenuLabel>
                <DropdownMenuItem v-if="isAdmin" @click="router.push('/users')">
                  <Users class="mr-2 size-4" />
                  {{ t('nav.users') }}
                </DropdownMenuItem>
                <DropdownMenuItem @click="router.push('/subjects')">
                  <Library class="mr-2 size-4" />
                  {{ t('nav.subjects') }}
                </DropdownMenuItem>
                <DropdownMenuItem v-if="canViewActivityLogs" @click="router.push('/activity-logs')">
                  <Activity class="mr-2 size-4" />
                  {{ t('nav.activityLogs') }}
                </DropdownMenuItem>
              </template>
              <DropdownMenuSeparator />
              <DropdownMenuItem @click="router.push('/about')">
                <Info class="mr-2 size-4" />
                {{ t('userMenu.about') }}
              </DropdownMenuItem>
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
    <UserProfileDialog v-model:open="isProfileOpen" />
    <ChangePasswordDialog v-model:open="isChangePasswordOpen" />
  </Sidebar>
</template>
