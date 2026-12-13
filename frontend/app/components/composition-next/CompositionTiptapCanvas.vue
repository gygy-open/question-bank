<script setup lang="ts">
import { Spinner } from '@/components/ui/spinner'
// 组稿「单一 tiptap 文档」画布：连续编辑 + DragHandle 拖块 + NodeRange 跨块选区，
// 并镜像 RichEditor 的外围（Math/Blank 就地编辑、斜杠命令、工具栏、气泡菜单、图片）。
import { ref, computed, watch, provide, nextTick } from 'vue'
import type { EditorView } from '@tiptap/pm/view'
import type { Node as PMNode } from '@tiptap/pm/model'
import { useEditor, EditorContent } from '@tiptap/vue-3'
import Placeholder from '@tiptap/extension-placeholder'
import { NodeRange } from '@tiptap/extension-node-range'
import { DragHandle } from '@tiptap/extension-drag-handle-vue-3'
import { GripVertical, SquareCheckBig, Files, ListChecks, RefreshCw, Copy, Trash2, Plus, ArrowUpToLine, ArrowDownToLine } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import RichEditorToolbar from '@/components/rich-editor/RichEditorToolbar.vue'
import RichEditorBubbleMenu from '@/components/rich-editor/RichEditorBubbleMenu.vue'
import RichEditorMathPopover from '@/components/rich-editor/RichEditorMathPopover.vue'
import RichEditorBlankPopover from '@/components/rich-editor/RichEditorBlankPopover.vue'
import QuestionPicker from '@/components/composition/QuestionPicker.vue'
import CompositionPicker from '@/components/composition/CompositionPicker.vue'
import { useImageUpload, type UploadedImageAttrs } from '@/components/rich-editor/useImageUpload'
import { insertImageAndContinue } from '@/components/rich-editor/insertImage'
import MediaPickerDialog from '@/components/media/MediaPickerDialog.vue'
import { provideMediaSubject } from '@/composables/useMedia'
import { ResetFormatOnEnter } from '@/components/rich-editor/resetFormatExtension'
import { createMathNodeView, requestMathAutofocus } from '@/components/rich-editor/mathFieldExtensions'
import { createBlankNodeView } from '@/components/rich-editor/blankNodeView'
import { MATH_EDITOR_KEY, type OpenMathEditorParams } from '@/components/rich-editor/mathEditorKey'
import { BLANK_EDITOR_KEY, type OpenBlankEditorParams } from '@/components/rich-editor/blankEditorKey'
import {
  cloneNodesForInsert, collectStaleQuestionNodeIds, questionsToRootNodes, DETAIL_PRESETS,
  documentFromNodes, type EditorDocument,
} from '@/lib/compositionDocument'
import type { CompositionDetail, CompositionScope, Question, QuestionPage } from '@/types'
import type { AnswerFieldKey, QuestionRevisionStatus } from '@/types/composition'
import { getCompositionExtensions } from './schema'
import { BlockInsertKeymap } from './blockInsert'
import { CompositionSlashCommand } from './CompositionSlashCommand'
import { editorDocumentToPmDoc, pmDocToEditorDocument } from './convert'
import {
  ANSWER_SPACE_RULES_KEY,
  DISPLAY_FIELDS_KEY, NUMBERING_ENABLED_KEY, QUESTION_STATUS_KEY, ROOT_NODES_KEY,
  SCORING_ENABLED_KEY, STIMULUS_QUESTIONS_KEY, SYNC_DISABLED_KEY, SYNC_QUESTIONS_KEY, defaultDisplayFields,
  QUESTION_ACTION_KEY, BLOCK_SELECTION_KEY, type EditorNodeLike, type QuestionNodeAction,
} from './editorContext'
import { NodeSelection } from '@tiptap/pm/state'

const WORD_MATH_HTML_RE = /<\s*m:oMath|<\s*math[\s/>]/i
// 有属性可在 Inspector 编辑的块（atom 节点）。
const PROPERTY_BLOCK_TYPES = new Set(['question', 'questionGroup', 'questionDetails'])

