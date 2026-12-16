---
name: composition-question-editing
description: Edit questions inside a composition (local copy vs. bank original vs. derived question) and resolve question-bank update conflicts cleanly.
---

# Editing & Syncing Questions Inside a Composition

Questions inside a composition hold both a reference to the bank original (`question_id`) and a local snapshot. Always choose the right editing path before calling tools.

> **Terminology (internal only)**: In the UI, a `subject` is called a "question bank". Always refer to it using the user's term in replies and never mention internal `subject` / `subject_id` naming.

## 1. Inspect First
Call `get_composition(composition_id=...)` to inspect the current `revision`, node IDs, `question_id`, and whether any node is marked `content_locally_modified` or behind the latest bank version.

## 2. Three Ways to Edit a Question in a Composition
If the user's intent is ambiguous ("fix a typo in question 3 of this paper"), ask or clarify whether the change should affect **only this paper** or **the question bank original**:

1. **Edit only inside this composition (keep bank original untouched)**
   - Call `composition_edit_question_node` with `composition_id`, `expected_revision`, and the target node ID.
   - Marks the node as `content_locally_modified`.
   - Limitation: `q_type` cannot be changed on a local copy.
2. **Edit the question bank original and sync into this composition**
   - Call `question_update` on the bank question first.
   - Then call `composition_sync_question_nodes` (or `composition_sync_question_group_nodes` for a material group) with the latest `expected_revision` to pull the updated bank content into the composition.
3. **Save as a new variant/derived question and swap it into this composition**
   - Call `question_derived_create` to create a linked derived question in the question bank.
   - Call `composition_replace_nodes` (keeping all other nodes intact) to point that node to the new `question_id`.

## 3. Handling Bank Updates & Conflicts
When a bank original has been updated after being placed in a composition:
- **Accept bank changes (overwrites local edits on that node)**: call `composition_sync_question_nodes`.
- **Keep local composition edits and dismiss the update warning**: call `composition_acknowledge_question_updates`.
- **Material groups (`question_group`)**: call `composition_sync_question_group_nodes` with `local_edits="keep"` (preserve locally modified sub-questions) or `local_edits="overwrite"` (replace all sub-questions with bank versions).
- Always confirm with the user before overwriting `content_locally_modified` nodes.
