# MCP Access

QuestionBank ships with a built-in [MCP (Model Context Protocol)](https://modelcontextprotocol.io) server. Once connected, MCP-capable AI clients such as Claude, Cursor and VS Code can search questions, add questions, review, and build papers **on your behalf**.

## How it works

- **One address**: MCP shares the port with the web app and always lives at `<your URL>/api/mcp`, for both the desktop and the Docker editions.
- **Per-user API keys**: every user creates keys under "Settings → MCP access". A key has **exactly the same permissions** as the account that created it; question bank member roles, question visibility and all other rules still apply.
- **Transport**: Streamable HTTP (stateless). Clients authenticate with an `Authorization: Bearer <API key>` header.
- **Scope**: the question bank and compositions. Classes, students, homework and exams, scores and answer sheet photos are **not exposed over MCP**.

## Create an API key

1. Open "Settings → MCP access".
2. Click "Create API key" and give it a recognizable name (e.g. "Claude on office PC").
3. **Copy the full key right away.** Only the prefix is kept after you close the window; the key can't be shown again.
4. "Revoke" keys you no longer use. Revoked keys stop working immediately.

::: warning Keep it secret
An API key can change or delete anything you are allowed to. Never commit it to a repository or share it. Each user can have at most 20 keys.
:::

## Configure your client

"Settings → MCP access" generates ready-to-copy snippets for each client based on the address you are using. Replace the URL and key in the examples below with your own.

**Claude Code**:

```bash
claude mcp add --transport http questionbank https://qb.example.com/api/mcp --header "Authorization: Bearer <YOUR_API_KEY>"
```

**Cursor** (`~/.cursor/mcp.json`):

```json
{
  "mcpServers": {
    "questionbank": {
      "url": "https://qb.example.com/api/mcp",
      "headers": { "Authorization": "Bearer <YOUR_API_KEY>" }
    }
  }
}
```

**VS Code** (workspace `.vscode/mcp.json`):

```json
{
  "servers": {
    "questionbank": {
      "type": "http",
      "url": "https://qb.example.com/api/mcp",
      "headers": { "Authorization": "Bearer <YOUR_API_KEY>" }
    }
  }
}
```

**WorkBuddy**: add the following to its MCP configuration, save it, then enable the server in the connector list.

```json
{
  "mcpServers": {
    "questionbank": {
      "type": "streamableHttp",
      "url": "https://qb.example.com/api/mcp",
      "headers": { "Authorization": "Bearer <YOUR_API_KEY>" },
      "description": "QuestionBank"
    }
  }
}
```

**Clients that only support local commands (stdio)**, such as Claude Desktop: bridge through [mcp-remote](https://www.npmjs.com/package/mcp-remote), which requires Node.js. If the address is a LAN `http://` URL, also add the `--allow-http` argument.

```json
{
  "mcpServers": {
    "questionbank": {
      "command": "npx",
      "args": ["-y", "mcp-remote", "https://qb.example.com/api/mcp", "--header", "Authorization:${AUTH_HEADER}"],
      "env": { "AUTH_HEADER": "Bearer <YOUR_API_KEY>" }
    }
  }
}
```

::: tip Desktop edition address
By default the desktop edition only listens on this computer, so the address looks like `http://127.0.0.1:9109/api/mcp` (computers upgraded from an earlier version keep `8000`; the port moves up if it is taken, so use the one shown in Settings). To connect clients on other computers, turn on [LAN sharing](/en/desktop/lan-sharing) first and use the LAN address shown in Settings.
:::

## Available tools

| Category | Tools |
|------|------|
| Workflow skills | `list_skills`, `get_skill` (also exposed as MCP Prompts and Resources) |
| Query | `list_subjects`, `search_questions`, `get_question`, `check_question_duplicates`, `list_stimuli`, `get_stimulus`, `list_knowledge_points`, `list_tags`, `list_composition_folders`, `list_compositions`, `get_composition` |
| Media & export | `create_media_upload_url`, `create_composition_export_url` |
| Knowledge points & tags | `knowledge_point_create`, `tag_create` (require editor permission in the question bank) |
| Questions & materials | `question_create`, `question_update`, `question_review`, `question_delete`, `question_batch_create`, `question_batch_update`, `question_batch_confirm`, `question_batch_delete`, `question_batch_restore`, `question_derived_create`, `question_relation_create`, `question_relation_delete`, `stimulus_create_bundle` |
| Compositions | `composition_create`, `composition_write_nodes`, `composition_update`, `composition_replace_nodes`, `composition_sync_question_nodes`, `composition_sync_question_group_nodes`, `composition_edit_question_node`, `composition_acknowledge_question_updates`, `composition_delete`, `composition_restore`, `composition_duplicate`, `composition_transfer`, `composition_finalize_version`, `composition_delete_version`, `composition_create_folder`, `composition_update_folder`, `composition_delete_folder` |

## Built-in Skills (Workflow Guides)

The MCP server ships 6 built-in end-to-end workflow skills plus a shared `RichDoc` schema reference so external AI clients don't have to guess multi-step flows:

- `file-question-import`: Extract standalone and material questions from local files (PDF / Word / images / Markdown / LaTeX) and batch-import with proper formulas, media, and duplicate handling.
- `question-authoring`: Create/edit individual questions, derive variants, upload media, and handle duplicate checks.
- `question-search-and-review`: Search and filter questions, batch-update metadata, review/publish drafts, and safely delete/restore.
- `paper-composition`: Create and edit papers/handouts, arrange nodes with optimistic locking, finalize versions, and export to DOCX/LaTeX.
- `composition-question-editing`: Edit questions inside a composition (local copy vs. bank original vs. derived question) and resolve bank update conflicts.
- `composition-sharing-and-transfer`: Duplicate or transfer compositions across personal/team spaces with private-item confirmation.

Any MCP client can load these on demand via `get_skill`; clients supporting MCP Prompts (such as Claude Code, Cursor, VS Code, and Claude Desktop) can also invoke them directly via slash commands.

Tips:

- Most tools need a `subject_id` (a question bank in the UI); call `list_subjects` first.
- Compositions are owned by a user or a team (`owner`: `me`, `team:<id>`, or `shared-with-me`) and can mix questions across any accessible question banks.
- Changing or finalizing a composition requires `expected_revision` (optimistic locking); read the latest value with `get_composition` first.
- Recommended flow for building a paper: create it with `composition_create`, then add simple nodes (headings, Markdown text, questions, material groups as `question_group`, etc.) with `composition_write_nodes`; the server builds the internal structure. It appends by default (`mode: append`); `mode: replace` discards the existing content. `composition_replace_nodes` is a low-level tool that rewrites the node tree directly and is rarely needed.
- Across spaces: `composition_duplicate` copies a composition into another space; `composition_transfer` hands over its ownership with versions and timeline. Private questions or materials return `composition.private_items_in_target` with the list; the AI should ask you before retrying with `publish_private: true` (only content you created can be made public).
- Editing inside a composition: `composition_edit_question_node` changes only this composition's copy of a question (the type can't change), leaving the bank original untouched and marking the node `content_locally_modified`. To change the original, use `question_update` and then `composition_sync_question_nodes` for that node; to save as a new question, create it with `question_derived_create` and point the node at it with `composition_replace_nodes`. When the bank is updated later, `composition_sync_question_nodes` overwrites local edits with the bank content, while `composition_acknowledge_question_updates` keeps the local content and only acknowledges the bank version; `local_edits` (`keep` / `overwrite`) on `composition_sync_question_group_nodes` decides what happens to locally edited sub-questions.
- New questions are drafts and still go through the [review workflow](/en/features/review-workflow) before publishing.
- Creating questions runs the [duplicate check](/en/features/questions#duplicate-check): when a duplicate or highly similar question exists, the tool returns `question.duplicate_suspected` with the candidates, and the AI should ask you before retrying with `allow_duplicate: true`. Use `check_question_duplicates` to check in advance.
- To add images (or audio) to questions, see [Uploading images and audio](#uploading-images-and-audio) below.
- Delete tools carry the `destructiveHint` annotation, so most clients ask for confirmation before running them.

## Uploading images and audio

Images in questions must first be uploaded to the question bank's media library; the question then references the asset ID (`assetId`). Because tool arguments are generated token by token by the model, they are not suitable for carrying file contents, so uploading takes two steps:

1. The AI calls `create_media_upload_url` (argument `subject_id`) and receives an upload URL **valid for 10 minutes**.
2. The AI runs `curl -sS -F 'file=@plot.png' '<upload URL>'` locally. The `node` in the response can be put straight into rich-text content such as the question stem:

```json
{ "type": "image", "attrs": { "src": "/api/v1/media/42/content", "assetId": 42 } }
```

Notes:

- The client must be able to run local commands (e.g. Claude Code, Cursor, WorkBuddy). Clients that can only call tools cannot upload; let the AI create the question first and add the image in the web app.
- The upload URL is only a short-lived delegation of the API key: it requires edit permission on the question bank, and every upload re-checks that the key has not been revoked, the user is still active and MCP is enabled.
- Accepted formats: PNG, JPEG, GIF and WebP images (up to 10 MB each) and MP3, M4A, OGG and WAV audio. SVG is not accepted for security reasons; export charts to PNG first.
- An uploaded asset can only be referenced by questions in the same question bank.

## Exporting finalized compositions

Finalized versions (created with `composition_finalize_version`) use the same short-lived presigned URL pattern so binary files never pass through the model context:

1. The AI calls `create_composition_export_url` (`composition_id`, `version_no`, `format: "docx" | "latex"`) and receives a download URL **valid for 10 minutes**.
2. The AI runs `curl -fsSL -o '<filename>' '<export URL>'` locally to save the Word (`.docx`) or LaTeX archive (`-latex.zip`).

Every download re-checks that MCP is enabled, the key is active, the user is active, and export is allowed (`composition.export_restricted` is returned if the version references unreadable private items).

## Administration and auditing

- **Admin switch**: administrators can turn off the whole MCP service in "Settings → MCP access". All keys stop working immediately and work again once it is turned back on.
- **Admin view**: administrators can see every user's keys (name, prefix, created and last-used time) and revoke them, but cannot see the key values.
- **Automatic invalidation**: revoking a key, or deactivating or deleting a user, makes the affected keys unusable immediately.
- **Auditing**: every write made through MCP (including failed attempts) is recorded in the [Activity Logs](/en/features/activity-logs) as "MCP call", with the tool name and key prefix. Read-only queries are not logged.

## Security notes

- Keys are stored only as hashes and can only be sent in the `Authorization` header.
- Browser requests that carry an `Origin` header must be same-origin, which stops other web pages from calling the server cross-site. If you really need access from another web page (e.g. an online MCP inspector), the operator can allow it via `MCP_ALLOWED_ORIGINS`; see [Environment variables](/en/server/configuration#runtime).
- When deploying on the public internet, enable HTTPS so keys are never sent in plain text.