const model = defineModel<EditorDocument>('document', { required: true })
// 选中块的节点 id（根块 uid 或材料题内小题 id）；点击块外正文时清空。
const selectedBlockId = defineModel<string | null>('selectedBlockId', { default: null })
const { t } = useI18n()

const props = defineProps<{
  subjectId?: number | null
  scope?: CompositionScope | null
  // 插入稿件选择器排除自身。
  compositionId?: number | null
  // 全局显示设置（供题目 NodeView 注入）。
  numberingEnabled?: boolean
  scoringEnabled?: boolean
  globalDisplayFields?: Record<AnswerFieldKey, boolean>
  // 题目版本状态与同步禁用/进行中。
  questionStatus?: Map<number, QuestionRevisionStatus>
  syncDisabled?: boolean
  syncing?: boolean
}>()
const emit = defineEmits<{
  sync: [nodeIds: string[]]
  questionAction: [action: QuestionNodeAction, nodeId: string]
  showProperties: [nodeId: string]
}>()

provide(BLOCK_SELECTION_KEY, {
  id: selectedBlockId,
  select: (id) => { selectedBlockId.value = id },
  showProperties: (id) => {
    selectedBlockId.value = id
    emit('showProperties', id)
  },
})

provide(NUMBERING_ENABLED_KEY, computed(() => props.numberingEnabled ?? false))
provide(SCORING_ENABLED_KEY, computed(() => props.scoringEnabled ?? false))
provide(DISPLAY_FIELDS_KEY, computed(() => props.globalDisplayFields ?? defaultDisplayFields()))
provide(QUESTION_STATUS_KEY, computed(() => props.questionStatus ?? new Map()))
provide(SYNC_DISABLED_KEY, computed(() => (props.syncDisabled ?? false) || (props.syncing ?? false)))
provide(SYNC_QUESTIONS_KEY, (ids: string[]) => emit('sync', ids))
provide(QUESTION_ACTION_KEY, (action: QuestionNodeAction, nodeId: string) => emit('questionAction', action, nodeId))
// 有序根节点（含题目快照），供模块按 scope + 位置实时派生答案。
provide(ROOT_NODES_KEY, computed(() => model.value.nodes as unknown as EditorNodeLike[]))
provide(ANSWER_SPACE_RULES_KEY, useSubjectAnswerSpaceRules(() => props.subjectId))
const { $api } = useNuxtApp()
provide(STIMULUS_QUESTIONS_KEY, async (stimulusId: number) => {
  const page = await $api<QuestionPage>('/questions', { query: { stimulus_id: stimulusId, size: 200 } })
  return page.items
})

const staleNodeIds = computed(() =>
  collectStaleQuestionNodeIds(model.value, props.questionStatus ?? new Map()),
)

provideMediaSubject(() => props.subjectId)
const { uploadImage } = useImageUpload()
const imagePickerOpen = ref(false)

function insertImage(attrs: UploadedImageAttrs) {
  if (editor.value) insertImageAndContinue(editor.value, { ...attrs })
}

async function insertImageFile(file: File) {
  const attrs = await uploadImage(file)
  if (attrs) insertImage(attrs)
}

function triggerImagePicker() {
  imagePickerOpen.value = true
}

// 含 Word 公式（OMML/MathML）的粘贴：转换器异步加载，先锁定插入区间再按区间插入。
async function handleMathPaste(html: string, from: number, to: number) {
  try {
    const { wordHtmlToTiptapHtml } = await import('@/components/rich-editor/wordMathPaste')
    const converted = wordHtmlToTiptapHtml(html)
    const size = editor.value?.state.doc.content.size ?? 0
    editor.value
      ?.chain()
      .focus()
      .insertContentAt({ from: Math.min(from, size), to: Math.min(to, size) }, converted)
      .run()
  } catch (error) {
    console.error(error)
  }
}

function openInsertMath(isBlock: boolean) {
  const type = isBlock ? 'blockMath' : 'inlineMath'
  requestMathAutofocus()
  editor.value?.chain().focus().insertContent({ type, attrs: { latex: '' } }).run()
}

