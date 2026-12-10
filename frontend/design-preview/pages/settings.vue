<script setup lang="ts">
import { computed, ref } from 'vue'
import { toast } from 'vue-sonner'
import { useColorMode, useLocalStorage } from '@vueuse/core'
import { Activity, ChevronRight, Cloud, Copy, Info, KeyRound, Library, Lock, Monitor, Moon, PanelLeftClose, PanelLeftOpen, Palette, Plug, Plus, Search, Sparkles, Sun, User, Users, Wifi } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Switch } from '@/components/ui/switch'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import DesignShell from '../components/DesignShell.vue'
import SegmentedControl from '../components/SegmentedControl.vue'

const groups = [
  { title: '个人', items: [
    { id: 'account', label: '账户', icon: User, color: 'hig-tile-blue' },
    { id: 'appearance', label: '外观与语言', icon: Palette, color: 'hig-tile-purple' },
    { id: 'ai', label: 'AI 与隐私', icon: Sparkles, color: 'hig-tile-indigo' },
    { id: 'mcp', label: '外部连接', icon: Plug, color: 'hig-tile-orange' },
  ] },
  { title: '书架', items: [
    { id: 'libraries', label: '书架管理', icon: Library, color: 'hig-tile-brand' },
    { id: 'members', label: '成员', icon: Users, color: 'hig-tile-teal' },
  ] },
  { title: '系统', items: [
    { id: 'lan', label: '局域网共享', icon: Wifi, color: 'hig-tile-green' },
    { id: 'logs', label: '操作日志', icon: Activity, color: 'hig-tile-pink' },
    { id: 'about', label: '更新与关于', icon: Info, color: 'hig-tile-gray' },
  ] },
]
const active = ref('appearance')
const query = ref('')
const activeItem = computed(() => groups.flatMap(g => g.items).find(i => i.id === active.value)!)
const visibleGroups = computed(() => groups
  .map(g => ({ ...g, items: g.items.filter(i => !query.value || i.label.includes(query.value)) }))
  .filter(g => g.items.length))

const colorMode = useColorMode()
const theme = computed<'light' | 'dark' | 'auto'>({
  get: () => (colorMode.store.value as 'light' | 'dark' | 'auto'),
  set: (v) => { colorMode.store.value = v },
})
const lang = ref('zh-CN')
const reduceMotion = useLocalStorage('hig-preview-reduce-motion', false)
const celebrations = ref(true)
const greeting = ref(true)

const provider = ref('openai')
const aiImport = ref(true)
const aiChat = ref(true)

const lanOn = ref(true)
const sidebarOpen = ref(true)
const registration = ref(false)
</script>

