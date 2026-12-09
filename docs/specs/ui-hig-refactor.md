# QuestionBank UI 与信息架构重构方案（Apple HIG 指导版）

> **指导思想**：[Apple Human Interface Guidelines (HIG)](https://developer.apple.com/cn/design/human-interface-guidelines/)
> **适用范围**：Web SPA 及基于 `pywebview` 的 macOS / Windows 桌面客户端
> **技术栈策略**：**保留现有 `Shadcn Vue + Reka UI + Tailwind CSS v4` 体系**，通过调整 Design Tokens、信息架构与局部原语样式落地，不更换底层组件库。

---

## 1. 背景与核心设计原则

QuestionBank 是一个面向学科教师与教研团队的高密度专业生产力工具，兼具 Web 端与桌面端交付形态。将 Apple HIG 的三大核心原则映射到本项目语境：

1. **尊崇内容（Deference）**
   - 题目正文、数学公式（KaTeX / MathLive）、试卷画布是绝对主角。
   - 减少厚重边框、重复的装饰性卡片和固定高占位顶栏，通过留白、明度差与轻量材质让界面框架“退居幕后”。
2. **清晰度（Clarity）**
   - 信息架构遵循 **“Sidebar 管位置（Where），Toolbar 管当前页动作（What），Settings 管全局偏好（Preferences）”**。
   - 文本排版具备明确的层级对比，题号、分值、统计指标统一使用等宽数字（`tabular-nums`）。
3. **层次感（Depth）与直接操作（Direct Manipulation）**
   - 建立标准的桌面端多栏空间结构（Sidebar + Content + Inspector / AI），滚动时内容从半透明工具栏下方滑过。
   - 优先使用画布内就地操作、Inspector 检查器、Popover 和右键上下文菜单（Context Menu），仅在必须中断确认或聚焦单一任务时使用模态弹窗（Modal Sheet / AlertDialog）。

---

## 2. 技术栈决策：为什么不更换 UI 组件库

基于 [package.json](../../frontend/package.json) 与 [components.json](../../frontend/components.json) 的现状评估：

- **底层无头原语成熟**：项目基于 `reka-ui`（Headless），无障碍、键盘导航、焦点管理、`Command`、`ContextMenu`、`Resizable`、`Dialog`、`Popover` 等交互行为已完备。
- **源码完全可控**：[app/components/ui/](../../frontend/app/components/ui) 下的组件源码直接归项目所有，修改 Tailwind 类名即可重塑为 Apple HIG 视觉风格，无黑盒主题覆盖包袱。
- **避免高风险重写**：全站 26 个页面及大量业务组件已深度绑定 `vee-validate` + `zod`、`@tanstack/vue-table`、Tiptap 编辑器与 `vue-sonner`，更换组件库成本极高且收益远低于直接演进设计系统。

---

## 3. 信息架构（IA）重构

### 3.1 现状诊断

1. **侧边栏过载**：[AppSidebar.vue](../../frontend/app/components/AppSidebar.vue) 底部同时混杂了局域网共享（`LanShareDialog`）、用户管理、操作日志、学科管理、系统设置、用户头像菜单与折叠按钮，高频导航与低频系统配置缺乏隔离。
2. **二级导航割裂**：题库与复合题材料共用侧栏入口，却在页面顶部额外渲染 [QuestionBankNav.vue](../../frontend/app/components/QuestionBankNav.vue) 占用垂直空间；导入相关路由同时存在 `imports.vue`、`imports/index.vue`、`import/smart.vue`。
3. **页头位置感弱**：[PageHeader.vue](../../frontend/app/components/PageHeader.vue) 仅渲染了孤立标题，深层页面（组卷编辑、导入审阅详情）缺少层级面包屑与统一工具栏语义。

### 3.2 重构后的三层 IA 模型

| 层级 | 职责 | 承载内容 | 交互形式 |
| :--- | :--- | :--- | :--- |
| **L1：上下文（Context）** | 定义当前工作范围 | 学科切换器（`SubjectSelector`） | Sidebar 顶部固定 Picker |
| **L2：核心工作区（Primary Nav）** | 高频业务流转 | 1. **概览**（`/`）<br>2. **资源库**：单题（`/questions`）、材料题（`/materials`）、媒体库（`/media`）<br>3. **导入队列**（`/imports`，保留待审核角标）<br>4. **组卷空间**：共享空间（`/compositions/shared`）、个人空间（`/compositions/personal`）<br>5. **学科大纲**：知识点（`/knowledge-points`）、标签（`/tags`） | Sidebar 主体分组（圆角胶囊选中态） |
| **L3：系统与偏好（Preferences）** | 低频管理与全局设置 | 个人资料、外观/语言、我的 AI；系统通用、AI 引擎、Prompt 模板、注册策略、MCP、学科管理、用户管理、操作日志、关于 | 统一收拢进设置中心（`⌘,` / 齿轮入口），Sidebar Footer 仅保留用户入口、设置入口与局域网共享状态 |

### 3.3 导航与路由收敛要点

- 废除 [QuestionBankNav.vue](../../frontend/app/components/QuestionBankNav.vue) 独立的二级横条，将 `单题 | 材料题` 切换整合进统一工具栏的 **Segmented Control（分段控制器）**。
- 梳理导入模块路由入口，统一以 `/imports`（列表）与 `/imports/[id]`（审阅详情）作为唯一入口心智，清理或重定向历史冗余入口。

---

## 4. 空间与多栏布局体系

将 [default.vue](../../frontend/app/layouts/default.vue) 演进为桌面级三栏结构（Split View Architecture）：

```text
+--------------------+--------------------------------------------+------------------------+
|  Sidebar (半透明)   |  Unified Toolbar (52px, 面包屑/分段/动作)   |  Right Pane (可切换)    |
|  220px ~ 240px     +--------------------------------------------+  320px ~ 420px (可拖拽) |
|                    |                                            |                        |
|  [学科选择器 v]     |  主内容区 (Content Canvas)                  |  [属性检查器 | AI 助手]  |
|                    |  - 题目列表 / 导入审阅 / 试卷画布            |  - 题目属性 / 查重详情   |
|  核心工作区         |  - 留白呼吸感 + tabular-nums 排版           |  - 组卷排版 / 分值 / 大纲 |
|    概览            |                                            |  - 全局 AI 副驾驶       |
|    资源库          |                                            |                        |
|    导入队列   [3]  |                                            |                        |
|    ...             |                                            |                        |
+--------------------+--------------------------------------------+------------------------+
```

### 4.1 统一工具栏（Unified Toolbar）

改造 [PageHeader.vue](../../frontend/app/components/PageHeader.vue)：
- **尺寸与材质**：高度收敛为 `h-13`（52px），背景使用半透明毛玻璃（`backdrop-blur-md bg-background/80`）与极淡底边框（`border-b border-border/60`）。
- **区域划分**：
  - **左侧**：Sidebar 折叠触发器 + 真实层级面包屑（支持点击返回上级，如 `共享空间 > 高一期中 > 数学试卷`）或视图分段控制器。
  - **右侧**：全局命令触发器（`⌘K` 提示） + 当前页面核心动作按钮（最多 1 个主色 Prominent CTA） + Inspector / AI 面板切换按钮。

### 4.2 上下文感知右侧栏（Inspector + AI）

改造 [ChatSidePanel.vue](../../frontend/app/components/chat/ChatSidePanel.vue) 的定位：
- 从单纯的“AI 聊天抽屉”升级为 **Right Pane（右侧检查器与副驾驶容器）**。
- 顶部提供 Segmented Control 在 `检查器（Inspector）` 与 `AI 助手` 之间切换（在组卷编辑器场景下扩展为 `排版与分值 | 大纲 | AI 助手`）。
- 目标是让用户在不遮挡中央主内容/画布的前提下完成属性调整与 AI 协作。

---

## 5. 核心页面重构蓝图

### 5.1 题库管理（[questions/index.vue](../../frontend/app/pages/questions/index.vue)）

- **筛选器收敛**：
  - 保留高频核心筛选（关键词搜索 + `题型`、`难度`、`状态` 胶囊选择器）。
  - 将低频筛选（录入人、审核人、导入批次、归属关系、知识点/标签多选组合）收拢至 Toolbar 的 `筛选（Filter Popover）` 中，已生效条件以可一键清除的 Filter Chips 展示。
- **底部悬浮批量操作条（Floating Action Pill）**：
  - 勾选题目后，在视口底部居中浮现毛玻璃胶囊条（`已选 N 题` + `加入题篮` / `直接组卷` / `批量删除` + `取消选择`），避免在列表顶部挤压正文空间。
- **题篮（Question Basket）**：
  - 作为暂存区收纳于 Toolbar 右侧带数字徽章的图标入口，点击以 Popover 或右侧栏展开。

### 5.2 组卷编辑器（[compositions/[scope]/[id]/index.vue](../../frontend/app/pages/compositions/[scope]/[id]/index.vue)）

- **纸张画布优先**：中央 [CompositionTiptapCanvas.vue](../../frontend/app/components/composition-next/CompositionTiptapCanvas.vue) 保持纯净排版视野，题块操作手柄仅在悬停或选中时浮现。
- **面板整合**：将分散的 `CompositionSettingsPanel`、`CompositionNumberingPanel`、`CompositionScoringPanel`、`CompositionQuestionDisplayPanel` 整合进右侧 Inspector 的折叠分组（Disclosure Groups）。
- **Toolbar 动作精简**：返回上级 + 可就地编辑的试卷标题 + 微字保存状态（`已保存` / `保存中...`） + 历史版本（Sheet） + 导出菜单。

### 5.3 导入与审阅（[imports/index.vue](../../frontend/app/pages/imports/index.vue) & `[id].vue`）

- **队列列表**：按任务状态清晰分组（`待审阅` / `处理中` / `异常暂停` / `已完成`），使用轻量状态圆点与进度指示替代大面积彩色底块。
- **主从分栏审阅（Master-Detail）**：审阅详情页左侧显示原文件摘要与解析题目大纲，右侧展示当前题目的富文本编辑与查重比对（`ImportDuplicateNotice`），顶部 Toolbar 固定“全部确认入库”主操作。

### 5.4 设置中心（[settings.vue](../../frontend/app/pages/settings.vue)）

- 采用 macOS **System Settings** 布局范式：
  - 左侧：带图标与分组标题的导航列表（分 `个人偏好` 与 `系统管理` 两段，按权限动态显隐）。
  - 右侧：固定阅读宽度（`max-w-2xl`）的 **Inset Grouped List（内嵌圆角分组卡片）**，每行严格保持“左侧标题与说明 + 右侧 Switch / Select / Action”对齐。

---

## 6. 视觉与交互规范（Design Tokens）

### 6.1 表面、材质与色彩

在 [tailwind.css](../../frontend/app/assets/css/tailwind.css) 中优化以下基础 Token：
- **层级明度差**：浅色模式下 Sidebar 采用微冷灰（如 `#f5f5f7`），主内容区为纯白（`#ffffff`）；深色模式下保持深灰层级差，减少对高对比度边框的依赖。
- **半透明材质**：Toolbar、Popover、DropdownMenu、悬浮批量条统一使用 `backdrop-blur-xl` + 半透明背景色 + `border-border/60` 细边框。
- **Sidebar 选中态**：移除当前 `border-l-2` 左侧竖条，改为圆角矩形填充（`rounded-md bg-primary/12 text-primary font-medium`）。
- **圆角体系**：容器与卡片使用 `rounded-xl`（12px），内部控件与菜单项使用 `rounded-md` / `rounded-lg`（6px~8px），保持内外同心圆角感。

### 6.2 排版与数字

- **系统字体栈**：优先使用 `-apple-system, BlinkMacSystemFont, "SF Pro Text", "PingFang SC", "Segoe UI", sans-serif`，使桌面客户端与操作系统原生窗口融合。
- **等宽数字**：所有题号、分值、统计计数、页码统一附加 `tabular-nums` 类，确保对齐稳定、数字变化不抖动。

### 6.3 模态与快捷键体系

- **Modality 分级**：
  - 破坏性确认 / 冲突覆盖 → 紧凑型 `AlertDialog`。
  - 复杂实体创建/编辑（如题目编辑、新建导入） → 居中 `Dialog`（统一顶部标题 + 底部右侧主按钮规范）。
  - 辅助属性、历史时间线 → 非阻塞 `Inspector` 或侧滑 `Sheet`。
- **全局快捷键（基于已有 `ui/command`）**：
  - `⌘K` / `Ctrl+K`：呼出全局命令面板（快速跳转页面、切换学科、新建题目/组卷、切换深浅色）。
  - `⌘,` / `Ctrl+,`：打开设置中心。
  - `⌘B` / `Ctrl+B`：折叠/展开左侧导航栏。

---

## 7. 渐进式实施路线图与约束

### 7.1 实施阶段

1. **Phase 1 — 设计 Token 与壳层（Shell）升级**
   - 调整 [tailwind.css](../../frontend/app/assets/css/tailwind.css) 材质、圆角与字体变量；微调 `ui/sidebar`、`ui/tabs`（Segmented Control）、`ui/button`、`ui/switch` 基础样式。
   - 重构 [AppSidebar.vue](../../frontend/app/components/AppSidebar.vue) 信息分组与 [PageHeader.vue](../../frontend/app/components/PageHeader.vue) 为 Unified Toolbar（含真实面包屑与 `⌘K` 入口）。
2. **Phase 2 — 设置中心与系统管理收敛**
   - 将 [settings.vue](../../frontend/app/pages/settings.vue) 改造为 macOS Inset Grouped 风格，并整合个人偏好与系统级管理入口。
3. **Phase 3 — 题库与导入工作流重构**
   - 合并 [QuestionBankNav.vue](../../frontend/app/components/QuestionBankNav.vue) 至工具栏分段控制器；改造 [questions/index.vue](../../frontend/app/pages/questions/index.vue) 筛选器与底部悬浮批量操作条；优化导入审阅主从布局。
4. **Phase 4 — 组卷编辑器与 Inspector 协同**
   - 将组卷编辑器分散的设置面板整合进右侧统一 Inspector，与 [ChatSidePanel.vue](../../frontend/app/components/chat/ChatSidePanel.vue) 协同切换。

### 7.2 工程约束检查清单

- **i18n 规范**：所有新增或调整的 UI 文案仅编辑 `frontend/i18n/locales/zh-CN.json`，并通过 `pnpm i18n:sync` → 翻译 → `pnpm i18n:apply` → `pnpm i18n:check` 闭环验证，确保 `i18n.test.ts` 通过。
- **KeepAlive 兼容**：由于页面启用了全局 `keepalive`，新封装的 Toolbar 状态、Breadcrumb、Inspector Tab 均需基于 `route` / `computed` 响应式驱动，禁止在模块作用域或普通 `const` 中缓存翻译文本或路由状态。
- **权限一致性**：系统设置与管理入口的收敛必须复用 `usePermissions()`（`isAdmin` / `isManagerSomewhere` / `can()`），不破坏现有路由守卫（[admin.ts](../../frontend/app/middleware/admin.ts)、[auth.global.ts](../../frontend/app/middleware/auth.global.ts)）。
- **验证要求**：每个 Phase 完成后需运行 `pnpm typecheck` 与 `pnpm test` 确保类型与单测无回归。