// --- 公式就地编辑浮层（math-field 渲染在 ProseMirror 之外，避开焦点冲突） ---
const mathEditOpen = ref(false)
const mathEditLatex = ref('')
const mathEditIsBlock = ref(false)
const mathEditPos = ref<number | null>(null)
const mathEditAnchor = ref<HTMLElement | null>(null)

function openMathEditor(params: OpenMathEditorParams) {
  mathEditPos.value = params.pos
  mathEditIsBlock.value = params.isBlock
  mathEditLatex.value = params.latex
  mathEditAnchor.value = params.anchorEl
  // 先关再开，强制浮层在 open false→true 跳变时按当前几何重新定位（同一锚点再次点击也生效）。
  mathEditOpen.value = false
  nextTick(() => { mathEditOpen.value = true })
}
provide(MATH_EDITOR_KEY, openMathEditor)

function removeMathAt(pos: number, isBlock: boolean) {
  const chain = editor.value?.chain().focus()
  if (!chain) return
  if (isBlock) chain.deleteBlockMath({ pos }).run()
  else chain.deleteInlineMath({ pos }).run()
}

function submitMath(latex: string) {
  const pos = mathEditPos.value
  mathEditOpen.value = false
  if (pos == null) return
  if (!latex) {
    removeMathAt(pos, mathEditIsBlock.value)
    return
  }
  const chain = editor.value?.chain().focus()
  if (!chain) return
  if (mathEditIsBlock.value) chain.updateBlockMath({ latex, pos }).run()
  else chain.updateInlineMath({ latex, pos }).run()
}

function deleteMath() {
  const pos = mathEditPos.value
  mathEditOpen.value = false
  if (pos != null) removeMathAt(pos, mathEditIsBlock.value)
}

function cancelMath() {
  mathEditOpen.value = false
  // 取消时若原本是空公式（新插入未填），删除占位节点。
  if (!mathEditLatex.value && mathEditPos.value != null) removeMathAt(mathEditPos.value, mathEditIsBlock.value)
}

// --- 填空长度调整浮层 ---
const blankEditOpen = ref(false)
const blankEditPos = ref<number | null>(null)
const blankEditWidth = ref(4)
const blankEditAnchor = ref<HTMLElement | null>(null)

function openBlankEditor(params: OpenBlankEditorParams) {
  blankEditPos.value = params.pos
  blankEditWidth.value = params.widthEm
  blankEditAnchor.value = params.anchorEl
  blankEditOpen.value = true
}
provide(BLANK_EDITOR_KEY, openBlankEditor)

function updateBlankWidth(widthEm: number) {
  const pos = blankEditPos.value
  if (pos == null) return
  blankEditWidth.value = widthEm
  editor.value?.chain().setBlankWidth(pos, widthEm).run()
}

function removeBlank() {
  const pos = blankEditPos.value
  blankEditOpen.value = false
  if (pos != null) editor.value?.chain().focus().removeBlank(pos).run()
}

function closeBlankEditor() {
  blankEditOpen.value = false
}

function insertBlank() {
  editor.value?.chain().focus().insertBlank().run()
}

function insertTable(options: { rows: number; cols: number; withHeaderRow: boolean }) {
  editor.value?.chain().focus().insertTable(options).run()
}

// --- 题目 / 稿件插入 ---
const questionPickerOpen = ref(false)
const compositionPickerOpen = ref(false)
// 打开 picker 瞬间捕获插入位置：picker 是模态框，编辑器会失焦，focus() 无法可靠回到斜杠处。
const pendingInsertPos = ref<number | null>(null)

function openQuestionPicker() {
  pendingInsertPos.value = editor.value?.state.selection.from ?? null
  questionPickerOpen.value = true
}

function openCompositionPicker() {
  pendingInsertPos.value = editor.value?.state.selection.from ?? null
  compositionPickerOpen.value = true
}

