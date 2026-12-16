<script setup lang="ts">
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { SidebarMenuButton, useSidebar } from '@/components/ui/sidebar'
import { ChevronsUpDown, AlertTriangle, Info, Check, Library } from '@lucide/vue'
import { toast } from 'vue-sonner'

const props = withDefaults(defineProps<{
  /** group-header: 嵌入侧边栏“题库”组头；inline: 用于设置中心等紧凑切换场景。 */
  variant?: 'group-header' | 'inline'
  /** 组头模式下展示的分组标题（如“题库”）。 */
  groupLabel?: string
}>(), {
  variant: 'group-header',
})

const { t } = useI18n()

const { currentSubject, subjects, hasSubjects, setSubject } = useSubjectContext()
const { isAdmin } = usePermissions()
const router = useRouter()
const { state } = useSidebar()

const selectSubject = async (id: number) => {
  try {
    await setSubject(id)
  } catch {
    toast.error(t('subjectSelector.switchFailed'))
  }
}

const goCreateSubject = () => router.push('/settings/subjects?create=true')
</script>

<template>
  <!-- 设置页等紧凑内联模式 -->
  <DropdownMenu v-if="props.variant === 'inline' && hasSubjects">
    <DropdownMenuTrigger as-child>
      <button
        type="button"
        :aria-label="t('subjectSelector.switch')"
        class="inline-flex h-8 max-w-56 items-center gap-1.5 rounded-full border border-border bg-background px-2.5 text-callout font-medium text-foreground transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring"
      >
        <SubjectAvatar v-if="currentSubject" :id="currentSubject.id" :name="currentSubject.name" :icon="currentSubject.icon" :color="currentSubject.color" size="sm" />
        <Library v-else class="size-3.5 shrink-0 text-muted-foreground" />
        <span class="min-w-0 flex-1 truncate">{{ currentSubject?.name || t('subjectSelector.select') }}</span>
        <ChevronsUpDown class="size-3.5 shrink-0 text-muted-foreground" />
      </button>
    </DropdownMenuTrigger>
    <DropdownMenuContent class="min-w-52 rounded-lg" side="bottom" align="end" :side-offset="4">
      <DropdownMenuItem v-for="s in subjects" :key="s.id" @click="selectSubject(s.id)">
        <SubjectAvatar :id="s.id" :name="s.name" :icon="s.icon" :color="s.color" size="sm" class="mr-2" />
        <span class="min-w-0 flex-1 truncate">{{ s.name }}</span>
        <Check v-if="s.id === currentSubject?.id" class="ml-2 size-4 shrink-0 text-muted-foreground" />
      </DropdownMenuItem>
    </DropdownMenuContent>
  </DropdownMenu>

  <!-- 侧边栏“题库”导航组头模式：展开态显示组标签+当前题库，折叠态显示 SubjectAvatar -->
  <DropdownMenu v-else-if="hasSubjects">
    <DropdownMenuTrigger as-child>
      <SidebarMenuButton
        :tooltip="currentSubject?.name || t('subjectSelector.switch')"
        :aria-label="t('subjectSelector.switch')"
        class="h-8 px-2 data-[state=open]:bg-sidebar-accent data-[state=open]:text-sidebar-accent-foreground"
      >
        <SubjectAvatar v-if="currentSubject" :id="currentSubject.id" :name="currentSubject.name" :icon="currentSubject.icon" :color="currentSubject.color" size="sm" />
        <div v-else class="flex size-5 shrink-0 items-center justify-center rounded-md bg-muted text-muted-foreground">
          <Library class="size-3" />
        </div>
        <span v-if="props.groupLabel" class="shrink-0 text-caption font-medium text-muted-foreground">
          {{ props.groupLabel }}
        </span>
        <span class="min-w-0 flex-1 truncate text-callout font-semibold">
          {{ currentSubject?.name || t('subjectSelector.select') }}
        </span>
        <ChevronsUpDown class="ml-auto size-3.5 shrink-0 text-muted-foreground" />
      </SidebarMenuButton>
    </DropdownMenuTrigger>
    <DropdownMenuContent
      class="w-(--radix-dropdown-menu-trigger-width) min-w-56 rounded-lg"
      :side="state === 'collapsed' ? 'right' : 'bottom'"
      align="start"
      :side-offset="4"
    >
      <DropdownMenuItem v-for="s in subjects" :key="s.id" @click="selectSubject(s.id)">
        <SubjectAvatar :id="s.id" :name="s.name" :icon="s.icon" :color="s.color" size="sm" class="mr-2" />
        <span class="min-w-0 flex-1 truncate">{{ s.name }}</span>
        <Check v-if="s.id === currentSubject?.id" class="ml-2 size-4 shrink-0 text-muted-foreground" />
      </DropdownMenuItem>
    </DropdownMenuContent>
  </DropdownMenu>

  <!-- 管理员且系统尚无题库：引导创建第一个题库 -->
  <SidebarMenuButton
    v-else-if="props.variant !== 'inline' && isAdmin"
    :tooltip="t('subjectSelector.createFirst')"
    :aria-label="t('subjectSelector.createFirst')"
    class="h-8 px-2 text-destructive hover:bg-destructive/10 hover:text-destructive"
    @click="goCreateSubject"
  >
    <div class="flex size-5 shrink-0 items-center justify-center rounded-md border border-destructive/50 bg-destructive/10">
      <AlertTriangle class="size-3" />
    </div>
    <span class="min-w-0 flex-1 truncate text-callout font-semibold">{{ t('subjectSelector.createFirst') }}</span>
  </SidebarMenuButton>

  <!-- 普通用户未被分配题库：提示联系管理员（无创建权限） -->
  <SidebarMenuButton
    v-else-if="props.variant !== 'inline'"
    :tooltip="t('subjectSelector.noneAvailable')"
    :aria-label="t('subjectSelector.noneAvailable')"
    class="h-8 px-2 text-muted-foreground"
  >
    <div class="flex size-5 shrink-0 items-center justify-center rounded-md border bg-muted">
      <Info class="size-3" />
    </div>
    <span class="min-w-0 flex-1 truncate text-callout font-medium">{{ t('subjectSelector.noneAvailable') }}</span>
  </SidebarMenuButton>
</template>
