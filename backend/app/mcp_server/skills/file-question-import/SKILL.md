---
name: file-question-import
description: Extract questions (standalone and material/stimulus questions) from local files (PDF, Word, images, Markdown, LaTeX) and batch-import them into a question bank with proper formulas, media, and duplicate handling.
---

# Importing Questions from Files

Use this workflow when the user provides a local file (PDF, DOCX, image, Markdown, LaTeX, etc.) and wants to extract questions and save them into a question bank.

> **Terminology (internal only)**: In the UI, a `subject` is called a "question bank". Map the user's "question bank" to `subject_id` in tool calls, and always refer to it using the user's term in replies—never mention or explain the internal `subject` / `subject_id` naming.

## Step 1: Load the RichDoc Schema Reference
Before building payloads, read the shared schema reference via `get_skill(name="file-question-import", reference="richdoc-and-question-schema.md")` if you do not already have the exact Tiptap `RichDoc` and `AnswerSpec` shapes in context.

## Step 2: Inspect Target Question Bank Metadata
1. Call `list_subjects` to identify the target `subject_id`. If multiple question banks exist and the user did not specify one, ask which question bank to import into.
2. Call `list_knowledge_points` and `list_tags` for that `subject_id` so you can attach existing IDs rather than inventing duplicates. Only call `knowledge_point_create` or `tag_create` when a needed item is genuinely missing and the user wants it created.

## Step 3: Extract & Classify Questions from the File
While parsing the file locally:
- Keep the original language of the source material.
- Separate **standalone questions** from **material questions** (a shared passage/chart/table followed by 2+ ordered sub-questions).
- Convert every math expression into `inlineMath` or `blockMath` nodes (`{"type": "inlineMath", "attrs": {"latex": "..."}}`, NO `$` / `$$` inside `text` nodes).
- For `fill_in_the_blank` and `option_matching`, insert `{"type": "blank", "attrs": {"blankId": "b1"}}` in the stem in exact order matching `answer.blanks` / `answer.slots`.
- Clamp `difficulty` to `1..5` (default `3` if unspecified).
- Record the source filename/exam title in `source` when helpful.

## Step 4: Upload Embedded Images / Audio (If Any)
1. Extract embedded figures from the file to local PNG/JPEG/WebP files (never SVG; render SVG/charts to PNG first).
2. Call `create_media_upload_url(subject_id=...)` once (valid 10 minutes; reusable for multiple files in the same question bank within the window).
3. Upload each file with `curl -sS -F 'file=@/path/to/fig.png' '<upload_url>'` and embed the returned `node` directly into the corresponding `RichDoc`.

## Step 5: Write to the Question Bank
- **Standalone questions**: Batch them with `question_batch_create` (recommended batch size: 10–20 questions per call to keep payloads reliable and easy to retry).
- **Material questions (shared passage + ordered sub-questions)**: Call `stimulus_create_bundle` once per material group. Pass the material body in `content` and the ordered sub-questions in `questions` (each item uses the same fields as `question_create`; `subject_id` is inherited automatically).

## Step 6: Handle Duplicate Detection Cleanly
- If `question_batch_create` or `question_create` fails with `code: "question.duplicate_suspected"`:
  - **NEVER** set `allow_duplicate=true` on your own.
  - Collect the flagged items and their `params.candidates` (`level="duplicate"` or `level="similar"` with `variant=true`).
  - Present a concise summary to the user in one message and ask which ones to skip (reuse existing ID) vs. force-import.
  - Only after explicit user confirmation, retry the confirmed items with `allow_duplicate=true`.
- Optionally call `check_question_duplicates` before a large batch if the user asks to preview duplicates first.

## Step 7: Report Summary
Report:
- Total standalone questions and material groups imported (with IDs).
- Any skipped duplicates or items that need manual attention.
- Remind the user briefly that newly imported questions are saved as **drafts** and can be reviewed/published in the system (or via `question_batch_confirm` / `question_review` if they want you to publish them now).