// 把 EditorNode 行转为 PM 块并插入到捕获位置（缺省落到光标）；uid 由 uniqueId 插件去重。
function insertRows(nodes: EditorDocument['nodes']) {
  const pm = editorDocumentToPmDoc({ nodes })
  const content = pm.content ?? []
  const chain = editor.value?.chain().focus()
  if (!chain) return
  if (pendingInsertPos.value != null) chain.insertContentAt(pendingInsertPos.value, content).run()
  else chain.insertContent(content).run()
  pendingInsertPos.value = null
}

function onQuestionsSelected(questions: Question[]) {
  insertRows(questionsToRootNodes(questions))
}

function onCompositionSelected(detail: CompositionDetail) {
  insertRows(cloneNodesForInsert(documentFromNodes(detail.nodes).nodes))
}

// 在光标处插入参考答案模块（预设的“参考答案”标题会被上提为模块前的顶层块；答案由模块按 scope 派生）。
function insertModule() {
  insertRows([DETAIL_PRESETS.summary()])
}

// 拖拽手柄当前指向的顶层块（由 DragHandle 的 onNodeChange 更新），用于块操作菜单。
const handleNode = ref<PMNode | null>(null)
const handlePos = ref(-1)
function onHandleNodeChange(data: { node: PMNode | null; pos: number }) {
  handleNode.value = data.node
  handlePos.value = data.pos
}
function deleteHandleNode() {
  const node = handleNode.value
  const pos = handlePos.value
  if (!node || pos < 0 || !editor.value) return
  editor.value.chain().focus().deleteRange({ from: pos, to: pos + node.nodeSize }).run()
}
function duplicateHandleNode() {
  const node = handleNode.value
  const pos = handlePos.value
  if (!node || pos < 0 || !editor.value) return
  const json = node.toJSON()
  if (json?.attrs) delete json.attrs.uid // 让 UniqueId 重新分配，避免 uid 冲突
  editor.value.chain().focus().insertContentAt(pos + node.nodeSize, json).run()
}
// 在拖拽手柄指向块的上/下方插入空段落并聚焦，供无文本可落脚的相邻块间快速起行。
function insertRowRelative(before: boolean) {
  const node = handleNode.value
  const pos = handlePos.value
  if (!node || pos < 0 || !editor.value) return
  const at = before ? pos : pos + node.nodeSize
  editor.value.chain().insertContentAt(at, { type: 'paragraph' }).setTextSelection(at + 1).focus().run()
}

// --- 块间悬浮「+」插入条：靠近块边界时显示，点击在该缝隙插入空段落 ---
const editorWrapRef = ref<HTMLElement | null>(null)
// 显示时携带插入位置（PM doc 位置）与容器内纵向偏移（px）。
const insertBar = ref<{ pos: number; top: number } | null>(null)
const INSERT_BAR_THRESHOLD = 14

function updateInsertBar(clientY: number) {
  const view = editor.value?.view
  const container = editorWrapRef.value
  if (!view || !container) { insertBar.value = null; return }
  const containerRect = container.getBoundingClientRect()
  const doc = view.state.doc
  const blocks: { pos: number; size: number; top: number; bottom: number }[] = []
  doc.forEach((node, offset) => {
    const dom = view.nodeDOM(offset) as HTMLElement | null
    if (!dom || dom.nodeType !== 1 || typeof dom.getBoundingClientRect !== 'function') return
    const r = dom.getBoundingClientRect()
    blocks.push({ pos: offset, size: node.nodeSize, top: r.top, bottom: r.bottom })
  })
  if (!blocks.length) { insertBar.value = null; return }

  let chosen: { pos: number; top: number } | null = null
  for (const b of blocks) {
    if (clientY < b.top || clientY > b.bottom) continue
    if (clientY - b.top <= INSERT_BAR_THRESHOLD) chosen = { pos: b.pos, top: b.top }
    else if (b.bottom - clientY <= INSERT_BAR_THRESHOLD) chosen = { pos: b.pos + b.size, top: b.bottom }
    break
  }
  if (!chosen) {
    const first = blocks[0]!
    const last = blocks[blocks.length - 1]!
    if (clientY < first.top && first.top - clientY <= INSERT_BAR_THRESHOLD) chosen = { pos: first.pos, top: first.top }
    else if (clientY > last.bottom && clientY - last.bottom <= INSERT_BAR_THRESHOLD) chosen = { pos: last.pos + last.size, top: last.bottom }
  }
  insertBar.value = chosen ? { pos: chosen.pos, top: chosen.top - containerRect.top } : null
}

