// 组稿单文档专用斜杠命令：在 rich-editor 的斜杠基础上补齐顶层块（标题/引用/代码/分隔线/
// 表格/分页），并复用 SlashCommandList 渲染器与 SlashCommandItem 形状。
// 不输入时只列试卷常用项（最近用过的置顶），输入后在全部命令里按匹配度搜索（lib/slashMenu）。
import type { Component } from 'vue'
import type { Editor, Range } from '@tiptap/core'
import { Extension } from '@tiptap/core'
import { VueRenderer } from '@tiptap/vue-3'
import Suggestion from '@tiptap/suggestion'
import { TextSelection } from '@tiptap/pm/state'
import type { SuggestionKeyDownProps, SuggestionProps } from '@tiptap/suggestion'
import {
  Type, Heading1, Heading2, Heading3, List, ListOrdered, Quote, Code, Minus,
  Table as TableIcon, Sigma, SquareSigma, ImageIcon, SeparatorHorizontal,
  SquareCheckBig, Files, ListChecks, PencilLine,
} from '@lucide/vue'
import SlashCommandList from '@/components/rich-editor/SlashCommandList.vue'
import { resolveAnswerSpacePropsOrFallback } from '@/lib/answerSpaceRules'
import { translate } from '@/lib/locale'
import { pushRecent, rankSlashItems } from '@/lib/slashMenu'

export interface CompositionSlashOptions {
  onImageSelect?: () => void
  onInsertMath?: (isBlock: boolean) => void
  onInsertQuestion?: () => void
  onInsertComposition?: () => void
  onInsertModule?: () => void
  /** 没有匹配的命令时，把输入内容带进题库选题器搜索。 */
  onSearchQuestions?: (query: string) => void
}

// 与 rich-editor SlashCommandItem 同形，但 command 的 options 用组稿版。
interface CompositionSlashItem {
  key: string
  title: string
  icon: Component
  aliases?: string[]
  /** Markdown 快捷输入，菜单里淡色提示，教会更快的路径。 */
  hint?: string
  command: (opts: { editor: Editor; range: Range; options: CompositionSlashOptions }) => void
}

// 定义里只存 i18n key，查询时再翻译，保证切换语言后菜单文案随之更新。
interface CompositionSlashItemDef extends Omit<CompositionSlashItem, 'title' | 'key'> {
  titleKey: string
}

// 不输入时显示的常用项：这是试卷编辑器，最常做的是放题目、留作答区、分页。
const FEATURED = ['question', 'answerSpace', 'pageBreak', 'answerModule', 'composition', 'image', 'inlineMath']
const RECENT_STORAGE_KEY = 'qb-composition-slash-recent'

function readRecent(): string[] {
  try {
    const value = JSON.parse(localStorage.getItem(RECENT_STORAGE_KEY) ?? '[]')
    return Array.isArray(value) ? value.filter((key): key is string => typeof key === 'string') : []
  } catch {
    return []
  }
}
function recordRecent(key: string) {
  try {
    localStorage.setItem(RECENT_STORAGE_KEY, JSON.stringify(pushRecent(readRecent(), key)))
  } catch {
    // 本地存储不可用时只是没有“最近使用”，不影响命令本身。
  }
}

