<script setup lang="ts">
import { BookOpen, Compass, Hand, Heart, Layers, PenTool, ShieldCheck, Sparkles, Star, Search, Settings, Inbox, Bell } from '@lucide/vue'
import DesignShell from '../components/DesignShell.vue'
import DemoSection from '../components/DemoSection.vue'

const principles = [
  { icon: Compass, name: '目标感', line: '先识别最重要的任务，再把它做到出色。' },
  { icon: Hand, name: '能动性', line: '不妨碍工作，任何操作都能撤销。' },
  { icon: ShieldCheck, name: '责任感', line: '数据去向透明，权限清楚可控。' },
  { icon: BookOpen, name: '熟悉感', line: '沿用熟悉的结构，反馈清晰一致。' },
  { icon: Layers, name: '灵活', line: '尊重平台、输入方式与无障碍需求。' },
  { icon: Search, name: '简洁', line: '只保留必要的内容，层级一目了然。' },
  { icon: PenTool, name: '匠心', line: '重视细节，原型先行，真实环境检验。' },
  { icon: Heart, name: '愉悦感', line: '尽可能给予用户情绪价值。', highlight: true },
]

const brandScale = [50, 100, 200, 300, 400, 500, 600, 700, 800, 900, 950]

const surfaces = [
  { name: '背景', token: '--background', cls: 'bg-background' },
  { name: '侧栏', token: '--sidebar', cls: 'bg-sidebar' },
  { name: '卡片', token: '--card', cls: 'bg-card' },
  { name: '弱化', token: '--muted', cls: 'bg-muted' },
]

const semantics = [
  { name: '品牌', token: '--tint', solid: 'bg-(--tint)', soft: 'bg-(--tint-soft) text-(--tint-soft-foreground)', sample: '已加入书单' },
  { name: '成功', token: '--success', solid: 'bg-(--success)', soft: 'bg-(--success-soft) text-(--success-soft-foreground)', sample: '已保存' },
  { name: '警告', token: '--warning', solid: 'bg-(--warning)', soft: 'bg-(--warning-soft) text-(--warning-soft-foreground)', sample: '服务暂停' },
  { name: '信息', token: '--info', solid: 'bg-(--info)', soft: 'bg-(--info-soft) text-(--info-soft-foreground)', sample: '识别中' },
  { name: '危险', token: '--destructive', solid: 'bg-destructive', soft: 'bg-(--destructive-soft) text-(--destructive-soft-foreground)', sample: '永久删除' },
]

const typeScale = [
  { cls: 'hig-large-title', name: '大标题', spec: '26 / 700', use: '集合页标题' },
  { cls: 'hig-title', name: '标题', spec: '20 / 600', use: '分区、对话框标题' },
  { cls: 'hig-headline', name: '小标题', spec: '15 / 600', use: '卡片、列表项标题' },
  { cls: 'hig-body', name: '正文', spec: '14 / 1.55', use: '界面正文与控件' },
  { cls: 'hig-callout', name: '辅助', spec: '13 / 400', use: '工具栏、说明' },
  { cls: 'hig-footnote', name: '脚注', spec: '12 / 400', use: '元信息、分组标题' },
  { cls: 'hig-caption', name: '说明', spec: '11 / 500', use: '角标、徽标' },
]

const radii = [
  { px: 6, cls: 'rounded-sm', use: '标记、小控件' },
  { px: 8, cls: 'rounded-md', use: '按钮、输入框' },
  { px: 12, cls: 'rounded-xl', use: '卡片、分组列表' },
  { px: 16, cls: 'rounded-2xl', use: '面板、弹层' },
]
const spacing = [4, 8, 12, 16, 24, 32, 48]
const numbers = [[1, 128, 96.5], [12, 2048, 100], [7, 64, 88.25]]
</script>