<template>
  <DesignShell full-bleed>
    <div class="relative flex h-[calc(100svh-3rem)] w-full overflow-hidden">
      <!-- 侧栏按钮：固定在左上角，展开/收起时屏幕位置不变 -->
      <button
        type="button"
        class="absolute top-3 left-3 z-20 flex size-7 items-center justify-center hig-capsule text-muted-foreground hover:bg-black/5 hover:text-foreground dark:hover:bg-white/8"
        :aria-label="sidebarOpen ? '隐藏侧栏' : '显示侧栏'"
        :aria-expanded="sidebarOpen"
        :title="sidebarOpen ? '隐藏侧栏（⌃⌘S）' : '显示侧栏（⌃⌘S）'"
        @click="sidebarOpen = !sidebarOpen"
      >
        <component :is="sidebarOpen ? PanelLeftClose : PanelLeftOpen" class="size-4" />
      </button>
      <aside v-if="sidebarOpen" class="hig-material-sidebar flex w-60 shrink-0 flex-col border-r border-(--sidebar-border)">
        <div class="flex h-13 shrink-0 items-center pr-3 pl-12">
          <span class="hig-headline">设置</span>
        </div>
        <div class="px-3 pb-3">
          <div class="relative">
            <Search class="absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
            <input v-model="query" class="hig-capsule h-7 w-full bg-black/5 pl-7 hig-body outline-none placeholder:text-muted-foreground focus:ring-3 focus:ring-ring/50 dark:bg-white/8" placeholder="搜索">
          </div>
        </div>
        <nav class="flex-1 overflow-y-auto px-3 pb-4">
          <div v-for="g in visibleGroups" :key="g.title" class="hig-nav-section">
            <div class="hig-nav-label">{{ g.title }}</div>
            <button
              v-for="it in g.items"
              :key="it.id"
              type="button"
              class="hig-nav-item"
              :class="active === it.id ? 'is-active' : 'hover:bg-black/5 dark:hover:bg-white/6'"
              @click="active = it.id"
            >
              <span class="hig-icon-tile" :class="it.color"><component :is="it.icon" /></span>
              {{ it.label }}
            </button>
          </div>
        </nav>
      </aside>

      <section class="min-w-0 flex-1 overflow-y-auto">
        <header class="hig-material sticky top-0 z-10 flex h-13 items-center gap-2 border-b pr-5" :class="sidebarOpen ? 'pl-5' : 'pl-12'">
          <span class="hig-headline">{{ activeItem.label }}</span>
        </header>
        <div class="mx-auto max-w-[560px] space-y-6 px-6 pt-6 pb-16">
          <!-- 外观与语言 -->
          <template v-if="active === 'appearance'">
            <div>
              <div class="hig-group-label">外观</div>
              <div class="hig-group">
                <div class="hig-row">
                  <span class="flex-1 hig-body">主题</span>
                  <SegmentedControl v-model="theme" size="sm" :options="[{ value: 'light', label: '浅色', icon: Sun }, { value: 'dark', label: '深色', icon: Moon }, { value: 'auto', label: '自动', icon: Monitor }]" />
                </div>
                <div class="hig-row">
                  <span class="flex-1 hig-body">界面语言</span>
                  <Select v-model="lang">
                    <SelectTrigger size="sm" class="h-7 w-auto gap-1 border-0 bg-transparent px-1 hig-body text-muted-foreground shadow-none"><SelectValue /></SelectTrigger>
                    <SelectContent><SelectItem value="zh-CN">简体中文</SelectItem><SelectItem value="en-US">English</SelectItem></SelectContent>
                  </Select>
                </div>
              </div>
            </div>
            <div>
              <div class="hig-group-label">提示与动效</div>
              <div class="hig-group">
                <div class="hig-row">
                  <div class="flex-1">
                    <div class="hig-body">关键时刻的庆祝效果</div>
                    <div class="hig-footnote text-muted-foreground">第一次完成、达成里程碑时的小动画</div>
                  </div>
                  <Switch v-model="celebrations" />
                </div>
                <div class="hig-row">
                  <div class="flex-1">
                    <div class="hig-body">首页问候</div>
                    <div class="hig-footnote text-muted-foreground">根据时间和最近的进展打个招呼</div>
                  </div>
                  <Switch v-model="greeting" />
                </div>
              </div>
            </div>
            <div>
              <div class="hig-group">
                <div class="hig-row">
                  <div class="flex-1">
                    <div class="hig-body">减少提示与动效</div>
                    <div class="hig-footnote text-muted-foreground">关闭所有非必要的动画</div>
                  </div>
                  <Switch v-model="reduceMotion" />
                </div>
              </div>
              <div class="hig-group-footer">系统开启“减少动态效果”时会自动生效。</div>
            </div>
          </template>

          <!-- AI 与隐私：数据流向透明 -->
          <template v-else-if="active === 'ai'">
            <div class="flex gap-3 rounded-xl bg-(--info-soft) px-3.5 py-3">
              <Cloud class="mt-0.5 size-4 shrink-0 text-(--info-soft-foreground)" />
              <div>
                <div class="hig-headline">你的内容会被发送到哪里</div>
                <p class="mt-0.5 hig-callout text-muted-foreground">使用 AI 功能时，相关文字和图片会发送给下方选择的服务商处理，不会发送书架中的其他内容。</p>
              </div>
            </div>
            <div>
              <div class="hig-group-label">服务商</div>
              <div class="hig-group">
                <div class="hig-row">
                  <span class="flex-1 hig-body">AI 服务商</span>
                  <Select v-model="provider">
                    <SelectTrigger size="sm" class="h-7 w-auto gap-1 border-0 bg-transparent px-1 hig-body text-muted-foreground shadow-none"><SelectValue /></SelectTrigger>
                    <SelectContent><SelectItem value="openai">OpenAI · gpt-5</SelectItem><SelectItem value="gemini">Google · Gemini</SelectItem><SelectItem value="local">本地模型</SelectItem></SelectContent>
                  </Select>
                </div>
              </div>
            </div>
            <div>
              <div class="hig-group-label">哪些功能会使用 AI</div>
              <div class="hig-group">
                <div class="hig-row">
                  <div class="flex-1">
                    <div class="hig-body">识别书摘照片</div>
                    <div class="hig-footnote text-muted-foreground">发送：你上传的图片</div>
                  </div>
                  <Switch v-model="aiImport" />
                </div>
                <div class="hig-row">
                  <div class="flex-1">
                    <div class="hig-body">AI 助手对话</div>
                    <div class="hig-footnote text-muted-foreground">发送：对话内容，以及对话中引用的书籍与摘录</div>
                  </div>
                  <Switch v-model="aiChat" />
                </div>
              </div>
              <div class="hig-group-footer">关闭后对应功能不可用，已有内容不受影响。</div>
            </div>
          </template>

          <!-- 外部连接：分组标题带操作、状态行 -->
          <template v-else-if="active === 'mcp'">
            <div>
              <div class="flex items-end justify-between">
                <div class="hig-group-label">访问密钥</div>
                <button type="button" class="mb-1.5 flex items-center gap-1 px-1 hig-callout text-(--tint) hover:underline"><Plus class="size-3.5" />新建</button>
              </div>
              <div class="hig-group">
                <button v-for="k in [
                  { name: 'Claude Desktop', meta: 'bk_••••3f9a · 2 小时前使用过', active: true },
                  { name: 'VS Code', meta: 'bk_••••a21c · 从未使用', active: false },
                ]" :key="k.name" type="button" class="hig-row w-full text-left hover:bg-accent/50">
                  <span class="flex size-7 items-center justify-center rounded-lg bg-foreground text-background"><KeyRound class="size-3.5" /></span>
                  <div class="flex-1">
                    <div class="hig-body">{{ k.name }}</div>
                    <div class="hig-footnote text-muted-foreground"><span class="hig-mono">{{ k.meta.split(' · ')[0] }}</span> · {{ k.meta.split(' · ')[1] }}</div>
                  </div>
                  <span class="flex items-center gap-1.5 hig-callout" :class="k.active ? 'text-(--success)' : 'text-muted-foreground'">
                    <span class="size-1.5 rounded-full" :class="k.active ? 'bg-(--success)' : 'bg-muted-foreground/50'" />{{ k.active ? '使用中' : '闲置' }}
                  </span>
                  <ChevronRight class="size-4 text-muted-foreground/60" />
                </button>
              </div>
              <div class="hig-group-footer">每个密钥都拥有和你相同的权限，可以读取和修改你能访问的所有书架。</div>
            </div>
          </template>

          <!-- 局域网共享：受管理设置 -->
          <template v-else-if="active === 'lan'">
            <div>
              <div class="hig-group-label">共享</div>
              <div class="hig-group">
                <div class="hig-row">
                  <div class="flex-1">
                    <div class="hig-body">在局域网共享</div>
                    <div class="hig-footnote text-muted-foreground">同一网络中的设备可以访问并登录</div>
                  </div>
                  <Switch v-model="lanOn" />
                </div>
                <div v-if="lanOn" class="hig-row">
                  <span class="flex-1 hig-body">访问地址</span>
                  <code class="hig-mono hig-callout text-muted-foreground">192.168.1.23:8000</code>
                  <Button size="icon-sm" variant="ghost" class="size-7" aria-label="复制地址" @click="toast.success('地址已复制')"><Copy class="size-3.5" /></Button>
                </div>
              </div>
              <div class="hig-group-footer">共享期间侧栏底部会一直显示状态，可随时关闭。</div>
            </div>
            <div>
              <div class="hig-group">
                <div class="hig-row">
                  <div class="flex-1">
                    <div class="hig-body">允许访客自助注册</div>
                    <div class="hig-footnote text-muted-foreground">关闭后已有账号仍可登录</div>
                  </div>
                  <span class="flex items-center gap-1 hig-callout text-muted-foreground"><Lock class="size-3" />环境变量</span>
                  <Switch v-model="registration" disabled />
                </div>
              </div>
              <div class="hig-group-footer">此项由服务器环境变量管理，修改部署配置并重启后生效。</div>
            </div>
          </template>

          <!-- 其他分区占位 -->
          <template v-else>
            <div>
              <div class="hig-group">
                <button v-for="n in 3" :key="n" type="button" class="hig-row w-full text-left hover:bg-accent/50">
                  <span class="flex-1 hig-body">{{ activeItem.label }}示例项 {{ n }}</span>
                  <ChevronRight class="size-4 text-muted-foreground/60" />
                </button>
              </div>
              <div class="hig-group-footer">该分区仅为结构示意。完整示例见“外观与语言”“AI 与隐私”“外部连接”“局域网共享”。</div>
            </div>
          </template>
        </div>
      </section>
    </div>
  </DesignShell>
</template>
