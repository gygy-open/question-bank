<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import {
  BookOpen, Bookmark, ChevronDown, Filter, FolderHeart, Hash, Images, Inbox, LayoutDashboard, LayoutGrid, List,
  Lock, PanelLeftClose, PanelLeftOpen, PanelRight, Plus, Quote, Search, Send, Settings, Star, Tags, Trash2, Users, Wifi, X,
} from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Kbd, KbdGroup } from '@/components/ui/kbd'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import {
  CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList, CommandShortcut,
} from '@/components/ui/command'
import AiMascot from '@/components/chat/AiMascot.vue'
import DesignShell from '../components/DesignShell.vue'
import SegmentedControl from '../components/SegmentedControl.vue'
import StatusGlyph from '../components/StatusGlyph.vue'
import DifficultyBars from '../components/DifficultyBars.vue'

interface Book { id: number; title: string; author: string; status: 'reading' | 'done' | 'want'; rating: number; tags: string[]; progress: number; hue: number; updated: string; difficulty: number }

const tagColors: Record<string, string> = { 小说: '#e5484d', 日本: '#12a594', 魔幻现实: '#8e4ec6', 历史: '#f5a524', 中国: '#e54666', 科幻: '#3e63dd', 童话: '#ffb224', 设计: '#7c66dc' }

const books = ref<Book[]>([
  { id: 1, title: '挪威的森林', author: '村上春树', status: 'reading', rating: 4, tags: ['小说', '日本'], progress: 62, hue: 150, updated: '10 分钟前', difficulty: 3 },
  { id: 2, title: '百年孤独', author: '加西亚·马尔克斯', status: 'done', rating: 5, tags: ['小说', '魔幻现实'], progress: 100, hue: 30, updated: '昨天', difficulty: 5 },
  { id: 3, title: '人类简史', author: '尤瓦尔·赫拉利', status: 'reading', rating: 4, tags: ['历史'], progress: 35, hue: 210, updated: '2 天前', difficulty: 4 },
  { id: 4, title: '活着', author: '余华', status: 'done', rating: 5, tags: ['小说', '中国'], progress: 100, hue: 0, updated: '3 天前', difficulty: 2 },
  { id: 5, title: '三体', author: '刘慈欣', status: 'reading', rating: 5, tags: ['科幻'], progress: 18, hue: 260, updated: '上周', difficulty: 4 },
  { id: 6, title: '小王子', author: '圣埃克苏佩里', status: 'want', rating: 0, tags: ['童话'], progress: 0, hue: 45, updated: '上周', difficulty: 1 },
  { id: 7, title: '设计中的设计', author: '原研哉', status: 'want', rating: 0, tags: ['设计'], progress: 0, hue: 190, updated: '11 月 28 日', difficulty: 3 },
  { id: 8, title: '海边的卡夫卡', author: '村上春树', status: 'done', rating: 4, tags: ['小说', '日本'], progress: 100, hue: 175, updated: '11 月 20 日', difficulty: 3 },
])

const statusMeta = {
  reading: { label: '在读', glyph: 'progress', text: 'text-(--info)' },
  done: { label: '读完', glyph: 'done', text: 'text-(--success)' },
  want: { label: '想读', glyph: 'todo', text: 'text-muted-foreground' },
} as const

const nav = [
  { items: [{ id: 'overview', label: '概览', icon: LayoutDashboard }, { id: 'inbox', label: '收件箱', icon: Inbox, badge: 3 }] },
  { title: '资料库', items: [{ id: 'books', label: '书籍', icon: BookOpen }, { id: 'quotes', label: '摘录', icon: Quote }, { id: 'images', label: '图片', icon: Images }] },
  { title: '书单', items: [{ id: 'shared', label: '共享书单', icon: Users }, { id: 'private', label: '私人书单', icon: Lock }] },
  { title: '分类', items: [{ id: 'topics', label: '主题', icon: Hash }, { id: 'tags', label: '标签', icon: Tags }] },
]
const activeNav = ref('books')

