---
layout: home
markdownStyles: false

landing:
  badge: Free & open source · AGPL-3.0
  title: AI-native
  highlight: teaching software
  tagline: Import existing papers, build and assign them, collect answer sheets, grade and see how students are doing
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
    - label: Learning insights
      src: /examples/insights.en.png
    - label: Compositions
      src: /examples/compositions.en.png
  featuresTitle: From imported papers to learning insights
  features:
    - title: Smart Import
      details: AI splits Word / PDF / Markdown / image files into questions; review, save and turn them into a composition. Tag-based parsing needs no AI.
      link: /en/features/import
    - title: Question Bank & Papers
      details: Knowledge points, tags and review keep questions in order; pick them into the Question Basket and export to Word / LaTeX.
      link: /en/features/compositions
    - title: Homework & Exams
      details: Assign a composition, or workbook homework without entering the questions.
      link: /en/features/homework
    - title: Collection & Grading
      details: Photograph answer sheets by phone or upload a whole stack; AI suggests scores that count only after you confirm.
      link: /en/features/photo-grading
    - title: Insights & Remedial Papers
      details: Knowledge point diagnosis, class comparison, mistake books and one-click remedial papers.
      link: /en/features/insights
    - title: AI & MCP
      details: Gemini, OpenAI and compatible APIs; Claude, Cursor and others can add questions and build papers over MCP.
      link: /en/features/mcp
  downloadTitle: One app, three ways to run it
  downloadSubtitle: Same features. Pick by the size of your team.
  compare:
    text: Compare editions
    link: /en/guide/editions
  modes:
    - kind: Desktop app
      name: Just you
      details: Build papers, grade and follow your students on your own computer. The database is built in and your data is stored locally.
      action: Download the desktop app
      link: '#desktop'
    - kind: Desktop app
      name: LAN sharing
      details: Flip one switch and colleagues in the same office or computer room open your QuestionBank in their browser.
      action: How to turn it on
      link: /en/desktop/lan-sharing
    - kind: Docker Compose
      name: Server edition
      details: Runs on an always-on server with MySQL, for long-term use by a school or organization.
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
