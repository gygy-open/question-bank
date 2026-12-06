import type { Editor } from '@tiptap/vue-3'
import { AlignLeft, AlignCenter, AlignRight } from '@lucide/vue'
import type { ToolbarItem } from './inlineFormatItems'
import type { ImageAlign } from './schemaExtensions'

/**
 * 图片对齐按钮（气泡菜单选中图片时展示）。
 * 行内图片（题目编辑器）对齐其所在段落，同一行可并排多张图；
 * 块级图片（组稿编辑器）写入自身 align 属性，'left' 落回默认值 null。
 */
export function getImageAlignFormatItems(editor: Editor): ToolbarItem[] {
    const items: { labelKey: string; icon: typeof AlignLeft; align: ImageAlign }[] = [
        { labelKey: 'richEditor.imageAlign.left', icon: AlignLeft, align: 'left' },
        { labelKey: 'richEditor.imageAlign.center', icon: AlignCenter, align: 'center' },
        { labelKey: 'richEditor.imageAlign.right', icon: AlignRight, align: 'right' },
    ]
    const isInline = () => !!editor.schema.nodes.image?.isInline

    return items.map(({ labelKey, icon, align }) => ({
        labelKey,
        icon,
        action: () => {
            const chain = editor.chain().focus()
            if (isInline()) {
                ;(align === 'left' ? chain.unsetTextAlign() : chain.setTextAlign(align)).run()
            } else {
                chain.updateAttributes('image', { align: align === 'left' ? null : align }).run()
            }
        },
        isActive: () => {
            const current = isInline()
                ? editor.state.selection.$from.parent.attrs.textAlign
                : editor.getAttributes('image').align
            return (current ?? 'left') === align
        },
    }))
}
