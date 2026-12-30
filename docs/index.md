---
layout: home
markdownStyles: false

landing:
  badge: 开源免费 · AGPL-3.0
  title: AI 原生的
  highlight: 题库系统
  tagline: 智能导入、多题型、多供应商 AI、知识点 RAG 与审核工作流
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
    - label: 组稿工作台
      src: /examples/compositions.png
  featuresTitle: 从录题到出卷，一处完成
  features:
    - title: 多格式智能导入
      details: 上传 Word / Markdown / 图片，AI 自动抽取结构化题目（上传 → 审核 → 入库）。
      link: /features/import
    - title: 多题型支持
      details: 单选、多选、填空（多解）、判断、解答题；富文本 + LaTeX 公式。
      link: /features/questions
    - title: AI 多供应商
      details: Gemini、OpenAI 及所有 OpenAI 兼容 API，配置存于数据库、可热切换。
      link: /admin/ai-config
    - title: 知识点 RAG
      details: ChromaDB 向量检索 + 批量重排序，把 AI 推荐的知识点映射到标准体系。
      link: /features/knowledge-points
    - title: 审核工作流
      details: 草稿 → 待审 → 发布 → 归档，含审核日志、软删除、批量操作。
      link: /features/review-workflow
    - title: 组卷 / 试题篮
      details: 跨条件筛选、临时收藏、导出。
      link: /features/questions
  downloadTitle: 一套题库，三种用法
  downloadSubtitle: 功能一致，按使用规模选择
  compare:
    text: 查看版本对比
    link: /guide/editions
  modes:
    - kind: 桌面版
      name: 个人使用
      details: 装在自己的电脑上备课出卷，内置数据库，数据留在本机。
      action: 下载桌面版
      link: '#desktop'
    - kind: 桌面版
      name: 局域网共享
      details: 打开一个开关，同一办公室或机房的同事用浏览器访问你电脑上的题库。
      action: 如何开启
      link: /desktop/lan-sharing
    - kind: Docker Compose
      name: 服务器版
      details: 部署到长期在线的服务器，使用 MySQL，适合学校和机构的正式题库。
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
