<script setup lang="ts">
// 组稿「单一 tiptap 文档」画布：连续编辑 + DragHandle 拖块 + NodeRange 跨块选区，
// 并镜像 RichEditor 的外围（Math/Blank 就地编辑、斜杠命令、工具栏、气泡菜单、图片）。
import { ref, computed, watch, provide, nextTick } from 'vue'
import type { EditorView } from '@tiptap/pm/view'
import type { Node as PMNode } from '@tiptap/pm/model'
import { useEditor, EditorContent } from '@tiptap/vue-3'
import Placeholder from '@tiptap/extension-placeholder'
import { NodeRange } from '@tiptap/extension-node-range'
import { DragHandle } from '@tiptap/extension-drag-handle-vue-3'
import { ChevronDown, GripVertical, SquareCheckBig, Files, ListChecks, Copy, Trash2, ArrowUpToLine, ArrowDownToLine } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { ButtonGroup } from '@/components/ui/button-group'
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
  cloneNodesForInsert, questionsToRootNodes, DETAIL_PRESETS,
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
  QUESTION_ACTION_KEY, BLOCK_SELECTION_KEY, INSERT_PARAGRAPH_KEY, type EditorNodeLike, type QuestionNodeAction,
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
  // 题目版本状态与同步进行中（进行中时禁用块上的同步/撤销）。
  questionStatus?: Map<number, QuestionRevisionStatus>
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
provide(SYNC_DISABLED_KEY, computed(() => props.syncing ?? false))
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

