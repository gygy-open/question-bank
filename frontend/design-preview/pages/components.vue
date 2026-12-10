<script setup lang="ts">
import { ref } from 'vue'
import { toast } from 'vue-sonner'
import { ChevronRight, Filter, LayoutGrid, List, MoreHorizontal, PanelRight, Plus, Search, Share, Trash2, X, Library, WifiOff } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Switch } from '@/components/ui/switch'
import { Checkbox } from '@/components/ui/checkbox'
import { Skeleton } from '@/components/ui/skeleton'
import { Spinner } from '@/components/ui/spinner'
import { Kbd, KbdGroup } from '@/components/ui/kbd'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger,
} from '@/components/ui/alert-dialog'
import DesignShell from '../components/DesignShell.vue'
import DemoSection from '../components/DemoSection.vue'
import SegmentedControl from '../components/SegmentedControl.vue'
import StatusGlyph from '../components/StatusGlyph.vue'
import DifficultyBars from '../components/DifficultyBars.vue'
import katex from 'katex'

const view = ref<'list' | 'grid'>('list')
const range = ref<'week' | 'month' | 'year'>('month')
const chips = ref(['作者：村上春树', '状态：在读', '评分 ≥ 4'])
const sync = ref(true)
const notify = ref(false)
const sort = ref('recent')

const tags = [
  { name: '小说', color: '#e5484d' },
  { name: '历史', color: '#f5a524' },
  { name: '科幻', color: '#3e63dd' },
  { name: '设计', color: '#8e4ec6' },
]
const formula = katex.renderToString('v = v_0 + at,\\quad x = v_0 t + \\tfrac{1}{2}at^2', { throwOnError: false })
const fraction = katex.renderToString('\\dfrac{\\Delta x}{\\Delta t}', { throwOnError: false })
const readingLines = [
  { label: '界面正文 14 / 1.43（避免用于长文）', cls: 'hig-body' },
  { label: '阅读正文 15 / 1.6（题干、解析、摘录）', cls: 'hig-reading' },
]
const pushed = ref(false)

const removed = ref<string[]>([])
const notes = ref(['《挪威的森林》第 3 章摘录', '《百年孤独》人物关系图', '《人类简史》读后感'])
function removeNote(n: string) {
  notes.value = notes.value.filter(x => x !== n)
  removed.value.push(n)
  toast.success('已移到最近删除', {
    description: n,
    action: {
      label: '撤销',
      onClick: () => {
        notes.value.push(n)
        toast('已恢复，什么都没丢', { duration: 2500 })
      },
    },
  })
}
</script>

