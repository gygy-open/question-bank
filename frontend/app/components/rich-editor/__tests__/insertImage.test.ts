import { describe, it, expect } from 'vitest'
import { Editor } from '@tiptap/core'
import type { RichDoc } from '@/types'
import { getSchemaExtensions } from '../schemaExtensions'
import { normalizeRichDoc } from '../richDoc'
import { insertImageAndContinue } from '../insertImage'

function makeEditor(content: RichDoc | string) {
    const element = document.createElement('div')
    document.body.appendChild(element)
    return new Editor({ element, extensions: getSchemaExtensions({ imageResizable: true }), content })
}

const img = (src: string) => ({ type: 'image', attrs: { src } })

function imageRows(editor: Editor): string[][] {
    const rows: string[][] = []
    editor.state.doc.descendants((node) => {
        if (node.isTextblock) {
            const srcs: string[] = []
            node.forEach((child) => {
                if (child.type.name === 'image') srcs.push(child.attrs.src)
            })
            if (srcs.length) rows.push(srcs)
            return false
        }
        return true
    })
    return rows
}

describe('insertImageAndContinue', () => {
    it.each([
        ['空段落', '<p></p>', 1],
        ['段尾', '<p>hello</p>', 6],
    ])('%s连续插入的图片并排在同一行', (_label, html, pos) => {
        const editor = makeEditor(html)
        editor.commands.setTextSelection(pos)
        for (const src of ['/a.png', '/b.png', '/c.png']) {
            insertImageAndContinue(editor, { src })
        }
        expect(imageRows(editor)).toEqual([['/a.png', '/b.png', '/c.png']])
        editor.destroy()
    })
})

describe('normalizeRichDoc', () => {
    it('把块级位置上的旧图片包进段落，加载后可正常插入', () => {
        const legacy: RichDoc = {
            type: 'doc',
            content: [
                { type: 'paragraph', content: [{ type: 'text', text: '题干' }] },
                { type: 'image', attrs: { src: '/a.png', align: 'center' } },
                img('/b.png'),
                { type: 'bulletList', content: [{ type: 'listItem', content: [{ type: 'paragraph' }, img('/c.png')] }] },
            ],
        }
        const fixed = normalizeRichDoc(legacy)
        expect(fixed?.content?.map((n) => n.type)).toEqual(['paragraph', 'paragraph', 'paragraph', 'bulletList'])
        expect(fixed?.content?.[1]).toEqual({ type: 'paragraph', attrs: { textAlign: 'center' }, content: [img('/a.png')] })

        const editor = makeEditor(fixed)
        expect(() => editor.state.doc.check()).not.toThrow()
        expect(imageRows(editor)).toEqual([['/a.png'], ['/b.png'], ['/c.png']])
        editor.commands.focus('end')
        insertImageAndContinue(editor, { src: '/d.png' })
        editor.destroy()
    })

    it('合法文档原样返回', () => {
        const ok: RichDoc = { type: 'doc', content: [{ type: 'paragraph', content: [{ type: 'text', text: 'x' }, img('/a.png')] }] }
        expect(normalizeRichDoc(ok)).toBe(ok)
    })
})
