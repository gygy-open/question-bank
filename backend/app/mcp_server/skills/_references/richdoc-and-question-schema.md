# RichDoc & Question Schema Reference

Every rich-text field on a question or material (`content`, `options[].content`, `answer` rich-text fields, `thinking`, `analysis`, `summary`) MUST be a **Tiptap JSON document (`RichDoc`)** whose root is `{"type": "doc", "content": [...]}`. Never pass a raw string or raw Markdown string for a `RichDoc` field.

## 1. RichDoc Building Blocks

### Paragraph & Text Marks
```json
{
  "type": "doc",
  "content": [
    {
      "type": "paragraph",
      "content": [
        { "type": "text", "text": "Plain text, " },
        { "type": "text", "text": "bold", "marks": [{ "type": "bold" }] },
        { "type": "text", "text": ", " },
        { "type": "text", "text": "italic", "marks": [{ "type": "italic" }] },
        { "type": "text", "text": ", " },
        { "type": "text", "text": "underlined", "marks": [{ "type": "underline" }] }
      ]
    }
  ]
}
```
Supported inline marks: `bold`, `italic`, `underline`, `superscript`, `subscript`.
Line break inside a paragraph: `{ "type": "hardBreak" }`.

### Math Formulas (CRITICAL)
NEVER put `$x^2$` or `$$...$$` as literal text inside a `text` node. Always use dedicated math nodes with raw LaTeX (without `$` / `$$` delimiters):
- **Inline math** (inside `paragraph.content`):
  ```json
  { "type": "inlineMath", "attrs": { "latex": "\\frac{-b \\pm \\sqrt{b^2 - 4ac}}{2a}" } }
  ```
- **Block math** (top-level item in `doc.content`):
  ```json
  { "type": "blockMath", "attrs": { "latex": "\\int_0^1 x^2 \\, dx = \\frac{1}{3}" } }
  ```

### Fill-in-the-Blank / Matching Slot (`blank`)
Inside a `paragraph.content`:
```json
{ "type": "blank", "attrs": { "blankId": "b1" } }
```
- Optional `widthEm` (finite number) controls displayed blank width.
- Every `blankId` in `content` MUST match the order and IDs in `answer.blanks[].id` (`fill_in_the_blank`) or `answer.slots[].id` (`option_matching`).

### Images & Audio
Upload the local file first via `create_media_upload_url` + `curl`, then embed the returned `node` directly:
```json
{ "type": "image", "attrs": { "src": "/api/v1/media/42/content", "assetId": 42 } }
```
```json
{ "type": "audio", "attrs": { "src": "/api/v1/media/43/content", "assetId": 43 } }
```
- Assets belong to a single question bank (`subject_id`) and cannot be referenced across banks.
- Supported formats: PNG, JPEG, GIF, WebP (images); MP3, M4A, OGG, WAV (audio). SVG is rejected; convert diagrams/charts to PNG first.

### Lists & Tables
Standard Tiptap nodes are supported: `bulletList` / `orderedList` -> `listItem` -> `paragraph`; `table` -> `tableRow` -> `tableHeader` / `tableCell` -> `paragraph`.

### Program Code (`codeBlock`)
Use a block node for multi-line programs so line breaks and indentation survive:
```json
{ "type": "codeBlock", "attrs": { "language": "python" }, "content": [{ "type": "text", "text": "for i in range(3):\n    s += ____①____" }] }
```
- A `codeBlock` holds plain text only: write blanks inside code as underscores, not `blank` nodes.
- A numbered blank in a paragraph may carry `attrs.label` (e.g. `"①"`).

---

## 2. Question Types (`q_type`), `options`, and `answer`

All questions accept `difficulty` in `1..5` (1 = easiest, 5 = hardest) and default to `status: "draft"`.

### `single_choice`
```json
{
  "q_type": "single_choice",
  "options": [
    { "id": "A", "label": "A", "content": { "type": "doc", "content": [{ "type": "paragraph", "content": [{ "type": "text", "text": "Option A" }] }] } },
    { "id": "B", "label": "B", "content": { "type": "doc", "content": [{ "type": "paragraph", "content": [{ "type": "text", "text": "Option B" }] }] } }
  ],
  "answer": { "kind": "single_choice", "correct": "A" }
}
```
- `answer.correct` MUST equal one of `options[].id`. Option IDs must be unique and non-empty.

### `multiple_choice`
```json
{
  "q_type": "multiple_choice",
  "options": [ ... ],
  "answer": { "kind": "multiple_choice", "correct": ["A", "C"], "grading": "all_or_nothing" }
}
```
- `grading` is optional: `"all_or_nothing"` or `"partial"`.

### `true_false`
```json
{
  "q_type": "true_false",
  "answer": { "kind": "true_false", "correct": true }
}
```
- Omit `options` (or pass `null`). `answer.correct` is a JSON boolean (`true` / `false`).

### `fill_in_the_blank`
```json
{
  "q_type": "fill_in_the_blank",
  "content": {
    "type": "doc",
    "content": [
      {
        "type": "paragraph",
        "content": [
          { "type": "text", "text": "The derivative of " },
          { "type": "inlineMath", "attrs": { "latex": "x^2" } },
          { "type": "text", "text": " is " },
          { "type": "blank", "attrs": { "blankId": "b1" } },
          { "type": "text", "text": "." }
        ]
      }
    ]
  },
  "answer": {
    "kind": "fill_in_the_blank",
    "blanks": [
      {
        "id": "b1",
        "accept": [
          { "type": "doc", "content": [{ "type": "paragraph", "content": [{ "type": "inlineMath", "attrs": { "latex": "2x" } }] }] }
        ],
        "match": "ignore_space"
      }
    ]
  }
}
```
- `accept` is a non-empty list of `RichDoc` objects (multiple accepted answers allowed).
- `match` is optional: `"exact"`, `"ignore_space"`, `"ignore_case"`, or `"numeric"`.

### `option_matching`
```json
{
  "q_type": "option_matching",
  "content": {
    "type": "doc",
    "content": [
      {
        "type": "paragraph",
        "content": [
          { "type": "text", "text": "First slot: " },
          { "type": "blank", "attrs": { "blankId": "s1" } }
        ]
      }
    ]
  },
  "options": [
    { "id": "A", "label": "A", "content": { "type": "doc", "content": [{ "type": "paragraph", "content": [{ "type": "text", "text": "Choice A" }] }] } },
    { "id": "B", "label": "B", "content": { "type": "doc", "content": [{ "type": "paragraph", "content": [{ "type": "text", "text": "Choice B" }] }] } }
  ],
  "answer": {
    "kind": "option_matching",
    "slots": [{ "id": "s1", "correct": "A" }],
    "allow_reuse": false
  }
}
```

### `free_response`
```json
{
  "q_type": "free_response",
  "answer": {
    "kind": "free_response",
    "reference": { "type": "doc", "content": [{ "type": "paragraph", "content": [{ "type": "text", "text": "Reference solution..." }] }] }
  }
}
```