<template>
  <DesignShell>
    <h1 class="hig-large-title">组件</h1>
    <p class="mt-2 hig-body text-muted-foreground">基于现有 shadcn / reka-ui 组件，只调整 Token 与组合方式。</p>

    <DemoSection title="按钮层级" principle="简洁" description="每个视图至多一个主色按钮；其余操作按重要性依次降级，低频操作收进“更多”。">
      <div class="flex flex-wrap items-center gap-3 rounded-xl bg-muted/60 p-5">
        <Button><Plus />添加书籍</Button>
        <Button variant="secondary">导出</Button>
        <Button variant="outline">筛选</Button>
        <Button variant="ghost">取消</Button>
        <Button variant="link">了解更多</Button>
        <span class="h-6 w-px bg-border" />
        <Button variant="destructive"><Trash2 />永久删除</Button>
        <span class="h-6 w-px bg-border" />
        <Tooltip>
          <TooltipTrigger as-child>
            <Button variant="ghost" size="icon-sm" aria-label="分享"><Share /></Button>
          </TooltipTrigger>
          <TooltipContent>分享</TooltipContent>
        </Tooltip>
        <Tooltip>
          <TooltipTrigger as-child>
            <Button variant="ghost" size="icon-sm" aria-label="更多"><MoreHorizontal /></Button>
          </TooltipTrigger>
          <TooltipContent>更多</TooltipContent>
        </Tooltip>
      </div>
      <p class="mt-3 hig-footnote text-muted-foreground">纯图标按钮必须同时有 aria-label 与 Tooltip。将鼠标悬停在右侧两个图标上查看。</p>

      <div class="mt-6 hig-footnote font-medium text-muted-foreground">工具栏中的固定排列：次要图标 → 主操作 → 面板开关</div>
      <div class="hig-material mt-2 flex h-13 items-center gap-2 rounded-xl px-4 shadow-[0_0_0_1px_var(--border)]">
        <span class="hig-headline">书籍</span>
        <span class="hig-footnote text-muted-foreground tabular-nums">128 本</span>
        <div class="ml-auto flex items-center gap-1">
          <Button variant="ghost" size="icon-sm" aria-label="筛选"><Filter /></Button>
          <SegmentedControl v-model="view" size="sm" :options="[{ value: 'list', icon: List, ariaLabel: '列表' }, { value: 'grid', icon: LayoutGrid, ariaLabel: '网格' }]" />
          <Button size="sm" class="ml-2"><Plus />添加书籍</Button>
          <Button variant="ghost" size="icon-sm" aria-label="检查器"><PanelRight /></Button>
        </div>
      </div>
    </DemoSection>

    <DemoSection title="分段控制器" principle="熟悉感" description="只用于切换同一内容的不同呈现方式（视图、时间范围）；不用于在不同页面之间导航。">
      <div class="flex flex-wrap items-center gap-6">
        <SegmentedControl v-model="view" :options="[{ value: 'list', label: '列表', icon: List }, { value: 'grid', label: '网格', icon: LayoutGrid }]" />
        <SegmentedControl v-model="range" :options="[{ value: 'week', label: '本周' }, { value: 'month', label: '本月' }, { value: 'year', label: '今年' }]" />
      </div>
    </DemoSection>

    <DemoSection title="搜索与筛选" principle="简洁" description="一个搜索框加一个筛选按钮；生效的条件显示为可单独移除的标记，低频条件收进弹层。">
      <div class="flex items-center gap-2">
        <div class="relative w-80">
          <Search class="absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
          <input
            class="hig-capsule h-8 w-full bg-muted pr-14 pl-8 hig-body outline-none placeholder:text-muted-foreground focus:bg-background focus:ring-3 focus:ring-ring/50"
            placeholder="搜索书名、作者、摘录"
          >
          <KbdGroup class="absolute top-1/2 right-2 -translate-y-1/2"><Kbd>⌘</Kbd><Kbd>K</Kbd></KbdGroup>
        </div>
        <Button variant="outline" size="sm"><Filter />筛选<span class="rounded-full bg-primary px-1.5 hig-caption text-primary-foreground tabular-nums">{{ chips.length }}</span></Button>
      </div>
      <div class="mt-3 flex flex-wrap items-center gap-2">
        <span
          v-for="c in chips"
          :key="c"
          class="hig-rise inline-flex h-7 items-center gap-1 rounded-full bg-(--tint-soft) pr-1 pl-3 hig-callout text-(--tint-soft-foreground)"
        >
          {{ c }}
          <button type="button" class="flex size-5 items-center justify-center rounded-full hover:bg-(--tint)/15" :aria-label="`移除 ${c}`" @click="chips = chips.filter(x => x !== c)">
            <X class="size-3" />
          </button>
        </span>
        <button v-if="chips.length" type="button" class="hig-callout text-muted-foreground hover:text-foreground" @click="chips = []">清除全部</button>
        <button v-else type="button" class="hig-callout text-(--tint)" @click="chips = ['作者：村上春树', '状态：在读', '评分 ≥ 4']">恢复示例条件</button>
      </div>
    </DemoSection>

    <DemoSection title="分组列表" principle="熟悉感" description="设置与属性面板使用内嵌分组：左侧标题与说明，右侧控件，行高 44px。">
      <div class="max-w-xl space-y-6">
        <div>
          <div class="mb-1.5 px-4 hig-footnote text-muted-foreground">同步</div>
          <div class="hig-group">
            <div class="hig-row">
              <div class="flex-1">
                <div class="hig-body">在设备间同步书架</div>
                <div class="hig-footnote text-muted-foreground">书籍、摘录和书单会同步到你登录的所有设备。</div>
              </div>
              <Switch v-model="sync" />
            </div>
            <div class="hig-row">
              <div class="flex-1 hig-body">有新摘录时通知我</div>
              <Switch v-model="notify" />
            </div>
            <div class="hig-row">
              <div class="flex-1 hig-body">默认排序</div>
              <Select v-model="sort">
                <SelectTrigger size="sm" class="w-36 border-0 bg-transparent shadow-none"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="recent">最近阅读</SelectItem>
                  <SelectItem value="title">书名</SelectItem>
                  <SelectItem value="rating">评分</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <button type="button" class="hig-row w-full text-left hover:bg-accent/60">
              <span class="flex-1 hig-body">管理书单</span>
              <span class="hig-callout text-muted-foreground tabular-nums">6</span>
              <ChevronRight class="size-4 text-muted-foreground" />
            </button>
          </div>
          <div class="mt-1.5 px-4 hig-footnote text-muted-foreground">关闭同步不会删除任何已有内容。</div>
        </div>
      </div>
    </DemoSection>

    <DemoSection title="状态" principle="灵活" description="状态用“图形 + 颜色”双重编码：色觉障碍用户只看形状也能区分。不用大面积色块；加载只有行内 Spinner 与占位 Skeleton 两种形式。">
      <div class="mb-4 flex flex-wrap gap-5 rounded-xl bg-muted/60 px-4 py-3">
        <span v-for="g in [
          { kind: 'todo', label: '待处理' },
          { kind: 'progress', label: '进行中' },
          { kind: 'done', label: '已完成' },
          { kind: 'attention', label: '需要关注' },
          { kind: 'failed', label: '失败' },
        ] as const" :key="g.kind" class="flex items-center gap-1.5 hig-callout">
          <StatusGlyph :kind="g.kind" />{{ g.label }}
        </span>
      </div>
      <div class="grid grid-cols-2 gap-6">
        <div class="hig-group">
          <div v-for="s in [
            { kind: 'done', text: 'text-(--success)', label: '已完成', name: '《活着》' },
            { kind: 'progress', text: 'text-(--info)', label: '识别中 · 第 3/8 页', name: '扫描件 2026-12-01.pdf', spin: true },
            { kind: 'todo', text: 'text-muted-foreground', label: '排队中', name: '读书会纪要.docx' },
            { kind: 'attention', text: 'text-(--warning)', label: '服务暂停，稍后自动重试', name: '书摘照片.jpg' },
            { kind: 'failed', text: 'text-destructive', label: '无法读取文件', name: '损坏的文件.docx' },
          ] as const" :key="s.name" class="hig-row">
            <StatusGlyph :kind="s.kind" />
            <span class="flex-1 truncate hig-body">{{ s.name }}</span>
            <span class="flex items-center gap-1.5 hig-footnote" :class="s.text"><Spinner v-if="'spin' in s" class="size-3" />{{ s.label }}</span>
          </div>
        </div>
        <div class="space-y-3 rounded-xl p-4 shadow-[0_0_0_1px_var(--border)]">
          <div class="flex items-center gap-3"><Skeleton class="size-10 rounded-md" /><div class="flex-1 space-y-2"><Skeleton class="h-3.5 w-2/3" /><Skeleton class="h-3 w-1/3" /></div></div>
          <div class="flex items-center gap-3"><Skeleton class="size-10 rounded-md" /><div class="flex-1 space-y-2"><Skeleton class="h-3.5 w-1/2" /><Skeleton class="h-3 w-1/4" /></div></div>
          <div>
            <div class="mb-1 flex justify-between hig-footnote text-muted-foreground"><span>正在导出书单</span><span class="tabular-nums">62%</span></div>
            <div class="h-1.5 overflow-hidden rounded-full bg-muted"><div class="h-full w-[62%] rounded-full bg-(--tint) transition-all" /></div>
          </div>
        </div>
      </div>
    </DemoSection>

    <DemoSection title="颜色只表达含义" principle="简洁" description="用户自定义的颜色（如标签颜色）只出现在小圆点上，文字保持中性色；不使用大面积彩色徽章。">
      <div class="grid grid-cols-2 gap-6">
        <div>
          <div class="mb-2 hig-footnote font-medium text-muted-foreground">推荐：圆点 + 中性文字</div>
          <div class="flex flex-wrap gap-2">
            <span v-for="t in tags" :key="t.name" class="inline-flex h-7 items-center gap-1.5 rounded-full bg-muted px-2.5 hig-callout">
              <span class="size-2 rounded-full" :style="{ background: t.color }" />{{ t.name }}
            </span>
          </div>
        </div>
        <div>
          <div class="mb-2 hig-footnote font-medium text-muted-foreground">避免：整块彩色徽章</div>
          <div class="flex flex-wrap gap-2 opacity-70">
            <span v-for="t in tags" :key="t.name" class="inline-flex h-7 items-center rounded-full px-2.5 hig-callout font-medium text-white" :style="{ background: t.color }">{{ t.name }}</span>
          </div>
        </div>
      </div>
    </DemoSection>

    <DemoSection title="难度信号格" principle="熟悉感" description="1–5 级难度用递增的信号格表示，比数字或星星更易扫读；最高级使用警告色提示。">
      <div class="hig-group max-w-md">
        <div v-for="lv in [1, 2, 3, 4, 5]" :key="lv" class="hig-row">
          <DifficultyBars :level="lv" />
          <span class="flex-1 hig-body">{{ ['入门', '基础', '进阶', '较难', '挑战'][lv - 1] }}</span>
          <span class="hig-footnote text-muted-foreground tabular-nums">{{ lv }} / 5</span>
        </div>
      </div>
    </DemoSection>

    <DemoSection title="阅读正文与编号" principle="匠心" description="题干、解析、摘录等含公式的长文本使用阅读正文（15 / 1.6），给上下标与分式留出呼吸空间；界面文字仍用 14 / 1.43。编号使用等宽字体。">
      <div class="grid grid-cols-2 gap-6">
        <div v-for="r in readingLines" :key="r.cls" class="rounded-xl bg-card p-4 shadow-[0_0_0_1px_var(--border)]">
          <div class="mb-2 flex items-center justify-between">
            <span class="hig-footnote text-muted-foreground">{{ r.label }}</span>
            <span class="hig-mono hig-footnote text-muted-foreground">#B-20481</span>
          </div>
          <p :class="r.cls">
            《物理学的进化》摘录：匀加速运动中，速度与位移满足 <span v-html="formula" />。若只关心平均速度，可写作 <span v-html="fraction" />，它刻画了位置随时间变化的快慢。
          </p>
        </div>
      </div>
    </DemoSection>

    <DemoSection title="动效与阴影" principle="熟悉感" description="过渡统一 200–300ms ease-out；详情与检查器自右侧推入。阴影只用于浮层（弹出菜单、对话框、浮动操作条），列表与卡片用分隔线区分。">
      <div class="grid grid-cols-2 gap-6">
        <div class="relative h-44 overflow-hidden rounded-xl bg-muted/60">
          <div class="p-4">
            <Button size="sm" variant="outline" @click="pushed = !pushed">{{ pushed ? '收起检查器' : '打开检查器' }}</Button>
            <p class="mt-2 hig-footnote text-muted-foreground">250ms · cubic-bezier(0.22, 1, 0.36, 1)</p>
          </div>
          <Transition name="hig-push">
            <div v-if="pushed" class="absolute inset-y-0 right-0 w-48 border-l bg-background p-3">
              <div class="hig-headline">检查器</div>
              <div class="mt-2 h-2 w-24 rounded bg-muted" /><div class="mt-2 h-2 w-32 rounded bg-muted" />
            </div>
          </Transition>
        </div>
        <div class="flex flex-col gap-3">
          <div class="hig-group">
            <div class="hig-row hig-callout">列表项：分隔线，无阴影</div>
            <div class="hig-row hig-callout">列表项：分隔线，无阴影</div>
          </div>
          <div class="self-start rounded-xl bg-popover px-4 py-2.5 hig-callout shadow-(--shadow-float)">浮层：柔和阴影</div>
        </div>
      </div>
    </DemoSection>

    <DemoSection title="空状态与错误" principle="愉悦感" description="说明可以做什么并给出按钮；错误信息说明发生了什么、数据是否安全、下一步怎么办，不责备用户。">
      <div class="grid grid-cols-2 gap-6">
        <div class="flex flex-col items-center rounded-xl bg-muted/60 px-6 py-10 text-center">
          <div class="flex size-12 items-center justify-center rounded-2xl bg-(--tint-soft) text-(--tint-soft-foreground)"><Library class="size-6" /></div>
          <div class="mt-4 hig-headline">书架还空着</div>
          <p class="mt-1 max-w-xs hig-callout text-muted-foreground">把第一本书放进来吧。可以拍下封面，或者直接拖入电子书文件。</p>
          <div class="mt-5 flex gap-2"><Button size="sm"><Plus />添加书籍</Button><Button size="sm" variant="ghost">导入书单</Button></div>
        </div>
        <div class="flex flex-col items-center rounded-xl bg-muted/60 px-6 py-10 text-center">
          <div class="flex size-12 items-center justify-center rounded-2xl bg-(--warning-soft) text-(--warning-soft-foreground)"><WifiOff class="size-6" /></div>
          <div class="mt-4 hig-headline">暂时连不上服务器</div>
          <p class="mt-1 max-w-xs hig-callout text-muted-foreground">你刚才的修改都已保存在本机，网络恢复后会自动同步，不需要重新操作。</p>
          <div class="mt-5"><Button size="sm" variant="outline">立即重试</Button></div>
        </div>
      </div>
    </DemoSection>

    <DemoSection title="撤销优先于确认" principle="能动性" description="可恢复的操作立即执行，并在提示中提供“撤销”；只有不可恢复的操作才弹出确认，且按钮写明后果。">
      <div class="grid grid-cols-2 gap-6">
        <div>
          <div class="mb-2 hig-footnote font-medium text-muted-foreground">可恢复：直接删除 + 撤销</div>
          <div class="hig-group">
            <div v-for="n in notes" :key="n" class="hig-row">
              <Checkbox />
              <span class="flex-1 truncate hig-body">{{ n }}</span>
              <Button variant="ghost" size="icon-sm" :aria-label="`删除 ${n}`" class="text-muted-foreground hover:text-destructive" @click="removeNote(n)"><Trash2 /></Button>
            </div>
            <div v-if="!notes.length" class="hig-row justify-center hig-callout text-muted-foreground">都删完了，试试提示里的“撤销”</div>
          </div>
        </div>
        <div>
          <div class="mb-2 hig-footnote font-medium text-muted-foreground">不可恢复：确认对话框</div>
          <div class="rounded-xl bg-muted/60 p-5">
            <p class="hig-callout text-muted-foreground">清空“最近删除”会永久移除其中的 12 条摘录。</p>
            <AlertDialog>
              <AlertDialogTrigger as-child>
                <Button variant="outline" size="sm" class="mt-3 text-destructive">清空最近删除…</Button>
              </AlertDialogTrigger>
              <AlertDialogContent class="max-w-sm rounded-2xl">
                <AlertDialogHeader>
                  <AlertDialogTitle>永久删除 12 条摘录？</AlertDialogTitle>
                  <AlertDialogDescription>此操作无法撤销。书籍本身和其他摘录不受影响。</AlertDialogDescription>
                </AlertDialogHeader>
                <AlertDialogFooter>
                  <AlertDialogCancel>取消</AlertDialogCancel>
                  <AlertDialogAction class="bg-destructive text-white hover:bg-destructive/90">永久删除 12 条</AlertDialogAction>
                </AlertDialogFooter>
              </AlertDialogContent>
            </AlertDialog>
          </div>
        </div>
      </div>
    </DemoSection>

    <DemoSection title="快捷键" principle="灵活" description="提示按平台显示；在输入框与编辑器内，编辑器自身的快捷键优先。">
      <div class="hig-group max-w-xl">
        <div v-for="k in [
          { label: '命令面板', mac: ['⌘', 'K'], win: ['Ctrl', 'K'] },
          { label: '新建', mac: ['⌘', 'N'], win: ['Ctrl', 'N'] },
          { label: '设置', mac: ['⌘', ','], win: ['Ctrl', ','] },
          { label: '显示/隐藏检查器', mac: ['⌥', '⌘', 'I'], win: ['Ctrl', 'Alt', 'I'] },
        ]" :key="k.label" class="hig-row">
          <span class="flex-1 hig-body">{{ k.label }}</span>
          <KbdGroup><Kbd v-for="x in k.mac" :key="x">{{ x }}</Kbd></KbdGroup>
          <span class="w-4 text-center hig-footnote text-muted-foreground">/</span>
          <KbdGroup class="w-28 justify-end"><Kbd v-for="x in k.win" :key="x">{{ x }}</Kbd></KbdGroup>
        </div>
      </div>
    </DemoSection>
  </DesignShell>
</template>
