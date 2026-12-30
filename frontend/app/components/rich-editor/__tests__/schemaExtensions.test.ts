import { describe, it, expect } from 'vitest'
import { generateHTML, generateJSON } from '@tiptap/core'
import type { RichDoc, RichDocNode } from '@/types'
import { getSchemaExtensions, clampBlankWidthEm } from '../schemaExtensions'
import { richContentFixture } from './richContent.fixture'

describe('getSchemaExtensions schema 契约', () => {
    const html = generateHTML(richContentFixture, getSchemaExtensions())

    it('转换 fixture 产出非空 HTML', () => {
        expect(html).toBeTruthy()
        expect(html.length).toBeGreaterThan(0)
    })

    it('包含 table 节点', () => {
        expect(html).toContain('<table')
        expect(html).toContain('</table>')
    })

    it('包含 blank 节点及其 blankId', () => {
        expect(html).toContain('data-type="blank"')
        expect(html).toContain('data-blank-id="blk_fixture_1"')
    })

    it('缺省 widthEm 的 blank 渲染默认宽度', () => {
        expect(html).toContain('data-width-em="4"')
        expect(html).toContain('width: 4em')
    })

    it('包含 math 节点（携带 data-latex）', () => {
        expect(html).toContain('data-latex')
        expect(html).toContain('a^2 + b^2')
    })

    it('包含 image 节点', () => {
        expect(html).toContain('<img')
        expect(html).toContain('https://example.com/diagram.png')
    })

    it('audio 节点渲染为播放器并可往返解析', () => {
        const doc: RichDoc = {
            type: 'doc',
            content: [{ type: 'audio', attrs: { assetId: 9, src: '/api/v1/media/9/content', title: '听力' } }],
        }
        const audioHtml = generateHTML(doc, getSchemaExtensions())
        expect(audioHtml).toContain('<audio')
        expect(audioHtml).toContain('data-asset-id="9"')
        expect(audioHtml).toContain('controls')
        const parsed = generateJSON(audioHtml, getSchemaExtensions())
        expect(parsed.content[0]).toMatchObject({ type: 'audio', attrs: { assetId: 9, src: '/api/v1/media/9/content', title: '听力' } })
    })
})
describe('blank widthEm 渲染与规整', () => {
    function blankHtml(widthEm: unknown): string {
        const doc: RichDoc = {
            type: 'doc',
            content: [
                {
                    type: 'paragraph',
                    content: [{ type: 'blank', attrs: { blankId: 'b1', widthEm } }],
                },
            ],
        }
        return generateHTML(doc, getSchemaExtensions())
    }

    it('按 widthEm 输出对应宽度', () => {
        expect(blankHtml(8)).toContain('width: 8em')
        expect(blankHtml(8)).toContain('data-width-em="8"')
    })

    it('从 HTML 回读 widthEm', () => {
        const doc = generateJSON(
            '<p><span data-type="blank" data-blank-id="b1" data-width-em="8"></span></p>',
            getSchemaExtensions(),
        )
        expect(doc.content?.[0]?.content?.[0]?.attrs).toMatchObject({
            blankId: 'b1',
            widthEm: 8,
        })
    })

    it('越界 widthEm 被夹到 [2, 30]', () => {
        expect(blankHtml(1)).toContain('width: 2em')
        expect(blankHtml(99)).toContain('width: 30em')
    })

    it('clampBlankWidthEm 处理非法输入回退默认', () => {
        expect(clampBlankWidthEm(undefined)).toBe(4)
        expect(clampBlankWidthEm('abc')).toBe(4)
        expect(clampBlankWidthEm(NaN)).toBe(4)
        expect(clampBlankWidthEm(1)).toBe(2)
        expect(clampBlankWidthEm(31)).toBe(30)
        expect(clampBlankWidthEm(6.4)).toBe(6)
    })
})

describe('代码块与带序号的填空', () => {
    it('渲染代码块并保留缩进，填空保留序号', () => {
        const code = 'for i in a:\n    s += 1'
        const doc = {
            type: 'doc',
            content: [
                { type: 'codeBlock', attrs: { language: 'python' }, content: [{ type: 'text', text: code }] },
                { type: 'paragraph', content: [{ type: 'blank', attrs: { blankId: 'b1', label: '①' } }] },
            ],
        }
        const html = generateHTML(doc, getSchemaExtensions())
        expect(html).toContain('<pre')
        expect(html).toContain(code)
        expect(html).toContain('data-label="①"')
        expect(generateJSON(html, getSchemaExtensions()).content?.[1]?.content?.[0]?.attrs?.label).toBe('①')
    })
})

describe('image align 渲染与回读', () => {
    function imageDoc(align: unknown): RichDocNode {
        return {
            type: 'doc',
            content: [{ type: 'image', attrs: { src: '/x.png', align } }],
        }
    }

    it('align 为 center/right 时输出 data-align', () => {
        expect(generateHTML(imageDoc('center'), getSchemaExtensions())).toContain('data-align="center"')
        expect(generateHTML(imageDoc('right'), getSchemaExtensions())).toContain('data-align="right"')
    })

    it('align 缺省/为空不输出 data-align', () => {
        expect(generateHTML(imageDoc(null), getSchemaExtensions())).not.toContain('data-align')
    })

    it('从 HTML 回读 align', () => {
        const doc = generateJSON('<img src="/x.png" data-align="right">', getSchemaExtensions())
        expect(doc.content?.[0]?.content?.[0]?.attrs).toMatchObject({ align: 'right' })
    })
})

describe('image assetId 渲染与回读', () => {
    it('assetId 经 data-asset-id 往返', () => {
        const html = generateHTML(
            { type: 'doc', content: [{ type: 'image', attrs: { src: '/api/v1/media/7/content', assetId: 7 } }] },
            getSchemaExtensions(),
        )
        expect(html).toContain('data-asset-id="7"')
        const doc = generateJSON(html, getSchemaExtensions())
        // 行内图片回读时落在段落内。
        expect(doc.content?.[0]?.content?.[0]?.attrs).toMatchObject({ assetId: 7, src: '/api/v1/media/7/content' })
    })

    it('非法 data-asset-id 回读为 null', () => {
        const doc = generateJSON('<img src="/x.png" data-asset-id="abc">', getSchemaExtensions())
        expect(doc.content?.[0]?.content?.[0]?.attrs?.assetId).toBeNull()
    })
})
