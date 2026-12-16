---
name: composition-sharing-and-transfer
description: Duplicate compositions across personal/team spaces, transfer ownership with full version history, handle private-question publishing confirmation, and safely delete or restore compositions.
---

# Sharing, Duplicating & Transferring Compositions

Use this workflow when copying a composition, transferring ownership between personal and team spaces, or deleting/restoring compositions.

> **Terminology (internal only)**: In the UI, a `subject` is called a "question bank". Always refer to it using the user's term in replies and never mention internal `subject` / `subject_id` naming.

## 1. Duplicate vs. Transfer
First locate the composition and target folder with `list_compositions` and `list_composition_folders`:
- **Make an independent copy** (optionally in another owner/folder or with a new title): call `composition_duplicate`.
- **Move ownership of the composition itself** (preserves version history and timeline): call `composition_transfer`.

## 2. Private Items Confirmation Loop (CRITICAL)
When duplicating or transferring a composition into a shared/team space, the server may fail with `code: "composition.private_items_in_target"` and list private questions or materials referenced by the composition:
1. **NEVER** set `publish_private=true` without asking the user first.
2. Show the user the listed private questions/materials and explain that moving/copying requires making them visible in the question bank (only items created by the current user can be published this way).
3. Only after the user explicitly confirms, retry `composition_duplicate` or `composition_transfer` with `publish_private=true`.

## 3. Deleting & Restoring Compositions
- **Always confirm with the user** before calling `composition_delete`.
- Deleted compositions can be restored with `composition_restore` (or from the recycle bin in the app).