const ITEMS: CompositionSlashItemDef[] = [
  {
    titleKey: 'compositionEditor.slash.items.paragraph', icon: Type, aliases: ['paragraph', 'text', 'zhengwen', 'p'],
    command: ({ editor, range }) => editor.chain().focus().deleteRange(range).setParagraph().run(),
  },
  {
    titleKey: 'compositionEditor.slash.items.heading1', hint: '#', icon: Heading1, aliases: ['h1', 'heading', 'biaoti'],
    command: ({ editor, range }) => editor.chain().focus().deleteRange(range).setHeading({ level: 1 }).run(),
  },
  {
    titleKey: 'compositionEditor.slash.items.heading2', hint: '##', icon: Heading2, aliases: ['h2', 'heading', 'biaoti'],
    command: ({ editor, range }) => editor.chain().focus().deleteRange(range).setHeading({ level: 2 }).run(),
  },
  {
    titleKey: 'compositionEditor.slash.items.heading3', hint: '###', icon: Heading3, aliases: ['h3', 'heading', 'biaoti'],
    command: ({ editor, range }) => editor.chain().focus().deleteRange(range).setHeading({ level: 3 }).run(),
  },
  {
    titleKey: 'compositionEditor.slash.items.bulletList', hint: '-', icon: List, aliases: ['bullet', 'ul', 'list', 'liebiao'],
    command: ({ editor, range }) => editor.chain().focus().deleteRange(range).toggleBulletList().run(),
  },
  {
    titleKey: 'compositionEditor.slash.items.orderedList', hint: '1.', icon: ListOrdered, aliases: ['ordered', 'ol', 'number', 'liebiao'],
    command: ({ editor, range }) => editor.chain().focus().deleteRange(range).toggleOrderedList().run(),
  },
  {
    titleKey: 'compositionEditor.slash.items.quote', hint: '>', icon: Quote, aliases: ['quote', 'blockquote', 'yinyong'],
    command: ({ editor, range }) => editor.chain().focus().deleteRange(range).toggleBlockquote().run(),
  },
  {
    titleKey: 'compositionEditor.slash.items.codeBlock', hint: '```', icon: Code, aliases: ['code', 'codeblock', 'daima'],
    command: ({ editor, range }) => editor.chain().focus().deleteRange(range).toggleCodeBlock().run(),
  },
  {
    titleKey: 'compositionEditor.slash.items.divider', hint: '---', icon: Minus, aliases: ['hr', 'divider', 'rule', 'fengexian'],
    command: ({ editor, range }) => editor.chain().focus().deleteRange(range).setHorizontalRule().run(),
  },
  {
    titleKey: 'compositionEditor.slash.items.table', icon: TableIcon, aliases: ['table', 'biaoge'],
    command: ({ editor, range }) =>
      editor.chain().focus().deleteRange(range).insertTable({ rows: 2, cols: 2, withHeaderRow: true }).run(),
  },
  {
    titleKey: 'compositionEditor.slash.items.pageBreak', icon: SeparatorHorizontal, aliases: ['pagebreak', 'page', 'fenye'],
    command: ({ editor, range }) =>
      // 插入后把光标放到下一行：否则分页符保持整块选中，接着打字就会把它替换掉。
      editor.chain().focus().deleteRange(range).insertContent({ type: 'pageBreak' }).command(({ tr, state }) => {
        const after = tr.selection.to
        if (!tr.doc.resolve(after).nodeAfter?.isTextblock) tr.insert(after, state.schema.nodes.paragraph!.create())
        tr.setSelection(TextSelection.create(tr.doc, after + 1))
        return true
      }).run(),
  },
  {
    titleKey: 'compositionEditor.slash.items.answerSpace', icon: PencilLine,
    aliases: ['answer', 'space', 'zuoda', 'kongbai', 'liubai', 'zuodakongjian'],
    command: ({ editor, range }) => {
      // 根层插入无题目上下文，取与后端一致的兜底规则。
      const { lines, style } = resolveAnswerSpacePropsOrFallback(null, null)
      return editor.chain().focus().deleteRange(range)
        .insertContent({ type: 'answerSpace', attrs: { lines, style } }).run()
    },
  },
  {
    titleKey: 'compositionEditor.slash.items.question', icon: SquareCheckBig, aliases: ['question', 'timu', 'q'],
    command: ({ editor, range, options }) => {
      editor.chain().focus().deleteRange(range).run()
      options.onInsertQuestion?.()
    },
  },
  {
    titleKey: 'compositionEditor.slash.items.composition', icon: Files, aliases: ['composition', 'gaojian', 'insert'],
    command: ({ editor, range, options }) => {
      editor.chain().focus().deleteRange(range).run()
      options.onInsertComposition?.()
    },
  },
  {
    titleKey: 'compositionEditor.slash.items.answerModule', icon: ListChecks, aliases: ['module', 'answer', 'canhkao', 'daan', 'mokuai'],
    command: ({ editor, range, options }) => {
      editor.chain().focus().deleteRange(range).run()
      options.onInsertModule?.()
    },
  },
  {
    titleKey: 'compositionEditor.slash.items.image', icon: ImageIcon, aliases: ['image', 'img', 'picture', 'tupian'],
    command: ({ editor, range, options }) => {
      editor.chain().focus().deleteRange(range).run()
      options.onImageSelect?.()
    },
  },
  {
    titleKey: 'compositionEditor.slash.items.inlineMath', icon: Sigma, aliases: ['inline math', 'formula', 'gongshi', 'latex'],
    command: ({ editor, range, options }) => {
      editor.chain().focus().deleteRange(range).run()
      options.onInsertMath?.(false)
    },
  },
  {
    titleKey: 'compositionEditor.slash.items.blockMath', icon: SquareSigma, aliases: ['block math', 'formula', 'gongshi', 'latex'],
    command: ({ editor, range, options }) => {
      editor.chain().focus().deleteRange(range).run()
      options.onInsertMath?.(true)
    },
  },
]

