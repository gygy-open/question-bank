[简体中文](./README.md) | **English**

# QuestionBank — AI-Native Open-Source Teaching Software

**QuestionBank** is free, open-source, AI-native teaching software for teachers and teaching teams, covering the question bank, paper building, homework, grading and learning insights. It ships as a desktop app for Windows and macOS and as a server edition, so it works for individual use as well as for collaboration on a LAN or across a team.

![Question bank](./docs/public/examples/questions.en.png)
![Learning insights](./docs/public/examples/insights.en.png)

## 🧭 Start With What You Have

- **Existing papers**: hand Word, PDF, image or Markdown files to [Smart Import](https://gygy-open.github.io/question-bank/en/features/import). AI splits them into questions; after review, save them to the bank and as a composition, then assign, collect, grade and see the insights.
- **Workbook or blackboard questions**: no need to enter them. Give the number of questions to [assign homework](https://gygy-open.github.io/question-bank/en/features/homework), then tap who got what wrong.

## ✨ Key Features

### Question Bank & Papers

| Module | Description |
| ------ | ------ |
| Smart Import | Word / PDF / Markdown / images, plus .zip archives or whole folders with local images; AI extraction, or tag-based parsing that needs no AI; background recognition → review → save |
| Question Bank | Multi-criteria filtering, bulk actions, knowledge point / tag linking, material questions, rich text + tables + LaTeX, public / private visibility, duplicate checks, soft delete |
| Knowledge Points & Tags | Tree-structured knowledge points per question bank with automatic vector matching; tag categories and bulk import from Excel |
| Compositions | Personal / team spaces with folders, Question Basket, free layout with numbering and score controls, finalized versions, export to Word / LaTeX |
| Review Workflow | Draft → Pending Review → Published → Archived, with a review log |

### Homework, Grading & Insights

| Module | Description |
| ------ | ------ |
| Classes & Students | Paste a class list from Excel; assign to classes or selected students |
| Homework & Exams | Assign a composition, or just question numbers; enter scores in the gradebook, with Excel import and export |
| Collection & Grading | Collect answer sheets by scanning a QR code with a phone, or upload a whole stack and split it by student; grade beside the photos, with optional AI suggestions that **count only after you confirm them** |
| Insights & Mistake Book | Item statistics, knowledge point diagnosis, class comparison, per-student profile and mistake book, one-click remedial papers |

### AI & Collaboration

| Module | Description |
| ------ | ------ |
| AI Assistant | Find questions and create compositions in chat, and propose changes to the current composition; changes are previewed first, and you apply or discard them |
| MCP Access | Let Claude, Cursor, VS Code and other AI tools search and add questions and build papers |
| Permissions & Teams | Per-question-bank Viewer / Editor / Manager roles. See [Permissions & Roles](https://gygy-open.github.io/question-bank/en/admin/permissions) |
| System Settings | Hot-swappable AI providers and models, prompt templates, backup and restore, activity logs. See [AI Providers & Models](https://gygy-open.github.io/question-bank/en/admin/ai-config) |

A student portal, online answering and self-practice are still planned.

## 🚀 Quick Start

We recommend downloading the **desktop edition**: a Windows tray app or macOS menu bar app with the backend, frontend and an SQLite database built in. **No database or Docker required.** The steps below are for Windows; for macOS see [Installation & First Launch](https://gygy-open.github.io/question-bank/en/desktop/install).

1. Open [GitHub Releases](https://github.com/gygy-open/question-bank/releases) and download the latest `QuestionBank-Setup-x.y.z.exe`.
2. Run the installer and follow the wizard.
3. After installation, the app stays in the notification area as a **tray icon**. Right-click it → **Open QuestionBank** to start the setup wizard (create an administrator account), and you're ready to go.

All data is stored in `%APPDATA%\QuestionBank`. To back up, close the app and copy that folder.

Docs: [Installation & First Launch](https://gygy-open.github.io/question-bank/en/desktop/install) · [Personal Use](https://gygy-open.github.io/question-bank/en/desktop/personal)

## 🌐 Other Deployment Options

- **LAN sharing** — Turn on sharing in the desktop edition so colleagues on the same network can use it, with no extra deployment. See [LAN Sharing](https://gygy-open.github.io/question-bank/en/desktop/lan-sharing).
- **Server edition (Docker Compose)** — For team collaboration / production, with the full MySQL + ChromaDB stack. Pull the prebuilt images and start with one command; no local build needed. See [Docker Compose Deployment](https://gygy-open.github.io/question-bank/en/server/docker).

## 📚 Docs & Feedback

📖 Documentation: <https://gygy-open.github.io/question-bank/en/>

Questions and bug reports are welcome in [GitHub Issues](https://github.com/gygy-open/question-bank/issues).

## 📄 License

This project is licensed under [AGPL-3.0-or-later](./LICENSE). This means:

- ✅ Free to use, modify and distribute
- ✅ Commercial use allowed
- ⚠️ **If you provide it as a network service**, you must publish your modified source code
- ⚠️ Derivative works must use the same AGPL license

## 🤝 Contributing

Issues and pull requests are welcome. For the development environment, architecture and code conventions, see:

- [Contributing Guide](./CONTRIBUTING.md) (Chinese) · [Contributing (English docs)](https://gygy-open.github.io/question-bank/en/development/contributing)
- [Development Docs](https://gygy-open.github.io/question-bank/en/development/local-setup)
- [Architecture](https://gygy-open.github.io/question-bank/en/development/architecture)
