---
layout: home
markdownStyles: false

landing:
  badge: 开源免费 · AGPL-3.0
  title: AI 原生的
  highlight: 教学软件
  tagline: 智能导入试卷、组卷布置、拍照收卷、批改与学情分析
  download:
    generic: 下载桌面版
    server: 部署服务器版
    windows: 下载 Windows 版
    macArm: 下载 macOS 版（Apple 芯片）
    macIntel: 下载 macOS 版（Intel）
    linux: 使用 Docker 部署
    mobile: 查看下载选项
    windowsReq: Windows 10 / 11（64 位）
    macReq: macOS 13 及以上
    linuxNote: Linux 请使用 Docker 部署服务器版
    mobileNote: 桌面版支持 Windows 和 macOS，请在电脑上下载
    switchToIntel: Intel 芯片的 Mac？下载 Intel 版
    switchToArm: Apple 芯片的 Mac？下载 Apple 芯片版
    macHelp: 首次打开被系统拦截？
    macHelpLink: /desktop/install
    serverLink: /server/docker
    all: 全部下载与部署方式
    action: 下载
    recommended: 适合你的设备
  screens:
    - label: 题库管理
      src: /examples/questions.png
    - label: 学情分析
      src: /examples/insights.png
    - label: 组稿工作台
      src: /examples/compositions.png
  featuresTitle: 从导入试卷到看清学情，一处完成
  features:
    - title: 智能导入
      details: Word / PDF / Markdown / 图片，AI 拆成题目，审核后入库，可直接存为稿件；按标签解析无需 AI。
      link: /features/import
    - title: 题库与组卷
      details: 知识点、标签与审核工作流管好题目，试题篮挑题组卷，导出 Word / LaTeX。
      link: /features/compositions
    - title: 作业与考试
      details: 用系统里的稿件布置；练习册上的作业不录题，填题数就能布置。
      link: /features/homework
    - title: 收卷与批改
      details: 手机扫码拍照收卷，整叠上传后分卷；AI 给建议分，老师确认后才计入成绩。
      link: /features/photo-grading
    - title: 学情与巩固卷
      details: 知识点诊断、各班对比、学生错题本，按薄弱点一键生成巩固卷。
      link: /features/insights
    - title: AI 与 MCP
      details: 支持 Gemini、OpenAI 及兼容接口；Claude、Cursor 等可通过 MCP 录题组卷。
      link: /features/mcp
  downloadTitle: 一套软件，三种用法
  downloadSubtitle: 功能一致，按使用规模选择
  compare:
    text: 查看版本对比
    link: /guide/editions
  modes:
    - kind: 桌面版
      name: 个人使用
      details: 装在自己的电脑上出卷、批改、看学情，内置数据库，数据保存在本机。
      action: 下载桌面版
      link: '#desktop'
    - kind: 桌面版
      name: 局域网共享
      details: 打开一个开关，同一办公室或机房的同事用浏览器访问你电脑上的 QuestionBank。
      action: 如何开启
      link: /desktop/lan-sharing
    - kind: Docker Compose
      name: 服务器版
      details: 部署到长期在线的服务器，使用 MySQL，适合学校和机构长期使用。
      action: 查看部署文档
      link: /server/docker
  platformsTitle: 桌面版安装包
  platforms:
    windows:
      name: Windows
      requirement: Windows 10 / 11（64 位）安装包
    macArm:
      name: macOS · Apple 芯片
      requirement: M 系列芯片，macOS 13 及以上
    macIntel:
      name: macOS · Intel
      requirement: Intel 芯片，macOS 13 及以上
---

<HomeLanding />