const view = ref<'list' | 'grid'>('list')
const keyword = ref('')
const chips = ref<{ key: string; label: string }[]>([{ key: 'author', label: '作者：村上春树' }])
const filtered = computed(() => books.value.filter(b =>
  (!keyword.value || b.title.includes(keyword.value) || b.author.includes(keyword.value))
  && (!chips.value.some(c => c.key === 'author') || b.author === '村上春树')
  && (!chips.value.some(c => c.key === 'status') || b.status === 'reading'),
))
function toggleReadingChip() {
  if (chips.value.some(c => c.key === 'status')) chips.value = chips.value.filter(c => c.key !== 'status')
  else chips.value.push({ key: 'status', label: '状态：在读' })
}

const selected = ref<Set<number>>(new Set())
const focusedId = ref<number | null>(1)
const focused = computed(() => books.value.find(b => b.id === focusedId.value) ?? null)
function toggleSelect(id: number, v: boolean | 'indeterminate') {
  const next = new Set(selected.value)
  if (v === true) next.add(id)
  else next.delete(id)
  selected.value = next
}
const allSelected = computed(() => filtered.value.length > 0 && filtered.value.every(b => selected.value.has(b.id)))
function toggleAll(v: boolean | 'indeterminate') {
  selected.value = v === true ? new Set(filtered.value.map(b => b.id)) : new Set()
}

function deleteSelected() {
  const ids = selected.value
  const removed = books.value.filter(b => ids.has(b.id))
  books.value = books.value.filter(b => !ids.has(b.id))
  selected.value = new Set()
  if (focusedId.value && ids.has(focusedId.value)) focusedId.value = null
  toast.success(`已将 ${removed.length} 本书移到最近删除`, {
    action: {
      label: '撤销',
      onClick: () => {
        books.value = [...books.value, ...removed].sort((a, b) => a.id - b.id)
        toast('已恢复，什么都没丢', { duration: 2500 })
      },
    },
  })
}
function addToList() {
  toast.success(`已把 ${selected.value.size} 本书加入“寒假书单”`, { action: { label: '查看书单', onClick: () => {} } })
  selected.value = new Set()
}

const pane = ref<'inspector' | 'ai' | null>('inspector')
const paneTab = computed({
  get: () => pane.value ?? 'inspector',
  set: (v: 'inspector' | 'ai') => { pane.value = v },
})
const aiThinking = ref(false)
const aiMessages = ref([
  { role: 'ai', text: '你最近在读《挪威的森林》，已经读到 62%。需要我帮你整理这几章的摘录吗？' },
])
const aiInput = ref('')
function sendAi() {
  if (!aiInput.value.trim()) return
  aiMessages.value.push({ role: 'user', text: aiInput.value })
  aiInput.value = ''
  aiThinking.value = true
  setTimeout(() => {
    aiThinking.value = false
    aiMessages.value.push({ role: 'ai', text: '好的，我从第 1–6 章整理出 9 条摘录，按人物分了组。你可以在“摘录”里查看，也可以直接撤销。' })
  }, 1400)
}

const lanSharing = ref(true)
const sidebarOpen = ref(true)
const commandOpen = ref(false)
function onKey(e: KeyboardEvent) {
  const mod = e.metaKey || e.ctrlKey
  if (mod && e.key.toLowerCase() === 'k') { e.preventDefault(); commandOpen.value = !commandOpen.value }
  if (mod && e.altKey && e.code === 'KeyI') { e.preventDefault(); pane.value = pane.value === 'inspector' ? null : 'inspector' }
}
onMounted(() => window.addEventListener('keydown', onKey))
onBeforeUnmount(() => window.removeEventListener('keydown', onKey))
function runCommand(fn: () => void) { commandOpen.value = false; fn() }

watch(focusedId, (id) => { if (id != null && pane.value === null) pane.value = 'inspector' })
</script>

