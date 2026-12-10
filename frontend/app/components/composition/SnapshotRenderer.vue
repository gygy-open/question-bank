<script setup lang="ts">
// 组稿版本 snapshot v2 只读渲染：仅消费不可变快照，绝不查询当前题库，绝不提供编辑入口。
// module（question_details）在顶层只渲染一次，其 answer_item 子节点按有效字段渲染，
// 避免子节点在顶层被重复遍历。
import { computed } from 'vue'
import RichContent from '@/components/rich-editor/RichContent.vue'
import AnswerDisplay from '@/components/AnswerDisplay.vue'
import { Badge } from '@/components/ui/badge'
import { SquareCheckBig, Files, ListChecks, AlertTriangle } from '@lucide/vue'
import { questionTypeDisplayLabel } from '@/lib/answerFormat'
import {
  buildSnapshotTree, effectiveAnswerFields, effectiveQuestionDisplay,
  resolvedQuestionNumber, resolvedQuestionScore, resolvedSlotNumbers, resolvedSlotScoreText,
  snapshotQuestionNodeMap,
} from '@/lib/compositionSnapshot'
import {
  headingClassFor, questionOptionLayoutOf, resolveOptionColumns, stemWithSlotNumbers,
} from '@/lib/compositionDocument'
import type { SnapshotTreeNode } from '@/lib/compositionSnapshot'
import { ANSWER_FIELD_KEYS } from '@/types/composition'
import type {
  AnswerFieldKey, CompositionSnapshot, SnapshotAnswerItemNode, SnapshotQuestionDetailsNode,
  SnapshotQuestionNode,
} from '@/types/composition'

const props = defineProps<{
  snapshot: CompositionSnapshot
}>()

const tree = computed(() => buildSnapshotTree(props.snapshot))
const questionNodeMap = computed(() => snapshotQuestionNodeMap(props.snapshot))

const { t } = useI18n()

const FIELD_LABEL_KEYS: Record<AnswerFieldKey, string> = {
  answer: 'compositionPanels.fields.answer',
  thinking: 'compositionPanels.fields.thinking',
  analysis: 'compositionPanels.fields.analysis',
  summary: 'compositionPanels.fields.summary',
}

function headingClass(level: number): string {
  return headingClassFor(level)
}

// 作答空间行数的安全下限（避免快照异常时高度为 0/负）。
function answerSpaceLines(lines: number): number {
  return Number.isFinite(lines) && lines >= 1 ? Math.round(lines) : 3
}

// 快照冻结的选项排版覆盖；旧快照无 props 时回退 auto。
function optionColumnsOf(node: SnapshotQuestionNode): number {
  const layout = node.props?.optionLayout
  return resolveOptionColumns(
    node.question.options,
    layout === 1 || layout === 2 || layout === 4 ? layout : 'auto',
  )
}

function anyQuestionFieldVisible(node: SnapshotQuestionNode): boolean {
  return ANSWER_FIELD_KEYS.some((k) => effectiveQuestionDisplay(node, props.snapshot, k))
}
function moduleFieldsVisible(
  moduleNode: SnapshotTreeNode,
  child: SnapshotAnswerItemNode,
): Record<AnswerFieldKey, boolean> {
  return effectiveAnswerFields(moduleNode as unknown as SnapshotQuestionDetailsNode, child)
}

function sourceQuestion(child: SnapshotAnswerItemNode) {
  return questionNodeMap.value.get(child.source_question_node_id)?.question ?? null
}

function sourceSlotNumbers(child: SnapshotAnswerItemNode): Record<string, string> {
  const source = questionNodeMap.value.get(child.source_question_node_id)
  return source ? resolvedSlotNumbers(source, props.snapshot) : {}
}

function anyVisible(moduleNode: SnapshotTreeNode, child: SnapshotAnswerItemNode): boolean {
  const fields = moduleFieldsVisible(moduleNode, child)
  return ANSWER_FIELD_KEYS.some((k) => fields[k])
}

function groupChildSnapshot(node: SnapshotTreeNode): CompositionSnapshot {
  return {
    ...props.snapshot,
    nodes: node.children.map((child, position) => ({ ...child, parent_id: null, slot: null, position })),
  } as CompositionSnapshot
}
</script>

