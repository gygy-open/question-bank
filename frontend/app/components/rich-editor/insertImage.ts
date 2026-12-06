import type { Editor } from '@tiptap/core'
import { NodeSelection, TextSelection } from '@tiptap/pm/state'

/**
 * 在光标处插入图片，并把光标放到图片之后。
 * 插入后若选区落成刚插入图片的 NodeSelection，下一次插入会直接替换掉这张图，
 * 表现为“无法连续插入图片”。块级图片（组稿编辑器）后面没有段落时补一个。
 */
export function insertImageAndContinue(editor: Editor, attrs: Record<string, unknown>): void {
    editor
        .chain()
        .focus()
        .insertContent({ type: 'image', attrs })
        .command(({ tr }) => {
            const sel = tr.selection
            if (!(sel instanceof NodeSelection) || sel.node.type.name !== 'image') {
                return true
            }
            const after = sel.to
            if (sel.node.isInline) {
                tr.setSelection(TextSelection.create(tr.doc, after))
                return true
            }
            const $after = tr.doc.resolve(after)
            if ($after.nodeAfter?.isTextblock) {
                tr.setSelection(TextSelection.create(tr.doc, after + 1))
                return true
            }
            const paragraph = tr.doc.type.schema.nodes.paragraph
            const index = $after.index()
            if (paragraph && $after.parent.canReplaceWith(index, index, paragraph)) {
                tr.insert(after, paragraph.create())
                tr.setSelection(TextSelection.create(tr.doc, after + 1))
            }
            return true
        })
        .run()
}