<template>
  <DesignShell>
    <p class="hig-footnote font-medium uppercase tracking-wider text-(--tint)">QuestionBank Design System</p>
    <h1 class="mt-2 text-[34px] leading-tight font-bold tracking-tight">清晰、克制，并且有温度。</h1>
    <p class="mt-3 max-w-2xl hig-body text-muted-foreground">
      这组页面用一个虚构的“书架”应用展示重构后的设计系统：颜色、字号、组件、应用框架与情绪时刻。所有 Token 仅在预览页生效，可随时切换深色模式与“减少动效”查看效果。
    </p>

    <DemoSection title="设计原则" description="依据 HIG 设计原则（2026 年 6 月版）。每一个设计决策都应能回溯到其中一项。">
      <div class="grid grid-cols-2 gap-3 md:grid-cols-4">
        <div
          v-for="p in principles"
          :key="p.name"
          class="rounded-xl p-4"
          :class="p.highlight ? 'bg-primary text-primary-foreground' : 'bg-muted'"
        >
          <component :is="p.icon" class="size-5" :class="p.highlight ? '' : 'text-(--tint)'" />
          <div class="mt-3 hig-headline">{{ p.name }}</div>
          <p class="mt-1 hig-footnote" :class="p.highlight ? 'text-white/85' : 'text-muted-foreground'">{{ p.line }}</p>
        </div>
      </div>
    </DemoSection>

    <DemoSection title="颜色" description="界面框架用明度差而不是粗边框区分层级；状态只用语义色，不在页面里直接写色值。">
      <div class="grid grid-cols-4 gap-3">
        <div v-for="s in surfaces" :key="s.token" class="overflow-hidden rounded-xl shadow-[0_0_0_1px_var(--border)]">
          <div class="h-16" :class="s.cls" />
          <div class="border-t px-3 py-2">
            <div class="hig-callout font-medium">{{ s.name }}</div>
            <code class="hig-caption text-muted-foreground">{{ s.token }}</code>
          </div>
        </div>
      </div>
      <div class="mt-6 flex items-baseline justify-between">
        <div class="hig-headline">品牌色阶 · 清透</div>
        <div class="hig-footnote text-muted-foreground">基准 600 <code>#007C84</code>（由 <code>#2F7A6B</code> 调整色相并提升饱和度）</div>
      </div>
      <div class="mt-2 grid grid-cols-11 overflow-hidden rounded-xl shadow-[0_0_0_1px_var(--border)]">
        <div v-for="n in brandScale" :key="n" class="flex h-16 flex-col justify-end p-1.5" :style="{ background: `var(--brand-${n})` }">
          <span class="hig-caption font-medium tabular-nums" :class="n >= 500 ? 'text-white' : 'text-[#003a3d]'">{{ n }}</span>
        </div>
      </div>
      <div class="mt-3 grid grid-cols-2 gap-3">
        <div v-for="c in [{ name: '现行 #2F7A6B', hex: '#2f7a6b', note: '偏绿，与“成功”色相近' }, { name: '采用 #007C84', hex: '#007c84', note: '清透青，与成功绿、信息蓝都拉开距离' }]" :key="c.hex" class="flex items-center gap-3 rounded-xl bg-muted p-3">
          <span class="inline-flex h-8 items-center rounded-md px-3 hig-callout font-medium text-white" :style="{ background: c.hex }">主按钮</span>
          <span class="inline-flex h-7 items-center rounded-full bg-(--success-soft) px-2.5 hig-footnote text-(--success-soft-foreground)">已保存</span>
          <div class="min-w-0">
            <div class="hig-callout font-medium">{{ c.name }}</div>
            <div class="hig-caption text-muted-foreground">{{ c.note }}</div>
          </div>
        </div>
      </div>
      <div class="mt-3 grid grid-cols-5 gap-3">
        <div v-for="c in semantics" :key="c.token" class="rounded-xl bg-card p-3 shadow-[0_0_0_1px_var(--border)]">
          <div class="flex items-center gap-2">
            <span class="size-5 rounded-full" :class="c.solid" />
            <span class="hig-callout font-medium">{{ c.name }}</span>
          </div>
          <code class="mt-1 block hig-caption text-muted-foreground">{{ c.token }}</code>
          <span class="mt-3 inline-flex rounded-full px-2 py-0.5 hig-footnote font-medium" :class="c.soft">{{ c.sample }}</span>
        </div>
      </div>
    </DemoSection>

    <DemoSection title="字号" description="正文 14 / 行高 1.55，舒展感来自行高与留白；中文最小 11px，页面内不出现阶梯外的字号。数字一律使用等宽数字，数值变化时不抖动。">
      <div class="hig-group">
        <div v-for="t in typeScale" :key="t.cls" class="hig-row !py-3">
          <span :class="t.cls" class="w-64 shrink-0 truncate">{{ t.name }} · 书页之间</span>
          <code class="w-20 hig-footnote text-muted-foreground">{{ t.spec }}</code>
          <span class="hig-footnote text-muted-foreground">{{ t.use }}</span>
        </div>
      </div>
      <div class="mt-4 grid grid-cols-2 gap-3">
        <div v-for="tab in [false, true]" :key="String(tab)" class="rounded-xl bg-muted p-4">
          <div class="mb-2 hig-footnote text-muted-foreground">{{ tab ? 'tabular-nums（采用）' : '比例数字（避免）' }}</div>
          <div v-for="(row, i) in numbers" :key="i" class="flex justify-between hig-body" :class="tab ? 'tabular-nums' : ''">
            <span>第 {{ row[0] }} 章</span><span>{{ row[1] }} 页</span><span>{{ row[2] }}%</span>
          </div>
        </div>
      </div>
    </DemoSection>

    <DemoSection title="圆角与间距" description="外层容器圆角大于内层控件，保持同心；间距取 4 的倍数。">
      <div class="grid grid-cols-2 gap-8">
        <div class="flex items-end gap-4">
          <div v-for="r in radii" :key="r.px" class="flex flex-col items-center gap-2">
            <div class="size-16 border-2 border-(--tint) bg-(--tint-soft)" :class="r.cls" />
            <span class="hig-footnote font-medium tabular-nums">{{ r.px }}px</span>
            <span class="hig-caption text-muted-foreground">{{ r.use }}</span>
          </div>
        </div>
        <div class="space-y-1.5">
          <div v-for="s in spacing" :key="s" class="flex items-center gap-3">
            <code class="w-8 text-right hig-footnote tabular-nums text-muted-foreground">{{ s }}</code>
            <div class="h-3 rounded-sm bg-(--tint)" :style="{ width: `${s * 4}px` }" />
          </div>
        </div>
      </div>
    </DemoSection>

    <DemoSection title="材质" description="工具栏、侧栏和浮层使用半透明材质，内容在其下滑过时仍能感知位置；高对比度模式下自动变为不透明。">
      <div class="relative h-56 overflow-hidden rounded-2xl">
        <div class="absolute inset-0 grid grid-cols-6 gap-2 p-2">
          <div v-for="i in 18" :key="i" class="rounded-lg" :style="{ background: `hsl(${(i * 37) % 360} 65% 60%)` }" />
        </div>
        <div class="hig-material absolute inset-x-0 top-0 flex h-13 items-center gap-3 border-b px-4">
          <span class="hig-headline">工具栏材质</span>
          <span class="hig-footnote text-muted-foreground">background 72% + blur 20px</span>
        </div>
        <div class="hig-material absolute bottom-4 left-1/2 flex -translate-x-1/2 items-center gap-3 rounded-full px-4 py-2 shadow-(--shadow-float)">
          <span class="hig-callout font-medium">浮动操作条</span>
          <span class="h-4 w-px bg-border" />
          <span class="hig-callout text-muted-foreground">同一种材质</span>
        </div>
      </div>
    </DemoSection>

    <DemoSection title="图标" description="统一使用 Lucide，只用 16 与 20 两档；同一位置不混用尺寸。">
      <div class="flex gap-10">
        <div v-for="size in [16, 20]" :key="size" class="flex items-center gap-4">
          <code class="hig-footnote text-muted-foreground tabular-nums">{{ size }}px</code>
          <component :is="ic" v-for="(ic, i) in [Inbox, Search, Bell, Star, Settings, Sparkles]" :key="i" :style="{ width: `${size}px`, height: `${size}px` }" />
        </div>
      </div>
    </DemoSection>
  </DesignShell>
</template>
