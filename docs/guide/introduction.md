# 产品简介

**QuestionBank** 是一款 AI 原生的开源免费教学软件，面向老师和教研组，覆盖题库、组卷、作业、阅卷和学情分析。

## 从手头的材料开始

- **有现成试卷**：用[智能导入](/features/import)把 Word、PDF、图片、Markdown 拆成题目，审核后入库并存为稿件，接着就能[布置](/features/exams)、[收卷批改](/features/photo-grading)、看[学情](/features/insights)。
- **练习册或黑板上的题**：不用录题，填上题数就能[布置作业](/features/homework)，批完记下谁错了哪题。

## 能做什么

| 环节 | 功能 |
|------|------|
| 收集题目 | [智能导入](/features/import)、[题库管理](/features/questions)、[知识点](/features/knowledge-points)与[标签](/features/subjects-and-tags)、[审核工作流](/features/review-workflow) |
| 组卷 | 试题篮挑题，在[组稿工作台](/features/compositions)排版、定稿，导出 Word / LaTeX |
| 布置与批改 | [班级与学生](/features/rosters)、[考试与成绩](/features/exams)、[平时作业](/features/homework)、[拍照收卷与批改](/features/photo-grading) |
| 学情 | [知识点诊断、错题本和巩固卷](/features/insights) |

AI 可以帮你拆题、匹配知识点、组卷，也能给答卷提出建议分，由你确认；外部 AI 工具可以通过 [MCP](/features/mcp) 接入。支持 Gemini、OpenAI 及所有 OpenAI 兼容 API（DeepSeek、通义、私有部署等）。没有配置 AI 时，手工录题、按标签解析导入、布置和批改照常可用。

学生端、在线作答与自主刷题尚在规划中。

## 界面总览

![](../public/examples/questions.png)

![](../public/examples/insights.png)

## 版本形态

QuestionBank 提供两种部署形态，请先阅读 [版本与选型](/guide/editions) 选择适合你的方式：

- **桌面版**（Windows 托盘应用 / macOS 菜单栏应用）：开箱即用，适合个人或小团队；可在托盘一键开启[局域网共享](/desktop/lan-sharing)。
- **服务器版**（Docker Compose）：部署在服务器上，使用 MySQL，适合团队与生产环境。

## 下一步

- 不确定用哪个版本 → [版本与选型](/guide/editions)
- 直接安装桌面版 → [安装与首次启动](/desktop/install)
- 部署服务器版 → [Docker Compose 部署](/server/docker)
- 逐个了解功能 → [功能手册](/features/import)
