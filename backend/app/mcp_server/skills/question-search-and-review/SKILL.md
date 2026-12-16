---
name: question-search-and-review
description: Search and filter questions, inspect full content, batch-update metadata (tags, knowledge points, difficulty), review/publish drafts, and safely delete or restore questions.
---

# Searching, Organizing & Reviewing Questions

Use this workflow when the user wants to find questions, organize metadata in bulk, review/publish drafts, or delete/restore questions.

> **Terminology (internal only)**: In the UI, a `subject` is called a "question bank". Map the user's "question bank" to `subject_id` in tool calls, and always refer to it using the user's term in replies—never mention or explain the internal `subject` / `subject_id` naming.

## 1. Searching & Inspecting
1. Call `list_subjects` first to resolve `subject_id`.
2. If filtering by knowledge point or tag names, resolve their IDs via `list_knowledge_points` and `list_tags` first.
3. Call `search_questions` with filters (`keyword`, `q_type`, `difficulty` 1–5, `status`: `draft`/`pending`/`published`/`rejected`, `knowledge_point_ids`, `tag_ids`, `page`, `size` up to 50).
4. Call `get_question(id=...)` when you need full stem, options, answer, thinking, analysis, or summary before editing or reviewing.
5. To find shared materials, use `list_stimuli` and `get_stimulus`.

## 2. Reviewing & Publishing
- **Single question review**: Call `question_review` to approve/publish or reject a question with review status.
- **Batch publish / confirm drafts**: Use `question_batch_confirm` when the user wants to confirm/publish a set of checked questions together.
- Always summarize which question IDs will change status before confirming large batches if the user hasn't explicitly enumerated them.

## 3. Batch Metadata Organization
- Use `question_batch_update` to update tags, knowledge points, difficulty, or other metadata across multiple question IDs at once instead of calling `question_update` in a loop.
- If a requested tag or knowledge point does not exist yet, create it first with `tag_create` or `knowledge_point_create`.

## 4. Deleting & Restoring (Safety Rule)
- **Always confirm with the user** before calling `question_delete` or `question_batch_delete`, listing the target question IDs/count.
- Deleted questions are soft-deleted and hidden from normal views; they can be restored via `question_batch_restore` (or inside the system's recycle bin).
