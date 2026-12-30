**简体中文** | [English](./README.en.md)

# QuestionBank —— AI 原生的开源教学软件

**QuestionBank** 是一款 AI 原生的开源免费教学软件，面向老师和教研组，覆盖题库、组卷、作业、阅卷和学情分析。支持 Windows / macOS 桌面版和服务器版，既可个人使用，也可在局域网或团队环境中协作。

![题库示例](./docs/public/examples/questions.png)
![学情示例](./docs/public/examples/insights.png)

## 🧭 从手头的材料开始

- **有现成试卷**：把 Word、PDF、图片、Markdown 交给[智能导入](https://gygy-open.github.io/question-bank/features/import)，AI 拆成题目，审核后入库并存为稿件，接着就能布置、收卷、批改、看学情。
- **练习册或黑板上的题**：不用录题，填上题数就能[布置作业](https://gygy-open.github.io/question-bank/features/homework)，批完点一下记下谁错了哪题。

## ✨ 核心功能

### 题库与组卷

| 模块 | 说明 |
| ------ | ------ |
| 智能导入 | Word / PDF / Markdown / 图片，以及带本地图片的 .zip 或整个文件夹；AI 抽取，或按 `【题目】` 等标签解析（无需 AI），后台识别 → 审核 → 入库 |
| 题库管理 | 多条件筛选、批量操作、知识点 / 标签关联、材料题、富文本 + 表格 + LaTeX、公开 / 私有可见性、录入查重、软删除 |
| 知识点与标签 | 按题库组织的树形知识点，向量检索自动匹配；标签分类与 Excel 批量导入 |
| 组稿工作台 | 个人 / 团队空间与文件夹、试题篮、自由排版与题号 / 分值控制、定稿版本，导出 Word / LaTeX |
| 审核工作流 | 草稿 → 待审 → 发布 → 归档，记录审核日志 |

### 作业、阅卷与学情

| 模块 | 说明 |
| ------ | ------ |
| 班级与学生 | 从 Excel 复制名单批量添加，按班级或指定学生布置 |
| 作业与考试 | 用系统里的稿件布置，或只填题号；成绩册直接录分，支持 Excel 导入导出 |
| 收卷与批改 | 手机扫码拍照收卷、整叠上传后分卷；对照答卷照片打分，AI 可给建议分，**老师确认后才计入成绩** |
| 学情与错题本 | 题目统计、知识点诊断、各班对比、学生个人学情与错题本，按薄弱点一键生成巩固卷 |

### AI 与协作

| 模块 | 说明 |
| ------ | ------ |
| AI 助手 | 对话中找题、创建稿件，对当前稿件提出修改；改动先预览，由你应用或放弃 |
| MCP 接入 | 让 Claude、Cursor、VS Code 等外部 AI 工具检索题目、录题、组卷 |
| 权限与团队 | 按题库授予只读 / 可编辑 / 题库负责人角色。详见 [权限与角色](https://gygy-open.github.io/question-bank/admin/permissions) |
| 系统设置 | AI 供应商与模型热配置、Prompt 模板、备份与恢复、操作审计。详见 [AI 供应商与模型](https://gygy-open.github.io/question-bank/admin/ai-config) |

学生端、在线作答与自主刷题尚在规划中。

## 🚀 快速体验 (Quick Start)

推荐直接下载**桌面版**：Windows 托盘应用或 macOS 菜单栏应用，内置后端、前端与 SQLite 数据库，**无需安装数据库或 Docker**。下面以 Windows 为例，macOS 见[安装与首次启动](https://gygy-open.github.io/question-bank/desktop/install)。

1. 打开 [GitHub Releases](https://github.com/gygy-open/question-bank/releases)，下载最新的 `QuestionBank-Setup-x.y.z.exe`。
2. 双击运行安装程序，按向导完成安装。
3. 安装后应用以**托盘图标**常驻任务栏右下角，右键 → 「打开题库」进入初始化向导（创建管理员账号）即可使用。

数据统一存放在 `%APPDATA%\QuestionBank`，关闭应用后直接复制该目录即可备份。

详见文档：[安装与首次启动](https://gygy-open.github.io/question-bank/desktop/install) · [个人使用](https://gygy-open.github.io/question-bank/desktop/personal)

## 🌐 其他部署方式

- **局域网共享** — 桌面版打开共享开关，让同网段的同事一起用，无需额外部署。详见 [局域网共享](https://gygy-open.github.io/question-bank/desktop/lan-sharing)。
- **服务器版（Docker Compose）** — 多人协作 / 生产环境，完整 MySQL + ChromaDB 技术栈，直接拉取预构建镜像一键启动，无需本地构建。详见 [Docker Compose 部署](https://gygy-open.github.io/question-bank/server/docker)。

## 📚 文档与反馈

📖 在线文档：<https://gygy-open.github.io/question-bank/>

<table>
  <tr>
    <td align="center">
      <img src="./docs/public/qrcode_for_gh_ef2f2e31e4f8_258.jpg" alt="微信公众号二维码" width="180" /><br />
      关注公众号，反馈&获取动态
    </td>
    <td align="center">
      <img src="./docs/public/qr_tip.png" alt="赞赏二维码" width="180" /><br />
      激励作者☕，让项目变得更好
    </td>
  </tr>
</table>

## 📄 开源协议

本项目采用 [AGPL-3.0-or-later](./LICENSE) 协议。这意味着：

- ✅ 自由使用、修改、分发
- ✅ 商业使用
- ⚠️ **通过网络提供服务时**，必须公开你的修改代码
- ⚠️ 衍生作品必须使用相同的 AGPL 协议

## 🤝 贡献指南

欢迎提交 Issue 和 Pull Request。开发环境、项目架构与代码约定请参阅：

- [贡献指南](./CONTRIBUTING.md)
- [开发文档](https://gygy-open.github.io/question-bank/development/local-setup)
- [架构文档](https://gygy-open.github.io/question-bank/development/architecture)