const questionPickerKeyword = ref('')
function openQuestionPicker(keyword?: unknown) {
  pendingInsertPos.value = editor.value?.state.selection.from ?? null
  questionPickerKeyword.value = typeof keyword === 'string' ? keyword : ''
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
    Placeholder.configure({ placeholder: () => t('compositionEditor.canvas.placeholder') }),
    CompositionSlashCommand.configure({
      onImageSelect: triggerImagePicker,
      onInsertMath: openInsertMath,
      onInsertQuestion: () => openQuestionPicker(),
      onSearchQuestions: (query: string) => openQuestionPicker(query),
      onInsertComposition: openCompositionPicker,
      onInsertModule: insertModule,
    }),
  ],
  editorProps: {
    attributes: {
      class: 'composition-doc prose prose-sm dark:prose-invert max-w-none focus:outline-none min-h-[60vh] px-[var(--paper-pad-x)] py-[var(--paper-pad-y)]',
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
  onFocus: () => { focused.value = true },
  onBlur: () => { focused.value = false },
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

provide(INSERT_PARAGRAPH_KEY, (blockId, before) => {
  const inst = editor.value
  if (!inst) return
  let at = -1
  inst.state.doc.forEach((node, offset) => {
    if (at < 0 && node.attrs.uid === blockId) at = before ? offset : offset + node.nodeSize
  })
  if (at < 0) return
  inst.chain().insertContentAt(at, { type: 'paragraph' }).setTextSelection(at + 1).focus().run()
  selectedBlockId.value = null
})

// --- 纸面 ---
const paperRef = ref<HTMLElement | null>(null)
const isEmpty = computed(() => editor.value?.isEmpty ?? false)
const focused = ref(false)

// 点在纸张以外的桌面上：取消块选中，并把光标落到最近处（纸张上方 → 文首，下方 → 文末），不留“点了没反应”的空白。
function onDeskPointerDown(event: PointerEvent) {
  if (event.target !== event.currentTarget) return
  const inst = editor.value
  const paper = paperRef.value
  if (!inst || !paper) return
  event.preventDefault()
  selectedBlockId.value = null
  const rect = paper.getBoundingClientRect()
  if (event.clientY >= rect.bottom) return void inst.commands.focus('end')
  if (event.clientY <= rect.top) return void inst.commands.focus('start')
  const content = inst.view.dom.getBoundingClientRect()
  const left = Math.min(Math.max(event.clientX, content.left + 64), content.right - 64)
  const hit = inst.view.posAtCoords({ left, top: event.clientY })
  if (hit) inst.chain().focus().setTextSelection(hit.pos).run()
  else inst.commands.focus()
}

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
  <div class="composition-tiptap-canvas flex flex-col">
    <!-- 格式栏：吸顶在内容区顶部（页面工具栏下方），比纸张略宽，避免控件换行 -->
    <div v-if="editor" class="material sticky top-0 z-10 border-b border-border/60">
      <div class="mx-auto w-full max-w-[64rem] px-2">
        <RichEditorToolbar
          :editor="editor"
          allow-heading
          flush
          @image="triggerImagePicker"
          @math="openInsertMath"
          @blank="insertBlank"
          @table="insertTable"
        >
          <!-- 插入：最常用的“题目”直接点，其余在 ▾ 里（拆分按钮） -->
          <ButtonGroup>
            <Button type="button" variant="ghost" size="sm" class="h-8 gap-1.5 px-2" @mousedown.prevent @click="openQuestionPicker">
              <SquareCheckBig class="size-4" />{{ t('compositionEditor.canvas.insertQuestion') }}
            </Button>
            <DropdownMenu>
              <DropdownMenuTrigger as-child>
                <Button type="button" variant="ghost" size="icon" class="size-8" :aria-label="t('compositionEditor.canvas.insertMore')" :title="t('compositionEditor.canvas.insertMore')" @mousedown.prevent>
                  <ChevronDown class="size-4" />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="start" class="w-56">
                <DropdownMenuItem @click="openQuestionPicker">
                  <SquareCheckBig class="mr-2 size-4" />{{ t('questionPicker.title') }}
                </DropdownMenuItem>
                <DropdownMenuItem @click="openCompositionPicker">
                  <Files class="mr-2 size-4" />{{ t('compositionEditor.picker.title') }}
                </DropdownMenuItem>
                <DropdownMenuItem @click="insertModule">
                  <ListChecks class="mr-2 size-4" />{{ t('compositionEditor.canvas.insertModule') }}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </ButtonGroup>
        </RichEditorToolbar>
      </div>
    </div>

    <!-- 桌面：点纸张以外的地方也能落笔（纸张下方 → 文末） -->
    <div class="composition-desk flex-1 px-4 pb-24 pt-6" @pointerdown="onDeskPointerDown">
      <div v-if="$slots.notices" class="mx-auto mb-6 w-full max-w-[52rem] space-y-3 empty:hidden">
        <slot name="notices" />
      </div>
      <div ref="paperRef" class="composition-paper relative mx-auto w-full max-w-[52rem] border border-border/60 bg-background" @pointerdown="onCanvasPointerDown">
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
      <EditorContent :editor="editor" />
      <!-- 空文稿（未聚焦时）：说明怎么开始，并给出最常用的第一步；聚焦后交给编辑器自己的占位文字 -->
      <div v-if="editor && isEmpty && !focused" class="composition-empty pointer-events-none absolute inset-x-0 space-y-3">
        <p class="text-callout text-muted-foreground">{{ t('compositionEditor.canvas.emptyHint') }}</p>
        <Button type="button" variant="outline" size="sm" class="pointer-events-auto" @mousedown.prevent @click="openQuestionPicker">
          <SquareCheckBig class="mr-2 size-4" />{{ t('compositionEditor.canvas.insertFromBank') }}
        </Button>
      </div>
      </div>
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
      :initial-keyword="questionPickerKeyword"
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
/* 桌面与纸张：纸张约 A4 宽，所见即所得地对应导出的试卷。页边距用变量，分页缝隙据此铺满纸宽。 */
.composition-desk {
  --desk: color-mix(in oklab, var(--muted), var(--foreground) 3%);
  background: var(--desk);
}

/* 深色下纸张仍要比桌面“亮”一层，桌面压暗 */
.composition-desk:where(.dark *) {
  --desk: color-mix(in oklab, var(--background), black 35%);
}

.composition-paper {
  --paper-pad-x: 1.5rem;
  --paper-pad-y: 2rem;
}

@media (min-width: 640px) {
  .composition-paper {
    --paper-pad-x: 3.5rem;
    --paper-pad-y: 3rem;
  }
}

.composition-empty {
  top: calc(var(--paper-pad-y) + 0.5rem);
  padding-inline: var(--paper-pad-x);
}

/* 间隙光标：两个整块（题目、材料题…）之间、或文末整块之后可直接点击落笔；画成一条横跨的细光标，便于看见 */
:deep(.ProseMirror-gapcursor::after) {
  width: 100%;
  border-top: 2px solid var(--tint);
  animation: composition-gapcursor-blink 1.1s steps(2, start) infinite;
}

@keyframes composition-gapcursor-blink {
  to { visibility: hidden; }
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
  /* 分页：两张纸之间露出一段桌面（向两侧铺过页边距，盖住纸张左右边框） */
  height: 1.5rem;
  margin: 2.5rem calc(-1 * var(--paper-pad-x) - 1px);
  background: var(--desk);
  border-block: 1px solid color-mix(in oklab, var(--border) 60%, transparent);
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