<template>
  <div class="space-y-6">
    <template v-for="node in tree" :key="node.id">
      <!-- 文本 -->
      <RichContent v-if="node.node_type === 'rich_text'" :content="node.content" />

      <!-- 标题 -->
      <div v-else-if="node.node_type === 'heading'" :class="headingClass(node.props.level)">
        <RichContent :content="node.content" class="[&_.prose]:my-0" />
      </div>

      <!-- 题目 -->
      <div v-else-if="node.node_type === 'question'" class="rounded-lg border bg-card p-4">
        <div class="space-y-3">
          <div class="flex items-center gap-2">
            <SquareCheckBig class="h-3.5 w-3.5 text-muted-foreground" />
            <span v-if="resolvedQuestionNumber(node, props.snapshot)" class="text-xs font-medium">{{ resolvedQuestionNumber(node, props.snapshot) }}.</span>
            <Badge variant="secondary" class="text-xs">{{ questionTypeDisplayLabel(node.question.q_type) }}</Badge>
            <span class="text-xs text-muted-foreground">#{{ node.question.id }} · {{ t('compositionNodes.questionRevision', { revision: node.question_revision }) }}</span>
            <Badge v-if="node.question.locally_modified" variant="outline" class="text-xs" :title="t('compositionNodes.question.locallyModifiedHint')">
              {{ t('compositionNodes.question.locallyModified') }}
            </Badge>
            <span v-if="resolvedQuestionScore(node, props.snapshot) != null" class="ml-auto text-xs text-muted-foreground">（{{ resolvedQuestionScore(node, props.snapshot) }} 分）</span>
            <span v-else-if="resolvedSlotScoreText(node, props.snapshot)" class="ml-auto text-xs text-muted-foreground">（{{ resolvedSlotScoreText(node, props.snapshot) }}）</span>
          </div>
          <RichContent :content="stemWithSlotNumbers(node.question.content, resolvedSlotNumbers(node, props.snapshot))" :empty-text="t('compositionNodes.emptyStem')" />
          <ul
            v-if="node.question.options?.length"
            class="grid gap-x-6 gap-y-1"
            :style="{ gridTemplateColumns: `repeat(${optionColumnsOf(node)}, minmax(0, 1fr))` }"
          >
            <li v-for="opt in node.question.options" :key="opt.id" class="flex items-baseline gap-2 text-sm">
              <span class="font-medium text-muted-foreground">{{ opt.label }}.</span>
              <RichContent :content="opt.content" class="min-w-0 [&_p]:my-0" />
            </li>
          </ul>
          <div v-if="anyQuestionFieldVisible(node)" class="space-y-2 border-t pt-2">
            <template v-for="key in ANSWER_FIELD_KEYS" :key="key">
              <div v-if="effectiveQuestionDisplay(node, props.snapshot, key)" class="flex flex-col gap-0.5">
                <span class="text-xs font-medium text-muted-foreground">{{ t(FIELD_LABEL_KEYS[key]) }}</span>
                <AnswerDisplay
                  v-if="key === 'answer'"
                  :answer="node.question.answer"
                  :options="node.question.options"
                  :slot-numbers="resolvedSlotNumbers(node, props.snapshot)"
                />
                <RichContent v-else :content="node.question[key]" class="[&_.prose]:my-0" :empty-text="t('compositionNodes.emptyField')" />
              </div>
            </template>
          </div>
        </div>
      </div>

      <!-- 分页 -->
      <div v-else-if="node.node_type === 'page_break'" class="flex items-center gap-3 py-2">
        <div class="h-px flex-1 border-t-2 border-dashed border-muted-foreground/40" />
        <span class="text-xs font-medium text-muted-foreground">{{ t('compositionNodes.pageBreak') }}</span>
        <div class="h-px flex-1 border-t-2 border-dashed border-muted-foreground/40" />
      </div>

      <!-- 材料题：保持边界，材料冻结显示；小题复用本组件的题目/作答区只读路径。 -->
      <section v-else-if="node.node_type === 'question_group'" class="border-y bg-muted/20 px-4 py-4">
        <div class="mb-3 flex items-center gap-2">
          <Files class="h-4 w-4 text-muted-foreground" />
          <span class="text-sm font-medium">{{ t('compositionNodes.questionGroup', { id: node.stimulus_id }) }}</span>
          <Badge variant="secondary" class="text-[11px]">{{ t('compositionNodes.stimulusRevision', { revision: node.stimulus_revision }) }}</Badge>
        </div>
        <div class="mb-5 border-l-2 border-primary/30 pl-4">
          <RichContent :content="node.content" :empty-text="t('compositionNodes.emptyStimulus')" />
        </div>
        <SnapshotRenderer :snapshot="groupChildSnapshot(node)" />
      </section>

      <!-- 作答空间：按行数预留留白 / 答题横线 -->
      <div v-else-if="node.node_type === 'answer_space'" class="my-1">
        <div
          v-if="node.props.style === 'lined'"
          class="flex flex-col justify-between"
          :style="{ height: `${answerSpaceLines(node.props.lines) * 1.75}rem` }"
        >
          <div
            v-for="i in answerSpaceLines(node.props.lines)"
            :key="i"
            class="border-b border-muted-foreground/50"
            :style="{ height: '1.75rem' }"
          />
        </div>
        <div v-else :style="{ height: `${answerSpaceLines(node.props.lines) * 1.75}rem` }" />
      </div>

      <!-- 答案汇总模块：按 module 子节点顺序渲染（自定义节点 + answer_item） -->
      <div v-else-if="node.node_type === 'question_details'" class="rounded-lg border bg-muted/30 p-4">
        <div class="mb-3 flex items-center gap-2">
          <ListChecks class="h-3.5 w-3.5 text-muted-foreground" />
          <span class="text-sm font-medium">
            {{ node.props.scope === 'before' ? t('compositionNodes.details.titleBefore') : t('compositionNodes.details.titleAll') }}
          </span>
        </div>

        <p v-if="node.children.length === 0" class="text-xs text-muted-foreground">{{ t('compositionNodes.details.empty') }}</p>

        <div v-else class="space-y-4">
          <template v-for="child in node.children" :key="child.id">
            <!-- 自定义标题 -->
            <div v-if="child.node_type === 'heading'" :class="headingClass(child.props.level)">
              <RichContent :content="child.content" class="[&_.prose]:my-0" />
            </div>

            <!-- 自定义文本 -->
            <RichContent v-else-if="child.node_type === 'rich_text'" :content="child.content" />

            <!-- answer_item：按有效字段渲染真实冻结内容 -->
            <div v-else-if="child.node_type === 'answer_item'">
              <div v-if="!sourceQuestion(child)" class="flex items-center gap-2 text-xs text-muted-foreground">
                <AlertTriangle class="h-3.5 w-3.5" /> {{ t('compositionNodes.details.unavailableAtFinalize') }}
              </div>
              <div v-else-if="anyVisible(node, child)" class="flex gap-2 text-sm">
                <SquareCheckBig class="mt-0.5 h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                <div class="min-w-0 flex-1 space-y-2">
                  <span class="text-xs text-muted-foreground">#{{ sourceQuestion(child)!.id }}</span>
                  <template v-for="key in ANSWER_FIELD_KEYS" :key="key">
                    <div v-if="moduleFieldsVisible(node, child)[key]" class="flex flex-col gap-0.5">
                      <span class="text-xs font-medium text-muted-foreground">{{ t(FIELD_LABEL_KEYS[key]) }}</span>
                      <AnswerDisplay
                        v-if="key === 'answer'"
                        :answer="sourceQuestion(child)!.answer"
                        :options="sourceQuestion(child)!.options"
                        :slot-numbers="sourceSlotNumbers(child)"
                      />
                      <RichContent v-else :content="sourceQuestion(child)![key]" class="[&_.prose]:my-0" :empty-text="t('compositionNodes.emptyField')" />
                    </div>
                  </template>
                </div>
              </div>
            </div>
          </template>
        </div>
      </div>
    </template>
  </div>
</template>
