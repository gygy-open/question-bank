<script setup lang="ts">
import { computed, ref } from 'vue'
import { toast } from 'vue-sonner'
import { ArrowRight, Award, BookOpen, Check, Copy, Download, FileText, PartyPopper, RotateCcw, Sparkles, TriangleAlert } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import AiMascot from '@/components/chat/AiMascot.vue'
import DesignShell from '../components/DesignShell.vue'
import DemoSection from '../components/DemoSection.vue'

const hour = new Date().getHours()
const greeting = computed(() => {
  if (hour < 6) return { title: '夜深了，林小满', line: '你的修改都已自动保存，随时可以休息。' }
  if (hour < 11) return { title: '早上好，林小满', line: '昨天你整理了 12 条摘录，《挪威的森林》读到了 62%。' }
  if (hour < 14) return { title: '中午好，林小满', line: '有 3 份新导入的书摘等你看看，大约需要 5 分钟。' }
  if (hour < 19) return { title: '下午好，林小满', line: '有 3 份新导入的书摘等你看看，大约需要 5 分钟。' }
  return { title: '晚上好，林小满', line: '今天读了 46 页，比上周平均多了一点。' }
})

const confettiColors = ['#1b7076', '#6bc3c8', '#ffb340', '#ff6961', '#64a8ff', '#c58af9']
const firstKey = ref(0)
const pieces = computed(() => Array.from({ length: 36 }, (_, i) => ({
  left: `${(i * 37) % 100}%`,
  delay: `${(i % 9) * 0.06}s`,
  color: confettiColors[i % confettiColors.length],
  key: `${firstKey.value}-${i}`,
})))

const importDone = ref(false)
const importing = ref(false)
function runImport() {
  importDone.value = false
  importing.value = true
  setTimeout(() => { importing.value = false; importDone.value = true }, 1600)
}

const exported = ref(false)
const milestoneKey = ref(0)

function undoDemo() {
  toast.success('已删除“读书会 12 月书单”', {
    action: { label: '撤销', onClick: () => toast('已恢复，什么都没丢', { description: '书单和其中的 8 本书都回来了。', duration: 3000 }) },
  })
}

const mascotStates = [
  { label: '待命', desc: '安静地眨眼', thinking: false, cls: 'text-(--tint)', bg: 'bg-(--tint-soft)' },
  { label: '思考中', desc: '左右张望，星芒闪烁', thinking: true, cls: 'text-(--tint)', bg: 'bg-(--tint-soft)' },
  { label: '完成', desc: '配合成功色与对勾', thinking: false, cls: 'text-(--success)', bg: 'bg-(--success-soft)', badge: Check },
  { label: '遇到问题', desc: '配合警告色，给出下一步', thinking: false, cls: 'text-(--warning)', bg: 'bg-(--warning-soft)', badge: TriangleAlert },
]

const copy = [
  { scene: '空状态', bad: '暂无数据', good: '书架还空着，把第一本书放进来吧。' },
  { scene: '加载失败', bad: '请求失败：500 Internal Server Error', good: '暂时连不上服务器。你的修改都保存在本机，恢复后会自动同步。' },
  { scene: '表单错误', bad: '输入非法', good: '书名不能为空，给它起个名字吧。' },
  { scene: '删除成功', bad: '操作成功', good: '已移到最近删除，30 天内都可以恢复。' },
  { scene: 'AI 失败', bad: 'AI 调用异常', good: 'AI 服务暂时繁忙，已为你排队，几分钟后自动重试。' },
]
</script>