function onCanvasMouseMove(event: MouseEvent) {
  updateInsertBar(event.clientY)
}
function onCanvasMouseLeave() {
  insertBar.value = null
}
function onInsertBarClick() {
  const pos = insertBar.value?.pos
  if (pos == null || !editor.value) return
  editor.value.chain().insertContentAt(pos, { type: 'paragraph' }).setTextSelection(pos + 1).focus().run()
  insertBar.value = null
}

const editor = useEditor({
  content: editorDocumentToPmDoc(model.value),
  extensions: [
    ...getCompositionExtensions({
      imageResizable: true,
      mathNodeView: createMathNodeView(),
      blankNodeView: createBlankNodeView(),
    }),
    ResetFormatOnEnter,
    // atom 块整块选中时 Enter/Shift+Enter 下方/上方插入空段落。
    BlockInsertKeymap,
    // 按住 Mod（Cmd/Ctrl）拖拽跨块选区；配合 DragHandle 做可视化整块拖动。
    NodeRange,
    Placeholder.configure({ placeholder: () => t('compositionEditor.canvas.placeholder'), showOnlyCurrent: false }),
    CompositionSlashCommand.configure({
      onImageSelect: triggerImagePicker,
      onInsertMath: openInsertMath,
      onInsertQuestion: openQuestionPicker,
      onInsertComposition: openCompositionPicker,
      onInsertModule: insertModule,
    }),
  ],
  editorProps: {
    attributes: {
      class: 'composition-doc prose prose-sm dark:prose-invert max-w-none focus:outline-none min-h-[240px] px-3 py-2 pl-8',
    },
    handleDrop(_view: EditorView, event: DragEvent) {
      const files = event.dataTransfer?.files
      if (files?.length) {
        const image = Array.from(files).find((f) => f.type.startsWith('image/'))
        if (image) {
          event.preventDefault()
          insertImageFile(image)
          return true
        }
      }
      return false
    },
    handlePaste(view: EditorView, event: ClipboardEvent) {
      const html = event.clipboardData?.getData('text/html')
      if (html && WORD_MATH_HTML_RE.test(html)) {
        event.preventDefault()
        const { from, to } = view.state.selection
        handleMathPaste(html, from, to)
        return true
      }
      const items = event.clipboardData?.items
      if (items) {
        for (const item of items) {
          if (item.type.startsWith('image/')) {
            const file = item.getAsFile()
            if (file) {
              event.preventDefault()
              insertImageFile(file)
              return true
            }
          }
        }
      }
      return false
    },
  },
  onUpdate: ({ editor: e }) => {
    model.value = pmDocToEditorDocument(e.getJSON() as never)
  },
  // 键盘把整块选中（NodeSelection）时同步为当前块；鼠标点击由各块自己认领。
  onSelectionUpdate: ({ editor: e }) => {
    const sel = e.state.selection
    if (sel instanceof NodeSelection && PROPERTY_BLOCK_TYPES.has(sel.node.type.name)) {
      const uid = sel.node.attrs.uid as string | undefined
      // 点材料题里的小题时，ProseMirror 仍会选中整道材料题：保留小题的选中。
      const children = sel.node.attrs.children as { id: string }[] | null | undefined
      if (children?.some((child) => child.id === selectedBlockId.value)) return
      if (uid) selectedBlockId.value = uid
    }
  },
})

// 点在块外（正文、空白处）时取消块选中，Inspector 回到“文稿”。
function onCanvasPointerDown(event: PointerEvent) {
  const target = event.target as HTMLElement | null
  if (!target?.closest('[data-composition-block]')) selectedBlockId.value = null
}