<template>
  <DesignShell full-bleed>
    <div class="relative flex h-[calc(100svh-3rem)] w-full overflow-hidden">
      <!-- 侧栏按钮：固定在左上角，展开/收起时屏幕位置不变 -->
      <button
        type="button"
        class="absolute top-3 left-3 z-30 flex size-7 items-center justify-center hig-capsule text-muted-foreground hover:bg-black/5 hover:text-foreground dark:hover:bg-white/8"
        :aria-label="sidebarOpen ? '隐藏侧栏' : '显示侧栏'"
        :aria-expanded="sidebarOpen"
        :title="sidebarOpen ? '隐藏侧栏（⌃⌘S）' : '显示侧栏（⌃⌘S）'"
        @click="sidebarOpen = !sidebarOpen"
      >
        <component :is="sidebarOpen ? PanelLeftClose : PanelLeftOpen" class="size-4" />
      </button>
      <!-- 侧栏：只放目的地 -->
      <aside v-if="sidebarOpen" class="hig-material-sidebar flex w-60 shrink-0 flex-col border-r border-(--sidebar-border)">
        <div class="h-13 shrink-0" />
        <div class="px-3 pb-3">
          <button type="button" class="flex w-full items-center gap-2.5 rounded-lg p-1.5 text-left hover:bg-black/5 dark:hover:bg-white/5">
            <span class="flex size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground"><Bookmark class="size-4" /></span>
            <span class="min-w-0 flex-1">
              <span class="block truncate hig-callout font-semibold">我的书架</span>
              <span class="block hig-caption text-muted-foreground">当前上下文</span>
            </span>
            <ChevronDown class="size-4 text-muted-foreground" />
          </button>
        </div>
        <nav class="flex-1 overflow-y-auto px-3 pb-3">
          <div v-for="(g, gi) in nav" :key="gi" class="hig-nav-section">
            <div v-if="g.title" class="hig-nav-label">{{ g.title }}</div>
            <button
              v-for="it in g.items"
              :key="it.id"
              type="button"
              class="hig-nav-item transition-colors"
              :class="activeNav === it.id ? 'is-active' : 'hover:bg-black/5 dark:hover:bg-white/6'"
              @click="activeNav = it.id"
            >
              <component :is="it.icon" class="size-[18px]" :stroke-width="1.75" :class="activeNav === it.id ? '' : 'text-(--tint)'" />
              <span class="flex-1 text-left">{{ it.label }}</span>
              <span v-if="'badge' in it && it.badge" class="rounded-full bg-primary px-1.5 hig-caption font-semibold text-primary-foreground tabular-nums">{{ it.badge }}</span>
            </button>
          </div>
        </nav>
        <div class="space-y-1 border-t border-(--sidebar-border) p-3">
          <button
            type="button"
            class="flex h-8 w-full items-center gap-2 rounded-md px-2 hig-callout hover:bg-black/5 dark:hover:bg-white/5"
            :title="lanSharing ? '局域网内的设备可以访问你的书架，点击停止共享' : '点击开始在局域网共享'"
            @click="lanSharing = !lanSharing"
          >
            <span class="relative flex size-2">
              <span v-if="lanSharing" class="absolute inset-0 animate-ping rounded-full bg-(--success) opacity-60" />
              <span class="relative size-2 rounded-full" :class="lanSharing ? 'bg-(--success)' : 'bg-muted-foreground/40'" />
            </span>
            <Wifi class="size-4 text-muted-foreground" />
            <span class="flex-1 text-left">{{ lanSharing ? '局域网共享中' : '局域网共享已关闭' }}</span>
          </button>
          <div class="flex items-center gap-2 rounded-md p-1.5">
            <span class="flex size-7 items-center justify-center rounded-full bg-linear-to-br from-amber-300 to-rose-400 hig-caption font-semibold text-white">林</span>
            <span class="flex-1 truncate hig-callout font-medium">林小满</span>
            <a href="/design/settings" class="flex size-7 items-center justify-center rounded-md text-muted-foreground hover:bg-black/5 hover:text-foreground dark:hover:bg-white/5" aria-label="设置"><Settings class="size-4" /></a>
          </div>
        </div>
      </aside>

      <!-- 内容区 -->
      <section class="relative flex min-w-0 flex-1 flex-col">
        <div class="min-h-0 flex-1 overflow-y-auto">
          <header class="hig-material sticky top-0 z-20 flex h-13 items-center gap-2 border-b pr-5" :class="sidebarOpen ? 'pl-5' : 'pl-12'">
            <div class="min-w-0">
              <div class="hig-headline leading-tight">书籍</div>
              <div class="hig-caption text-muted-foreground tabular-nums">共 {{ books.length }} 本 · 显示 {{ filtered.length }} 本</div>
            </div>
            <div class="ml-auto flex items-center gap-1.5">
              <div class="relative w-60">
                <Search class="absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
                <input v-model="keyword" class="hig-capsule h-8 w-full bg-muted pr-14 pl-8 hig-callout outline-none placeholder:text-muted-foreground focus:bg-background focus:ring-3 focus:ring-ring/50" placeholder="搜索书名或作者">
                <button type="button" class="absolute top-1/2 right-2 -translate-y-1/2" aria-label="打开命令面板" @click="commandOpen = true">
                  <KbdGroup><Kbd>⌘</Kbd><Kbd>K</Kbd></KbdGroup>
                </button>
              </div>
              <Button variant="ghost" size="icon-sm" aria-label="只看在读" :class="chips.some(c => c.key === 'status') ? 'text-(--tint)' : ''" @click="toggleReadingChip"><Filter /></Button>
              <SegmentedControl v-model="view" size="sm" :options="[{ value: 'list', icon: List, ariaLabel: '列表' }, { value: 'grid', icon: LayoutGrid, ariaLabel: '网格' }]" />
              <Button size="sm" class="ml-1.5"><Plus />添加书籍</Button>
              <Button variant="ghost" size="icon-sm" aria-label="检查器（⌥⌘I）" title="检查器（⌥⌘I）" :class="pane === 'inspector' ? 'bg-accent' : ''" @click="pane = pane === 'inspector' ? null : 'inspector'"><PanelRight /></Button>
              <Button variant="ghost" size="icon-sm" aria-label="AI 助手" title="AI 助手" :class="pane === 'ai' ? 'bg-accent' : ''" @click="pane = pane === 'ai' ? null : 'ai'"><AiMascot class="size-5 text-(--tint)" :thinking="aiThinking" /></Button>
            </div>
          </header>

          <div v-if="chips.length" class="flex flex-wrap items-center gap-2 px-5 pt-4">
            <span v-for="c in chips" :key="c.key" class="hig-rise inline-flex h-7 items-center gap-1 rounded-full bg-(--tint-soft) pr-1 pl-3 hig-callout text-(--tint-soft-foreground)">
              {{ c.label }}
              <button type="button" class="flex size-5 items-center justify-center rounded-full hover:bg-(--tint)/15" :aria-label="`移除 ${c.label}`" @click="chips = chips.filter(x => x.key !== c.key)"><X class="size-3" /></button>
            </span>
            <button type="button" class="hig-callout text-muted-foreground hover:text-foreground" @click="chips = []">清除全部</button>
          </div>

          <div class="px-5 pt-4 pb-28">
            <div v-if="!filtered.length" class="flex flex-col items-center py-20 text-center">
              <Search class="size-8 text-muted-foreground/50" />
              <div class="mt-3 hig-headline">没有符合条件的书</div>
              <p class="mt-1 hig-callout text-muted-foreground">换个关键词，或者清除筛选条件看看。</p>
              <Button size="sm" variant="outline" class="mt-4" @click="chips = []; keyword = ''">清除条件</Button>
            </div>

            <template v-else-if="view === 'list'">
              <div class="flex h-9 items-center gap-3 px-3 hig-footnote text-muted-foreground">
                <Checkbox :model-value="allSelected" aria-label="全选" @update:model-value="toggleAll" />
                <span class="flex-1">书名</span><span class="w-20">状态</span><span class="w-28">进度</span><span class="w-20 text-right">更新</span>
              </div>
              <div
                v-for="b in filtered"
                :key="b.id"
                class="group flex h-14 cursor-default items-center gap-3 rounded-lg px-3 transition-colors"
                :class="focusedId === b.id ? 'bg-(--tint-soft)' : 'hover:bg-muted'"
                @click="focusedId = b.id"
              >
                <Checkbox :model-value="selected.has(b.id)" :aria-label="`选择 ${b.title}`" @click.stop @update:model-value="v => toggleSelect(b.id, v)" />
                <span class="h-10 w-7 shrink-0 rounded-[3px] shadow-sm" :style="{ background: `linear-gradient(135deg, hsl(${b.hue} 55% 55%), hsl(${b.hue + 30} 60% 40%))` }" />
                <span class="min-w-0 flex-1">
                  <span class="block truncate hig-body font-medium">{{ b.title }}</span>
                  <span class="flex items-center gap-1.5 truncate hig-footnote text-muted-foreground">{{ b.author }}<span v-for="t in b.tags" :key="t" class="inline-flex items-center gap-1"><span class="size-1.5 rounded-full" :style="{ background: tagColors[t] }" />{{ t }}</span></span>
                </span>
                <span class="flex w-20 items-center gap-1.5 hig-footnote" :class="statusMeta[b.status].text"><StatusGlyph :kind="statusMeta[b.status].glyph" :size="14" />{{ statusMeta[b.status].label }}</span>
                <span class="flex w-28 items-center gap-2">
                  <span class="h-1 flex-1 overflow-hidden rounded-full bg-muted"><span class="block h-full rounded-full bg-(--tint)" :style="{ width: `${b.progress}%` }" /></span>
                  <span class="w-8 text-right hig-caption text-muted-foreground tabular-nums">{{ b.progress }}%</span>
                </span>
                <span class="w-20 text-right hig-footnote text-muted-foreground">{{ b.updated }}</span>
              </div>
            </template>

            <div v-else class="grid grid-cols-[repeat(auto-fill,minmax(150px,1fr))] gap-5">
              <button v-for="b in filtered" :key="b.id" type="button" class="group text-left" @click="focusedId = b.id">
                <span class="relative block aspect-[3/4] rounded-lg shadow-md transition-transform group-hover:-translate-y-0.5" :class="focusedId === b.id ? 'ring-3 ring-(--tint)' : ''" :style="{ background: `linear-gradient(135deg, hsl(${b.hue} 55% 55%), hsl(${b.hue + 30} 60% 38%))` }">
                  <span class="absolute inset-x-3 bottom-3 hig-headline text-white drop-shadow">{{ b.title }}</span>
                  <span class="absolute top-2 left-2" @click.stop><Checkbox class="border-white/80 bg-black/10" :model-value="selected.has(b.id)" :aria-label="`选择 ${b.title}`" @update:model-value="v => toggleSelect(b.id, v)" /></span>
                </span>
                <span class="mt-2 block truncate hig-callout font-medium">{{ b.title }}</span>
                <span class="block truncate hig-footnote text-muted-foreground">{{ b.author }}</span>
              </button>
            </div>
          </div>
        </div>

        <!-- 底部浮动操作条：选中后出现 -->
        <Transition enter-from-class="translate-y-4 opacity-0" leave-to-class="translate-y-4 opacity-0" enter-active-class="transition duration-200" leave-active-class="transition duration-150">
          <div v-if="selected.size" class="hig-material absolute bottom-6 left-1/2 z-30 flex -translate-x-1/2 items-center gap-1 rounded-full py-1.5 pr-1.5 pl-4 shadow-(--shadow-float)">
            <span class="mr-2 hig-callout font-medium tabular-nums">已选 {{ selected.size }} 本</span>
            <Button size="sm" variant="ghost" class="rounded-full" @click="addToList"><FolderHeart />加入书单</Button>
            <Button size="sm" variant="ghost" class="rounded-full"><Tags />修改标签</Button>
            <span class="mx-1 h-5 w-px bg-border" />
            <Button size="sm" variant="ghost" class="rounded-full text-destructive hover:text-destructive" @click="deleteSelected"><Trash2 />删除</Button>
            <Button size="icon-sm" variant="ghost" class="rounded-full" aria-label="取消选择" @click="selected = new Set()"><X /></Button>
          </div>
        </Transition>
      </section>

      <!-- 右侧栏：检查器与 AI 助手共用，同一时间只显示一个 -->
      <Transition name="hig-push">
      <aside v-if="pane" class="flex w-80 shrink-0 flex-col border-l bg-background">
        <div class="flex h-13 items-center justify-between border-b px-4">
          <SegmentedControl v-model="paneTab" size="sm" :options="[{ value: 'inspector', label: '检查器' }, { value: 'ai', label: 'AI 助手' }]" />
          <Button variant="ghost" size="icon-sm" aria-label="关闭面板" @click="pane = null"><X /></Button>
        </div>

        <div v-if="pane === 'inspector'" class="min-h-0 flex-1 overflow-y-auto p-4">
          <div v-if="!focused" class="py-16 text-center hig-callout text-muted-foreground">选择一本书查看并编辑它的信息</div>
          <template v-else>
            <div class="flex gap-3">
              <span class="h-24 w-16 shrink-0 rounded-md shadow-md" :style="{ background: `linear-gradient(135deg, hsl(${focused.hue} 55% 55%), hsl(${focused.hue + 30} 60% 38%))` }" />
              <div class="min-w-0">
                <input v-model="focused.title" class="-mx-1 w-full rounded px-1 hig-headline outline-none hover:bg-muted focus:bg-muted" aria-label="书名">
                <div class="hig-callout text-muted-foreground">{{ focused.author }}</div>
                <div class="mt-2 flex gap-0.5">
                  <button v-for="i in 5" :key="i" type="button" :aria-label="`${i} 星`" @click="focused.rating = i">
                    <Star class="size-4" :class="i <= focused.rating ? 'fill-amber-400 text-amber-400' : 'text-muted-foreground/40'" />
                  </button>
                </div>
              </div>
            </div>
            <div class="mt-5 mb-1.5 px-1 hig-footnote text-muted-foreground">属性</div>
            <div class="hig-group">
              <div class="hig-row !min-h-10">
                <span class="flex-1 hig-callout">状态</span>
                <Select v-model="focused.status">
                  <SelectTrigger size="sm" class="h-7 border-0 bg-transparent shadow-none"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem v-for="(m, k) in statusMeta" :key="k" :value="k">{{ m.label }}</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div class="hig-row !min-h-10">
                <span class="flex-1 hig-callout">阅读难度</span>
                <DifficultyBars :level="focused.difficulty" />
              </div>
              <div class="hig-row !min-h-10">
                <span class="flex-1 hig-callout">进度</span>
                <span class="hig-callout text-muted-foreground tabular-nums">{{ focused.progress }}%</span>
              </div>
              <div class="hig-row !min-h-10 flex-wrap">
                <span class="flex-1 hig-callout">标签</span>
                <span v-for="t in focused.tags" :key="t" class="inline-flex items-center gap-1 rounded-full bg-muted px-2 py-0.5 hig-footnote"><span class="size-1.5 rounded-full" :style="{ background: tagColors[t] }" />{{ t }}</span>
              </div>
            </div>
            <div class="mt-5 mb-1.5 px-1 hig-footnote text-muted-foreground">笔记</div>
            <textarea class="min-h-28 w-full resize-none rounded-xl bg-muted p-3 hig-callout outline-none focus:ring-3 focus:ring-ring/50" placeholder="写点什么，会自动保存" />
            <div class="mt-2 flex items-center gap-1.5 px-1 hig-caption text-muted-foreground"><span class="size-1.5 rounded-full bg-(--success)" />所有修改已自动保存</div>
          </template>
        </div>

        <div v-else class="flex min-h-0 flex-1 flex-col">
          <div class="min-h-0 flex-1 space-y-3 overflow-y-auto p-4">
            <div v-for="(m, i) in aiMessages" :key="i" class="hig-rise flex gap-2" :class="m.role === 'user' ? 'justify-end' : ''">
              <AiMascot v-if="m.role === 'ai'" class="mt-0.5 size-6 shrink-0 text-(--tint)" />
              <div class="max-w-[85%] rounded-2xl px-3 py-2 hig-callout" :class="m.role === 'user' ? 'bg-primary text-primary-foreground' : 'bg-muted'">{{ m.text }}</div>
            </div>
            <div v-if="aiThinking" class="flex items-center gap-2 hig-footnote text-muted-foreground">
              <AiMascot class="size-6 text-(--tint)" thinking />正在翻阅你的摘录…
            </div>
          </div>
          <form class="border-t p-3" @submit.prevent="sendAi">
            <div class="flex items-end gap-2 rounded-xl bg-muted p-2">
              <textarea v-model="aiInput" rows="2" class="flex-1 resize-none bg-transparent hig-callout outline-none" placeholder="问问书架里的内容" @keydown.enter.exact.prevent="sendAi" />
              <Button type="submit" size="icon-sm" class="rounded-full" aria-label="发送" :disabled="!aiInput.trim()"><Send /></Button>
            </div>
            <p class="mt-2 px-1 hig-caption text-muted-foreground">对话内容会发送给 OpenAI · gpt-5 处理，可在设置中更换。</p>
          </form>
        </div>
      </aside>
      </Transition>
    </div>

    <CommandDialog v-model:open="commandOpen">
      <CommandInput placeholder="搜索书籍、跳转页面或执行操作…" />
      <CommandList>
        <CommandEmpty>没有找到相关内容</CommandEmpty>
        <CommandGroup heading="书籍">
          <CommandItem v-for="b in books.slice(0, 4)" :key="b.id" :value="`${b.title} ${b.author}`" @select="runCommand(() => { focusedId = b.id; pane = 'inspector' })">
            <BookOpen />{{ b.title }}<span class="ml-2 text-muted-foreground">{{ b.author }}</span>
          </CommandItem>
        </CommandGroup>
        <CommandGroup heading="操作">
          <CommandItem value="添加书籍" @select="runCommand(() => toast('这里会打开“添加书籍”'))"><Plus />添加书籍<CommandShortcut>⌘N</CommandShortcut></CommandItem>
          <CommandItem value="显示检查器" @select="runCommand(() => pane = 'inspector')"><PanelRight />显示检查器<CommandShortcut>⌥⌘I</CommandShortcut></CommandItem>
          <CommandItem value="打开 AI 助手" @select="runCommand(() => pane = 'ai')"><AiMascot class="size-4" />打开 AI 助手<CommandShortcut>⌘J</CommandShortcut></CommandItem>
        </CommandGroup>
        <CommandGroup heading="跳转">
          <CommandItem v-for="it in nav.flatMap(g => g.items)" :key="it.id" :value="`前往 ${it.label}`" @select="runCommand(() => activeNav = it.id)">
            <component :is="it.icon" />前往{{ it.label }}
          </CommandItem>
        </CommandGroup>
      </CommandList>
    </CommandDialog>
  </DesignShell>
</template>
