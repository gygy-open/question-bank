---
name: question-authoring
description: Create, edit, or derive individual questions, upload images/audio into a question bank, attach knowledge points/tags, and handle duplicate checks safely.
---

# Authoring & Editing Questions

Use this workflow for creating individual questions, updating existing questions, creating variant/derived questions, or uploading media for a question.

> **Terminology (internal only)**: In the UI, a `subject` is called a "question bank". Map the user's "question bank" to `subject_id` in tool calls, and always refer to it using the user's term in replies—never mention or explain the internal `subject` / `subject_id` naming.

## 1. Format Reference
All rich-text fields (`content`, `options[].content`, `answer` rich-text fields, `thinking`, `analysis`, `summary`) MUST be Tiptap `RichDoc` JSON (`{"type": "doc", "content": [...]}`), with formulas as `inlineMath`/`blockMath` nodes (never literal `$...$` text).
Read `get_skill(name="question-authoring", reference="richdoc-and-question-schema.md")` when constructing or editing any question payload.

## 2. Standard Create / Update Flow
1. Call `list_subjects` to get `subject_id`.
2. When tagging or categorizing, call `list_knowledge_points` and `list_tags` first to reuse existing IDs. Create new ones with `knowledge_point_create` / `tag_create` only when needed.
3. For a new standalone question: call `question_create`.
   - For multiple standalone questions at once: prefer `question_batch_create`.
   - For a material question (shared passage + ordered sub-questions): use `stimulus_create_bundle` (see also `list_stimuli` / `get_stimulus`).
4. For editing an existing question: call `get_question` first so you preserve fields you don't intend to change, then call `question_update`.
5. New questions default to `status: "draft"`. Keep them as drafts unless the user explicitly asks to review/publish them.

## 3. Uploading Images & Audio
1. Call `create_media_upload_url(subject_id=...)` to obtain a 10-minute upload URL.
2. Run `curl -sS -F 'file=@/path/to/file.png' '<upload_url>'` locally.
3. Put the returned `node` (`{"type": "image"|"audio", "attrs": {"src": "...", "assetId": ...}}`) directly into the `RichDoc`.
4. Rules:
   - Supported: PNG, JPEG, GIF, WebP (images); MP3, M4A, OGG, WAV (audio).
   - **No SVG** — export charts/diagrams to PNG first.
   - Assets are scoped to one question bank (`subject_id`) and cannot be reused in another bank.

## 4. Duplicate Check Policy (Strict)
- You may pre-check a draft with `check_question_duplicates`.
- When `question_create`, `question_update`, `question_derived_create`, or `question_batch_create` returns `code: "question.duplicate_suspected"`:
  - Show `params.candidates` to the user (`variant: true` means numbers/formulas differ).
  - If a candidate is already the same question, recommend reusing its ID instead of creating a copy.
  - **NEVER** pass `allow_duplicate=true` without explicit user confirmation (for `question_update`, `allow_duplicate` goes inside `data`).

## 5. Variants & Question Relations
- To create a variant/derived question linked to an existing source question, use `question_derived_create` instead of a plain `question_create`.
- To link or unlink two existing questions manually, use `question_relation_create` / `question_relation_delete`.