/**
 * Inspector 修改块属性：直接改编辑器内对应节点（与 NodeView updateAttributes 同一路径），
 * 不经整篇 setContent，避免重建所有块。材料题内的小题写回其所在材料题的 children。
 */
function updateBlockProps(id: string, nextProps: unknown) {
  const inst = editor.value
  if (!inst) return
  const { state } = inst
  let tr = null as typeof state.tr | null
  state.doc.descendants((node, pos) => {
    if (tr) return false
    if (node.attrs.uid === id) {
      tr = state.tr.setNodeMarkup(pos, undefined, { ...node.attrs, props: nextProps ?? null })
      return false
    }
    const children = node.attrs.children as { id: string; props: unknown }[] | null | undefined
    if (node.type.name === 'questionGroup' && children?.some((child) => child.id === id)) {
      tr = state.tr.setNodeMarkup(pos, undefined, {
        ...node.attrs,
        children: children.map((child) => child.id === id ? { ...child, props: nextProps ?? null } : child),
      })
      return false
    }
    return true
  })
  if (tr) inst.view.dispatch(tr)
}

defineExpose({ updateBlockProps })

// 外部替换文档（加载/保存回填）时重建编辑器内容；与本地编辑一致时不 setContent，避免打断。
watch(
  () => model.value,
  (next) => {
    const inst = editor.value
    if (!inst) return
    const current = pmDocToEditorDocument(inst.getJSON() as never)
    if (JSON.stringify(current) === JSON.stringify(next)) return
    // 兜底：整篇 setContent 会复位选区；若替换时正在聚焦编辑（如冲突重载），跨重建保留光标与焦点。
    const wasFocused = inst.isFocused
    const { from, to } = inst.state.selection
    inst.commands.setContent(editorDocumentToPmDoc(next), { emitUpdate: false })
    if (wasFocused) {
      const size = inst.state.doc.content.size
      inst.commands.setTextSelection({ from: Math.min(from, size), to: Math.min(to, size) })
      inst.commands.focus()
    }
  },
)
</script>

