---
layout: home
markdownStyles: false

landing:
  badge: Free & open source · AGPL-3.0
  title: The AI-native
  highlight: question bank
  tagline: Smart import, multiple question types, multi-provider AI, knowledge point RAG, and a review workflow
  download:
    generic: Download desktop app
    server: Deploy a server
    windows: Download for Windows
    macArm: Download for macOS (Apple silicon)
    macIntel: Download for macOS (Intel)
    linux: Deploy with Docker
    mobile: See download options
    windowsReq: Windows 10 / 11 (64-bit)
    macReq: macOS 13 or later
    linuxNote: On Linux, deploy the server edition with Docker
    mobileNote: The desktop app runs on Windows and macOS. Download it on your computer.
    switchToIntel: Intel Mac? Get the Intel build
    switchToArm: Apple silicon Mac? Get the Apple silicon build
    macHelp: Blocked on first launch?
    macHelpLink: /en/desktop/install
    serverLink: /en/server/docker
    all: All downloads and deployment options
    action: Download
    recommended: For your device
  screens:
    - label: Question bank
      src: /examples/questions.en.png
    - label: Compositions
      src: /examples/compositions.en.png
  featuresTitle: From question entry to finished papers
  features:
    - title: Smart Multi-Format Import
      details: Upload Word / Markdown / images and AI extracts structured questions automatically (upload → review → save to bank).
      link: /en/features/import
    - title: Multiple Question Types
      details: Single choice, multiple choice, fill-in-the-blank (multiple answers), true/false, and free response; rich text + LaTeX formulas.
      link: /en/features/questions
    - title: Multi-Provider AI
      details: Gemini, OpenAI, and any OpenAI-compatible API; configuration lives in the database and can be switched on the fly.
      link: /en/admin/ai-config
    - title: Knowledge Point RAG
      details: ChromaDB vector search + batch reranking maps AI-suggested knowledge points onto your standard framework.
      link: /en/features/knowledge-points
    - title: Review Workflow
      details: Draft → Pending Review → Published → Archived, with review logs, soft delete, and bulk actions.
      link: /en/features/review-workflow
    - title: Paper Building / Question Basket
      details: Filter across criteria, save questions temporarily, and export.
      link: /en/features/questions
  downloadTitle: One question bank, three ways to run it
  downloadSubtitle: Same features. Pick by the size of your team.
  compare:
    text: Compare editions
    link: /en/guide/editions
  modes:
    - kind: Desktop app
      name: Just you
      details: Prepare lessons and papers on your own computer. The database is built in and your data stays local.
      action: Download the desktop app
      link: '#desktop'
    - kind: Desktop app
      name: LAN sharing
      details: Flip one switch and colleagues in the same office or computer room open your question bank in their browser.
      action: How to turn it on
      link: /en/desktop/lan-sharing
    - kind: Docker Compose
      name: Server edition
      details: Runs on an always-on server with MySQL, for the shared question bank of a school or organization.
      action: Deployment guide
      link: /en/server/docker
  platformsTitle: Desktop installers
  platforms:
    windows:
      name: Windows
      requirement: Installer for Windows 10 / 11 (64-bit)
    macArm:
      name: macOS · Apple silicon
      requirement: M-series chips, macOS 13 or later
    macIntel:
      name: macOS · Intel
      requirement: Intel chips, macOS 13 or later
---

<HomeLanding />
