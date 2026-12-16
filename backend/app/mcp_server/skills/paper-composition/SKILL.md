---
name: paper-composition
description: Create and edit papers/handouts (compositions), arrange headings, Markdown text, questions, material groups, and answer keys using optimistic locking, finalize immutable versions, and export to Word (DOCX) or LaTeX.
---

# Composing, Finalizing & Exporting Papers

Use this workflow when building a new paper/handout, adding or rearranging sections/questions in an existing composition, finalizing a version, or exporting to Word/LaTeX.

> **Terminology (internal only)**: In the UI, a `subject` is called a "question bank". Compositions are owned by a user or a team—they are NOT bound to a single question bank (a composition can mix questions from multiple accessible question banks; `subject_id` is only an optional default question bank). Always refer to a `subject` using the user's term ("question bank") and never mention internal `subject` / `subject_id` naming.

## 1. Ownership & Folders
- Use `owner="me"` (default, personal), `owner="team:<id>"` (team-owned), or `owner="shared-with-me"` with `list_compositions` and `list_composition_folders`.
- Manage folders via `composition_create_folder`, `composition_update_folder`, `composition_delete_folder`.

## 2. Building a New Paper (Recommended Fast Path)
1. Find questions with `search_questions` (and shared materials with `list_stimuli` / `get_stimulus` if inserting material groups).
2. Call `composition_create` -> returns `id` and `revision: 1`.
3. Call `composition_write_nodes` with `expected_revision` and simple layout nodes (NEVER hand-craft the low-level AST in `composition_replace_nodes` unless doing targeted low-level node replacement):
   - `{"type": "heading", "text": "Part I: Multiple Choice", "level": 2}`
   - `{"type": "rich_text", "markdown": "Read carefully. Supports $inline$ and $$block$$ math, lists, and tables."}`
   - `{"type": "question", "question_id": 101, "score": 5, "number": "1", "show": {"analysis": false}}`
   - `{"type": "question_group", "stimulus_id": 12, "question_ids": [201, 202]}`
   - `{"type": "answer_space", "lines": 4, "style": "lined"}`
   - `{"type": "page_break"}`
   - `{"type": "question_details", "details_scope": "all", "details_fields": {"answer": true, "analysis": true}}` (answer key module)
4. `mode="append"` (default) appends to the end; `mode="replace"` replaces all existing nodes.

## 3. Optimistic Locking (CRITICAL)
- Every write tool on an existing composition (`composition_write_nodes`, `composition_update`, `composition_replace_nodes`, etc.) requires `expected_revision`.
- Always call `get_composition(composition_id=...)` first to read the latest `revision` before editing an existing composition, and chain the returned `revision` across sequential edits.

## 4. Finalizing & Exporting (DOCX / LaTeX)
1. Call `composition_finalize_version(composition_id=..., expected_revision=...)` to snapshot an immutable version (`version_no`). To remove an obsolete snapshot, use `composition_delete_version` (confirm with user first).
2. To export a finalized version:
   - Call `create_composition_export_url(composition_id=..., version_no=..., format="docx"|"latex", title=...)`.
   - Download the file locally using the returned `curl` command: `curl -fsSL -o '<filename>' '<export_url>'`.
   - If the client cannot run local shell commands, give the user the short-lived link (valid 10 minutes) or tell them they can export directly from the app UI.
   - Note: `format="docx"` produces a Word `.docx` file; `format="latex"` produces a `-latex.zip` archive. If `composition.export_restricted` is returned, the version references questions/materials the user lacks permission to export.