<template>
  <div class="composition-tiptap-canvas rounded-md border border-border bg-background">
    <div
      v-if="staleNodeIds.length"
      class="flex items-center gap-3 rounded-t-md border-b border-warning/30 bg-warning-soft px-4 py-2.5 text-sm"
    >
      <RefreshCw class="h-4 w-4 shrink-0 text-warning" />
      <span class="flex-1">{{ t('compositionEditor.canvas.staleQuestions', { count: staleNodeIds.length }) }}</span>
      <Button
        size="sm" variant="outline"
        :disabled="(props.syncDisabled ?? false) || (props.syncing ?? false)"
        :title="props.syncDisabled ? t('compositionEditor.canvas.saveFirst') : t('compositionEditor.canvas.syncAllHint')"
        @click="emit('sync', staleNodeIds)"
      >
        <Spinner v-if="props.syncing" class="mr-2 h-4 w-4" />
        <RefreshCw v-else class="mr-2 h-4 w-4" />
        {{ t('compositionEditor.canvas.syncAll') }}
      </Button>
    </div>

    <div v-if="editor" class="sticky top-0 z-30 rounded-t-md bg-background">
      <RichEditorToolbar
        :editor="editor"
        allow-heading
        @image="triggerImagePicker"
        @math="openInsertMath"
        @blank="insertBlank"
        @table="insertTable"
      >
        <Tooltip>
          <TooltipTrigger as-child>
            <Button :aria-label="t('questionPicker.title')" type="button" variant="ghost" size="icon" class="size-8" @mousedown.prevent @click="openQuestionPicker">
              <SquareCheckBig class="size-4" />
            </Button>
          </TooltipTrigger>
          <TooltipContent>{{ t('questionPicker.title') }}</TooltipContent>
        </Tooltip>
        <Tooltip>
          <TooltipTrigger as-child>
            <Button :aria-label="t('compositionEditor.picker.title')" type="button" variant="ghost" size="icon" class="size-8" @mousedown.prevent @click="openCompositionPicker">
              <Files class="size-4" />
            </Button>
          </TooltipTrigger>
          <TooltipContent>{{ t('compositionEditor.picker.title') }}</TooltipContent>
        </Tooltip>
        <Tooltip>
          <TooltipTrigger as-child>
            <Button :aria-label="t('compositionEditor.canvas.insertModule')" type="button" variant="ghost" size="icon" class="size-8" @mousedown.prevent @click="insertModule">
              <ListChecks class="size-4" />
            </Button>
          </TooltipTrigger>
          <TooltipContent>{{ t('compositionEditor.canvas.insertModule') }}</TooltipContent>
        </Tooltip>
      </RichEditorToolbar>
    </div>

    <div ref="editorWrapRef" class="relative overflow-hidden rounded-b-md" @mousemove="onCanvasMouseMove" @mouseleave="onCanvasMouseLeave" @pointerdown="onCanvasPointerDown">
      <DragHandle
        v-if="editor"
        :editor="editor"
        class="composition-drag-handle"
        :on-node-change="onHandleNodeChange"
      >
        <DropdownMenu>
          <DropdownMenuTrigger as-child>
            <button type="button" class="flex size-full items-center justify-center" :aria-label="t('compositionEditor.canvas.blockActions')">
              <GripVertical class="size-4 text-muted-foreground" />
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" side="bottom" class="w-40">
            <DropdownMenuItem @click="insertRowRelative(true)">
              <ArrowUpToLine class="mr-2 size-4" />{{ t('compositionEditor.canvas.insertAbove') }}
            </DropdownMenuItem>
            <DropdownMenuItem @click="insertRowRelative(false)">
              <ArrowDownToLine class="mr-2 size-4" />{{ t('compositionEditor.canvas.insertBelow') }}
            </DropdownMenuItem>
            <DropdownMenuItem @click="duplicateHandleNode">
              <Copy class="mr-2 size-4" />{{ t('common.copy') }}
            </DropdownMenuItem>
            <DropdownMenuItem class="text-destructive focus:text-destructive" @click="deleteHandleNode">
              <Trash2 class="mr-2 size-4" />{{ t('common.delete') }}
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </DragHandle>
      <div
        v-if="insertBar"
        class="composition-insert-bar"
        :style="{ top: `${insertBar.top}px` }"
      >
        <button
          type="button"
          class="composition-insert-plus"
          :aria-label="t('compositionEditor.canvas.insertHere')"
          @click="onInsertBarClick"
        >
          <Plus class="size-3.5" />
        </button>
      </div>
      <EditorContent :editor="editor" />
    </div>

    <RichEditorBubbleMenu v-if="editor" :editor="editor" />

    <RichEditorMathPopover
      :open="mathEditOpen"
      :latex="mathEditLatex"
      :display-mode="mathEditIsBlock"
      :anchor-el="mathEditAnchor"
      :can-delete="!!mathEditLatex"
      @submit="submitMath"
      @delete="deleteMath"
      @cancel="cancelMath"
    />

    <RichEditorBlankPopover
      :open="blankEditOpen"
      :width-em="blankEditWidth"
      :anchor-el="blankEditAnchor"
      @update="updateBlankWidth"
      @delete="removeBlank"
      @close="closeBlankEditor"
    />

    <MediaPickerDialog v-model:open="imagePickerOpen" @select="insertImage" />

    <QuestionPicker
      v-model:open="questionPickerOpen"
      :subject-id="props.subjectId ?? null"
      @select="onQuestionsSelected"
    />
    <CompositionPicker
      v-model:open="compositionPickerOpen"
      :subject-id="props.subjectId ?? null"
      :exclude-composition-id="props.compositionId"
      :exclude-scope="props.scope"
      @select="onCompositionSelected"
    />
  </div>
</template>

<style scoped>
.composition-drag-handle {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 1.5rem;
  height: 1.5rem;
  border-radius: 0.25rem;
  cursor: grab;
  transition: background-color 0.15s ease;
}

.composition-drag-handle:active {
  cursor: grabbing;
}

