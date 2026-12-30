# Personal Use

Personal use is the desktop edition's default mode: the built-in service binds only to `127.0.0.1` on this computer, so **only your computer can access it**, and data is stored in a local SQLite database. It suits a single teacher building papers, grading and following how students are doing.

## Daily Workflow

1. **Start**: if you enabled launch at startup, the app runs in the background after your computer boots; otherwise, start it from the Start menu.
2. **Open the question bank**: right-click the tray icon → **Open QuestionBank**; the interface opens in your browser, then sign in.
3. **Configure AI** (first time): go to Settings and add an AI provider and models; see [AI Providers & Models](/en/admin/ai-config).
4. **Add questions**:
   - Create them manually, or
   - Use [Smart Import](/en/features/import) to upload Word / PDF / Markdown / images and let AI extract them.
5. **Manage and build papers**: filter, edit, and review in the [Question Bank](/en/features/questions), then build and export papers in [Compositions](/en/features/compositions).
6. **Assign and grade**: set up [classes and students](/en/features/rosters), assign an [exam](/en/features/exams) or [homework](/en/features/homework), and check the [insights](/en/features/insights) after grading. Turn on [LAN sharing](/en/desktop/lan-sharing) before [collecting answer sheets](/en/features/photo-grading) with your phone.

## Data Storage

In personal use mode, all data stays on this computer:

```
%APPDATA%\QuestionBank
```

This includes the SQLite database, uploaded original files, students' answer sheet photos, configuration, and logs. There is no cloud sync — your data is entirely under your control. When you use AI recognition or AI grading, the relevant images and text are sent to the AI service you configured.

## Backup and Restore {#backup-and-restore}

### Routine upgrades: automatic protection, no manual backup needed

Whenever the desktop edition detects pending database migrations on startup, it automatically saves a pre-upgrade snapshot in the `backups/` subfolder of your data directory (keeping the latest 5 snapshots). If a migration fails, the app automatically restores the pre-upgrade snapshot so your data is not corrupted. You can also view, download, or restore these snapshots under **Settings → Backup & Restore**.

### Export a full backup (for cloud storage or moving to a new computer)

No need to quit the app or hunt for hidden folders:

1. Open **Settings → Backup & Restore** in the web interface.
2. Click **Export full backup** to download a single `.zip` archive (containing the database, images and media files, students' answer sheet photos, and runtime configuration).
3. Save the `.zip` file to an external drive or cloud storage. It contains student names, scores and answer sheet photos, so don't share it casually.

::: tip Vector index excluded by design
The ChromaDB vector index used for semantic knowledge-point search is excluded from the `.zip` to keep backups compact. If you use semantic search, re-sync vectors in Settings after restoring.
:::

### Restore data / move to a new computer

**Option 1: Restore directly in the first-run wizard on a new computer (recommended)**

1. Install and launch the desktop edition on the new computer to open the **setup wizard**.
2. In Step 1, choose **Restore from backup (new device / reinstall)** and select the `.zip` archive exported from your old computer.
3. Review the backup timestamp and media file count, then click **Start restore**. Once finished, sign in directly with your original administrator account — no need to create a temporary account.

**Option 2: Restore inside an already-configured installation**

1. Sign in as an administrator and open **Settings → Backup & Restore**.
2. Click **Choose backup archive…**, select your `.zip` file, review the summary, and confirm the restore.
3. The app automatically saves a `pre-restore` snapshot of your current database before overwriting; sign in again with the restored account once done.

::: details Advanced fallback: manually copying the data folder
If the web interface cannot open at all, right-click the tray icon → **Open Data Folder** (or open `%APPDATA%\QuestionBank` on Windows / `~/Library/Application Support/QuestionBank` on macOS), right-click the tray icon → **Quit** first, and then copy or replace the folder. Always make sure the app is **completely closed** before copying SQLite files manually.
:::

## Moving from Personal Use to Team Collaboration

If colleagues need to use it later, you have two options:

- **Temporary collaboration on the same subnet** → just turn on [LAN sharing](/en/desktop/lan-sharing); no data migration needed.
- **Formal team deployment** → migrate to the [server edition](/en/server/docker).
