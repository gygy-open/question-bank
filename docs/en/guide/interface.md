# Interface & Shortcuts

## Layout

- **Sidebar**: **Home** and **Import Queue** sit at the top, followed by three groups: **Question Bank** (Questions, Material Questions, Media Library, Knowledge Points, Tags; switch the current question bank next to the group name), **Compositions**, and **Assessment & Insights** (Classes & Students, Homework & Exams). It collapses to icons in narrow windows, and also when you open an editor (compositions, materials, question editing); the button in the top-left corner reopens it.
- **Toolbar**: every page shows where you are, a search entry and the page's actions. Click search or press <kbd>⌘K</kbd> (<kbd>Ctrl+K</kbd> on Windows) to open the command palette: jump to a page, switch light/dark mode or start an import.
- **Inspector**: the question bank and the composition editor have an **Inspector** column to the right of the content, for viewing and editing the selected item's properties; in narrow windows it slides in when you select an item. Press <kbd>⌥⌘I</kbd> (<kbd>Ctrl+Alt+I</kbd> on Windows) to hide or show it.
- **AI assistant**: open it on any page with the **AI Assistant** button at the right of the toolbar or <kbd>⌘J</kbd>; it docks at the window's right edge. In wide windows it sits beside the Inspector; otherwise the Inspector folds away while the assistant is open and comes back when you close it.

## Settings

Click your avatar at the bottom of the sidebar and choose **Settings**, or press <kbd>⌘,</kbd> (<kbd>Ctrl+,</kbd> on Windows). Settings are grouped into four sections:

| Group | Contents | Visible to |
|-------|----------|------------|
| Personal | Account, Appearance & Language, My AI Models, MCP access | Everyone |
| Question Bank | Question Banks, Prompts | Administrators and question bank managers |
| Team | Team Management | Everyone |
| System | General, Global AI Models, Sign-Up, Users, Activity Logs, Backup & Restore, LAN Sharing, About | Administrators (LAN Sharing and About are visible to everyone) |

The back button in the top-left corner returns to the page you came from.

## Keyboard Shortcuts

| Action | macOS | Windows / Linux |
|--------|-------|-----------------|
| Command palette | <kbd>⌘K</kbd> | <kbd>Ctrl+K</kbd> |
| Open settings | <kbd>⌘,</kbd> | <kbd>Ctrl+,</kbd> |
| Focus the page's search field | <kbd>⌘F</kbd> | <kbd>Ctrl+F</kbd> |
| New (question, import, material, composition, tag or knowledge point, depending on the page) | <kbd>⌘N</kbd> | <kbd>Ctrl+N</kbd> |
| Show / hide the Inspector | <kbd>⌥⌘I</kbd> | <kbd>Ctrl+Alt+I</kbd> |
| Show / hide the AI assistant | <kbd>⌘J</kbd> | <kbd>Ctrl+J</kbd> |
| Show / hide the sidebar | <kbd>⌃⌘S</kbd> | Click the top-left button |

### Question list

Click a question first (or press <kbd>↓</kbd>), then use these keys. They do nothing while the cursor is in the search field, a filter or an editor.

| Action | macOS | Windows / Linux |
|--------|-------|-----------------|
| Previous / next question | <kbd>↑</kbd> <kbd>↓</kbd> | <kbd>↑</kbd> <kbd>↓</kbd> |
| Extend the selection | <kbd>⇧↑</kbd> <kbd>⇧↓</kbd>, or <kbd>⇧</kbd>-click | <kbd>Shift+↑</kbd> <kbd>Shift+↓</kbd>, or <kbd>Shift</kbd>-click |
| Select / deselect one question | <kbd>⌘</kbd>-click | <kbd>Ctrl</kbd>-click |
| Select the page / clear the selection | <kbd>⌘A</kbd> / <kbd>Esc</kbd> | <kbd>Ctrl+A</kbd> / <kbd>Esc</kbd> |
| Quick Look (press again to close; <kbd>↑</kbd> <kbd>↓</kbd> switch questions) | <kbd>Space</kbd> | <kbd>Space</kbd> |
| Open the editor (or double-click the question) | <kbd>↩</kbd> | <kbd>Enter</kbd> |
| Add to / remove from the basket (adds all selected questions if any) | <kbd>B</kbd> | <kbd>B</kbd> |
| Delete (all selected questions if any; can be undone) | <kbd>⌫</kbd> or <kbd>⌘⌫</kbd> | <kbd>Delete</kbd> |

While typing in a question or formula editor, every shortcut except **Open settings** is left to the editor (for example <kbd>⌘B</kbd> bold, <kbd>⌘I</kbd> italic). On pages without a search field, <kbd>⌘F</kbd> keeps the browser's own find.

## Deleting and Undo

After deleting questions, materials or compositions, the notification offers **Undo**, which restores them exactly as they were. If you miss it, materials and compositions can still be restored from their trash. Actions that cannot be undone (such as deleting permanently) ask for confirmation first, and the button names the consequence.

## Reduce Prompts and Motion

Turn on **Reduce Prompts and Motion** in **Settings → Appearance & Language** to switch off celebration animations, the home greeting and mascot motion, and to keep notifications brief. It also applies automatically when your operating system's reduced-motion setting is on.