/* 块间悬浮「+」插入条：一条横线 + 左侧圆形加号按钮，居中对齐到目标边界 */
.composition-insert-bar {
  position: absolute;
  left: 0;
  right: 0.5rem;
  height: 0;
  /* 低于题目卡片浮动工具条（z-10），避免线条压在工具条上；工具条不透明背景会遮住穿过的线段。 */
  z-index: 5;
  display: flex;
  align-items: center;
  /* 线条为装饰，不拦截块体点击；仅「+」按钮可点。 */
  pointer-events: none;
}

.composition-insert-bar::after {
  content: '';
  position: absolute;
  left: 1.75rem;
  right: 0.5rem;
  top: -1px;
  height: 2px;
  border-radius: 1px;
  background: var(--primary);
  opacity: 0.45;
  transition: opacity 0.12s ease;
}

.composition-insert-plus {
  position: absolute;
  left: 50%;
  top: 0;
  z-index: 1;
  transform: translate(-50%, -50%);
  display: flex;
  align-items: center;
  justify-content: center;
  width: 1.25rem;
  height: 1.25rem;
  border-radius: 9999px;
  color: var(--primary-foreground);
  background: var(--primary);
  box-shadow: 0 1px 2px rgb(0 0 0 / 0.15);
  cursor: pointer;
  pointer-events: auto;
  transition: transform 0.12s ease;
}

.composition-insert-plus:hover {
  transform: translate(-50%, -50%) scale(1.12);
}

.composition-insert-bar:hover::after {
  opacity: 1;
}

:deep(.ProseMirror) {
  outline: none;
}

:deep(.ProseMirror .is-empty::before) {
  content: attr(data-placeholder);
  color: var(--muted-foreground);
  float: left;
  height: 0;
  pointer-events: none;
}

:deep(.composition-page-break) {
  height: 0;
  border-top: 2px dashed var(--border);
  margin: 1rem 0;
}

/* 图片缩放手柄：tiptap 内置 ResizableNodeView 只写 data-* 属性，不带任何可见样式 */
:deep([data-resize-handle]) {
  width: 10px;
  height: 10px;
  background: var(--background);
  border: 2px solid var(--primary);
  border-radius: 2px;
  opacity: 0;
  pointer-events: none;
  transition: opacity 0.15s ease;
}

:deep([data-resize-wrapper]:hover [data-resize-handle]),
:deep(.ProseMirror-selectednode [data-resize-handle]) {
  opacity: 1;
  pointer-events: auto;
}

:deep([data-resize-handle='top-left']),
:deep([data-resize-handle='bottom-right']) {
  cursor: nwse-resize;
}

:deep([data-resize-handle='top-right']),
:deep([data-resize-handle='bottom-left']) {
  cursor: nesw-resize;
}

:deep(.tableWrapper) {
  overflow-x: auto;
}

:deep(.ProseMirror table) {
  border-collapse: collapse;
  table-layout: fixed;
  width: 100%;
  overflow: hidden;
}

:deep(.ProseMirror td),
:deep(.ProseMirror th) {
  vertical-align: top;
  box-sizing: border-box;
  position: relative;
  border: 1px solid var(--border);
  padding: 0.35em 0.6em;
}

:deep(.ProseMirror td:not([data-colwidth])),
:deep(.ProseMirror th:not([data-colwidth])) {
  min-width: var(--default-cell-min-width);
}

:deep(.ProseMirror th) {
  background-color: var(--muted);
  font-weight: 600;
  text-align: left;
}

:deep(.ProseMirror .selectedCell)::after {
  content: '';
  position: absolute;
  inset: 0;
  background: color-mix(in srgb, var(--primary) 15%, transparent);
  pointer-events: none;
  z-index: 2;
}

:deep(.ProseMirror .column-resize-handle) {
  position: absolute;
  right: -2px;
  top: 0;
  bottom: 0;
  width: 4px;
  z-index: 20;
  background-color: var(--primary);
  pointer-events: none;
}

:deep(.ProseMirror.resize-cursor) {
  cursor: col-resize;
}
</style>