<template>
  <DesignShell>
    <h1 class="hig-large-title">情绪时刻</h1>
    <p class="mt-2 max-w-2xl hig-body text-muted-foreground">
      设计原则：<strong class="text-foreground">尽可能给予用户情绪价值</strong>。目标情绪是安心、被肯定、被支持、轻松，但不以牺牲效率为代价。打开顶部的“减少动效”可以看到所有庆祝效果被关闭后的样子。
    </p>

    <DemoSection title="问候" principle="愉悦感" description="首页根据时间和最近的进展打招呼，内容来自用户自己的数据，而不是空洞的口号。">
      <div class="relative overflow-hidden rounded-2xl bg-linear-to-br from-(--tint-soft) via-transparent to-(--info-soft) p-6 shadow-[0_0_0_1px_var(--border)]">
        <div class="flex items-start gap-4">
          <AiMascot class="size-12 shrink-0 text-(--tint)" />
          <div>
            <div class="hig-title">{{ greeting.title }}</div>
            <p class="mt-1 hig-body text-muted-foreground">{{ greeting.line }}</p>
            <div class="mt-4 flex gap-2">
              <Button size="sm">继续阅读《挪威的森林》</Button>
              <Button size="sm" variant="ghost">查看待整理的书摘<ArrowRight /></Button>
            </div>
          </div>
        </div>
      </div>
    </DemoSection>

    <DemoSection title="关键时刻" principle="愉悦感" description="下列节点都有专门设计的反馈。点击按钮触发。">
      <div class="grid grid-cols-2 gap-5">
        <!-- 1. 第一次 -->
        <div class="relative flex min-h-64 flex-col overflow-hidden rounded-2xl bg-card p-5 shadow-[0_0_0_1px_var(--border)]">
          <div class="hig-footnote font-medium text-muted-foreground">① 第一次完成</div>
          <div v-if="firstKey" :key="`first-${firstKey}`" class="flex flex-1 flex-col items-center justify-center text-center">
            <div class="hig-confetti"><i v-for="p in pieces" :key="p.key" :style="{ left: p.left, animationDelay: p.delay, background: p.color }" /></div>
            <div class="hig-pop flex size-14 items-center justify-center rounded-2xl bg-primary text-primary-foreground"><PartyPopper class="size-7" /></div>
            <div class="mt-3 hig-headline">第一本书入架了！</div>
            <p class="mt-1 hig-callout text-muted-foreground">好的开始。接下来可以给它写一条摘录。</p>
            <Button size="sm" variant="outline" class="mt-3">写第一条摘录</Button>
          </div>
          <div v-else class="flex flex-1 items-center justify-center">
            <Button @click="firstKey++">添加第一本书</Button>
          </div>
          <button v-if="firstKey" type="button" class="absolute top-4 right-4 text-muted-foreground hover:text-foreground" aria-label="重播" @click="firstKey++"><RotateCcw class="size-4" /></button>
        </div>

        <!-- 2. 任务完成，让 AI 分担的工作被看见 -->
        <div class="flex min-h-64 flex-col rounded-2xl bg-card p-5 shadow-[0_0_0_1px_var(--border)]">
          <div class="hig-footnote font-medium text-muted-foreground">② 后台任务完成</div>
          <div v-if="importing" class="flex flex-1 flex-col items-center justify-center gap-3">
            <AiMascot class="size-12 text-(--tint)" thinking />
            <div class="hig-callout text-muted-foreground">正在识别 书摘照片（6 张）…</div>
            <div class="h-1.5 w-48 overflow-hidden rounded-full bg-muted"><div class="h-full w-2/3 animate-pulse rounded-full bg-(--tint)" /></div>
          </div>
          <div v-else-if="importDone" class="hig-rise flex flex-1 flex-col justify-center">
            <div class="flex items-center gap-2 hig-headline"><Sparkles class="size-5 text-(--tint)" />识别完成</div>
            <p class="mt-1 hig-callout text-muted-foreground">从 6 张照片里识别出 <b class="text-foreground">24 条摘录</b>，并帮你找出了 <b class="text-foreground">3 条可能重复</b>。大约为你省下了 40 分钟。</p>
            <div class="mt-4 grid grid-cols-3 gap-2 text-center">
              <div class="rounded-xl bg-muted p-2"><div class="hig-title tabular-nums">24</div><div class="hig-caption text-muted-foreground">新摘录</div></div>
              <div class="rounded-xl bg-(--warning-soft) p-2"><div class="hig-title tabular-nums text-(--warning)">3</div><div class="hig-caption text-muted-foreground">可能重复</div></div>
              <div class="rounded-xl bg-muted p-2"><div class="hig-title tabular-nums">6</div><div class="hig-caption text-muted-foreground">本书</div></div>
            </div>
            <Button size="sm" class="mt-4 self-start">开始审阅<ArrowRight /></Button>
          </div>
          <div v-else class="flex flex-1 items-center justify-center"><Button @click="runImport">识别 6 张书摘照片</Button></div>
        </div>

        <!-- 3. 成果摘要 -->
        <div class="flex min-h-64 flex-col rounded-2xl bg-card p-5 shadow-[0_0_0_1px_var(--border)]">
          <div class="hig-footnote font-medium text-muted-foreground">③ 成果导出</div>
          <div v-if="exported" class="hig-rise mt-3 flex flex-1 flex-col">
            <div class="flex items-center gap-3">
              <div class="hig-pop flex size-12 items-center justify-center rounded-xl bg-(--success-soft) text-(--success-soft-foreground)"><FileText class="size-6" /></div>
              <div>
                <div class="hig-headline">《寒假书单》已导出</div>
                <div class="hig-footnote text-muted-foreground">寒假书单.pdf · 2.4 MB</div>
              </div>
            </div>
            <div class="mt-4 grid grid-cols-3 gap-2 text-center">
              <div class="rounded-xl bg-muted p-2"><div class="hig-headline tabular-nums">12</div><div class="hig-caption text-muted-foreground">本书</div></div>
              <div class="rounded-xl bg-muted p-2"><div class="hig-headline tabular-nums">5</div><div class="hig-caption text-muted-foreground">个主题</div></div>
              <div class="rounded-xl bg-muted p-2"><div class="hig-headline tabular-nums">38</div><div class="hig-caption text-muted-foreground">条推荐语</div></div>
            </div>
            <div class="mt-auto flex gap-2 pt-4">
              <Button size="sm"><Download />打开文件</Button>
              <Button size="sm" variant="ghost"><Copy />复制分享链接</Button>
            </div>
          </div>
          <div v-else class="flex flex-1 items-center justify-center"><Button @click="exported = true"><Download />导出书单</Button></div>
        </div>

        <!-- 4. 里程碑 -->
        <div class="flex min-h-64 flex-col rounded-2xl bg-card p-5 shadow-[0_0_0_1px_var(--border)]">
          <div class="hig-footnote font-medium text-muted-foreground">④ 里程碑</div>
          <div v-if="milestoneKey" :key="`milestone-${milestoneKey}`" class="flex flex-1 flex-col items-center justify-center text-center">
            <div class="hig-pop relative flex size-20 items-center justify-center rounded-full bg-linear-to-br from-amber-300 to-amber-500 text-white shadow-lg">
              <Award class="size-9" />
              <span class="absolute -bottom-1 rounded-full bg-background px-2 py-0.5 hig-caption font-bold text-amber-600 shadow tabular-nums">100</span>
            </div>
            <div class="mt-4 hig-headline">书架上有 100 本书了</div>
            <p class="mt-1 max-w-xs hig-callout text-muted-foreground">从第一本《活着》到现在用了 214 天。这份积累值得骄傲。</p>
          </div>
          <div v-else class="flex flex-1 items-center justify-center"><Button @click="milestoneKey++"><BookOpen />添加第 100 本书</Button></div>
        </div>

        <!-- 5. 撤销 -->
        <div class="col-span-2 flex items-center justify-between rounded-2xl bg-card p-5 shadow-[0_0_0_1px_var(--border)]">
          <div>
            <div class="hig-footnote font-medium text-muted-foreground">⑤ 撤销误删</div>
            <p class="mt-1 hig-callout text-muted-foreground">删除后提示里提供“撤销”，恢复后明确告诉用户“什么都没丢”。</p>
          </div>
          <Button variant="outline" @click="undoDemo">删除一个书单</Button>
        </div>
      </div>
    </DemoSection>

    <DemoSection title="AI 伙伴的状态" principle="愉悦感" description="沿用现有 AiMascot，用表情、颜色和简短的话陪伴等待，而不是一个冰冷的转圈。">
      <div class="grid grid-cols-4 gap-3">
        <div v-for="s in mascotStates" :key="s.label" class="flex flex-col items-center rounded-2xl p-5 text-center" :class="s.bg">
          <div class="relative">
            <AiMascot class="size-14" :class="s.cls" :thinking="s.thinking" />
            <span v-if="s.badge" class="absolute -right-1 -bottom-1 flex size-5 items-center justify-center rounded-full bg-background shadow" :class="s.cls"><component :is="s.badge" class="size-3" /></span>
          </div>
          <div class="mt-3 hig-headline">{{ s.label }}</div>
          <div class="mt-0.5 hig-footnote text-muted-foreground">{{ s.desc }}</div>
        </div>
      </div>
    </DemoSection>

    <DemoSection title="文案的温度" principle="愉悦感" description="说清楚发生了什么、数据是否安全、下一步怎么办；不责备用户，也不过度卖萌。">
      <div class="hig-group">
        <div class="hig-row !min-h-9 bg-muted/60 hig-footnote font-medium text-muted-foreground">
          <span class="w-20">场景</span><span class="w-64">避免</span><span class="flex-1">推荐</span>
        </div>
        <div v-for="c in copy" :key="c.scene" class="hig-row">
          <span class="w-20 shrink-0 hig-footnote text-muted-foreground">{{ c.scene }}</span>
          <span class="w-64 shrink-0 hig-callout text-muted-foreground line-through decoration-destructive/50">{{ c.bad }}</span>
          <span class="flex-1 hig-callout">{{ c.good }}</span>
        </div>
      </div>
    </DemoSection>

    <DemoSection title="边界" principle="能动性" description="情绪价值不能变成打扰。">
      <div class="grid grid-cols-3 gap-3">
        <div class="rounded-xl bg-muted p-4">
          <div class="hig-headline">不阻塞</div>
          <p class="mt-1 hig-callout text-muted-foreground">庆祝不弹模态、不增加点击，几秒后自动消失。</p>
        </div>
        <div class="rounded-xl bg-muted p-4">
          <div class="hig-headline">有频率上限</div>
          <p class="mt-1 hig-callout text-muted-foreground">重复操作只在第一次或达到里程碑时触发。</p>
        </div>
        <div class="rounded-xl bg-muted p-4">
          <div class="hig-headline">可以关闭</div>
          <p class="mt-1 hig-callout text-muted-foreground">遵守系统“减少动态效果”，设置中也提供开关。</p>
        </div>
      </div>
    </DemoSection>
  </DesignShell>
</template>
