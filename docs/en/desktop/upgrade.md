# Upgrade & Uninstall

## Upgrading to a New Version

1. Download the latest installer from [GitHub Releases](https://github.com/gygy-open/question-bank/releases).
2. Right-click the tray icon → **Quit** to close the running app.
3. Run the new installer and **install over** the existing version.

::: tip Your data is kept and backed up automatically on upgrade
An upgrade installs over the existing version: program files are replaced, while your data directory (SQLite database, images and media files, configuration) is **not affected**.

**On launch after an upgrade, the desktop edition automatically backs up the database** into the `backups/` subfolder of your data directory (keeping the latest 5 snapshots). If a migration fails unexpectedly, the app automatically rolls back to the pre-upgrade state so your data stays safe. For routine upgrades, **just install over the existing version — no manual backup is needed**.

If you want an extra offline copy that also includes all images before a major upgrade, go to **Settings → Backup & Restore** and click **Export full backup**; see [Backup and Restore](/en/desktop/personal#backup-and-restore).
:::

::: info First launch after upgrading
On its first launch, a new version automatically tidies up old data in the background (for example, moving images previously inserted into questions into the **Media Library**). Questions remain usable during this process, which usually takes a few seconds to a few minutes and runs only once.
:::

The installer automatically ends the running old version during an upgrade. If you see a "file in use" message, quit the app manually first and try again.

**macOS**: quit the app with <kbd>⌘Q</kbd>, open the new DMG, drag QuestionBank into **Applications** and choose **Replace**. The data directory `~/Library/Application Support/QuestionBank` is not affected.

## Trying the Preview Version

The Preview version (version numbers with `-alpha` / `-beta`, e.g. `1.5.0-alpha.1`) is **fully isolated** from the stable version; you can install and run both at the same time:

| | Stable | Preview |
| --- | --- | --- |
| Program name | QuestionBank | QuestionBank Preview |
| Icon color | Teal | Amber |
| Data directory (Windows) | `%APPDATA%\QuestionBank` | `%APPDATA%\QuestionBank-Preview` |
| Data directory (macOS) | `~/Library/Application Support/QuestionBank` | `~/Library/Application Support/QuestionBank-Preview` |
| macOS app name | QuestionBank.app | QuestionBank Preview.app |
| Address | `http://localhost:9109` (`8000` on computers upgraded from an earlier version) | `http://localhost:9910` (`8001` on computers upgraded from an earlier version) |

On its first launch, if the Preview version finds data from the stable version, it asks whether to copy it over for testing:

- **Yes**: the Preview version uses a **copy**; the stable version's data is not modified.
- **No**: the Preview version starts fresh.

If the stable version uses a MySQL database, the data cannot be copied automatically and the Preview version starts fresh. In that case, do not connect the Preview version to the database the stable version is using.

When you no longer need the Preview version, uninstall **QuestionBank Preview** in **Settings → Apps**, then delete `%APPDATA%\QuestionBank-Preview`. The stable version is not affected.

::: tip Signing in to both
When both versions are open on the same computer, signing in to one may require you to sign in again to the other. This is expected.
:::

## Uninstalling

1. Right-click the tray icon → **Quit**.
2. In Windows **Settings → Apps** or **Control Panel → Programs and Features**, find **QuestionBank** and uninstall it.

The uninstaller will:

- End the running app process;
- Remove the program files and the startup entry;
- Remove the firewall rule added by LAN sharing.

### macOS

1. Quit the app with <kbd>⌘Q</kbd> (or right-click the Dock icon → **Quit**).
2. Drag **QuestionBank** from **Applications** to the Trash.
3. **Open at Login** stops working once the app is gone; if it still shows under **System Settings → General → Login Items**, remove it there.

## Is Data Kept After Uninstalling?

Uninstalling does **not** automatically delete your data directory (Windows: `%APPDATA%\QuestionBank`; macOS: `~/Library/Application Support/QuestionBank`).

- To remove everything: delete the directory manually.
- To keep / migrate it: copy the directory first, then delete it; after reinstalling, put it back to restore your data.

::: warning Deletion is permanent
Manually deleting the data directory permanently deletes all your question bank data. Make sure you have a backup before doing this.
:::