function getSuggestionItems(query: string): CompositionSlashItem[] {
  const items = ITEMS.map(({ titleKey, ...rest }) => ({
    ...rest,
    key: titleKey.split('.').at(-1)!,
    title: translate(titleKey),
  }))
  return rankSlashItems(items, query, { featured: FEATURED, recent: readRecent() }).items
}

function createRenderer(options: CompositionSlashOptions) {
  let component: VueRenderer | null = null
  let unmount: (() => void) | null = null
  // 不输入时提示还能搜什么；搜不到时给一个不白输的去处：拿这段文字去题库找题。
  const listProps = (props: SuggestionProps<CompositionSlashItem>) => {
    const query = props.query.trim()
    return {
      ...props,
      footer: query ? undefined : translate('compositionEditor.slash.moreHint'),
      emptyAction: query && options.onSearchQuestions
        ? {
            label: translate('compositionEditor.slash.searchBank', { query }),
            run: () => {
              props.editor.chain().focus().deleteRange(props.range).run()
              options.onSearchQuestions?.(query)
            },
          }
        : undefined,
    }
  }
  return {
    onStart: (props: SuggestionProps<CompositionSlashItem>) => {
      component = new VueRenderer(SlashCommandList, { props: listProps(props), editor: props.editor })
      if (!props.clientRect) return
      unmount = props.mount(component.element as HTMLElement)
    },
    onUpdate: (props: SuggestionProps<CompositionSlashItem>) => component?.updateProps(listProps(props)),
    onKeyDown: (props: SuggestionKeyDownProps): boolean => {
      if (props.event.key === 'Escape') return false
      return component?.ref?.onKeyDown(props) ?? false
    },
    onExit: () => {
      unmount?.()
      component?.destroy()
      component = null
      unmount = null
    },
  }
}

export const CompositionSlashCommand = Extension.create<CompositionSlashOptions>({
  name: 'compositionSlashCommand',

  addOptions() {
    return { onImageSelect: undefined, onInsertMath: undefined }
  },

  addProseMirrorPlugins() {
    const options = this.options
    return [
      Suggestion<CompositionSlashItem>({
        editor: this.editor,
        char: '/',
        allowSpaces: false,
        startOfLine: false,
        items: ({ query }: { query: string }) => getSuggestionItems(query),
        command: ({ editor, range, props }: { editor: Editor; range: Range; props: CompositionSlashItem }) => {
          recordRecent(props.key)
          props.command({ editor, range, options })
        },
        render: () => createRenderer(options),
      }),
    ]
  },
})
