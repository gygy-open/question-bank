# QuestionBank UI 与信息架构重构方案（Apple HIG 指导版）

> **指导思想**：[Apple Human Interface Guidelines (HIG)](https://developer.apple.com/cn/design/human-interface-guidelines/)
> **适用范围**：Web SPA 及基于 `pywebview` 的 macOS / Windows 桌面客户端
> **技术栈策略**：**保留现有 `Shadcn Vue + Reka UI + Tailwind CSS v4` 体系**，通过调整 Design Tokens、信息架构与局部原语样式落地，不更换底层组件库。

---

## 1. 背景与核心设计原则

QuestionBank 是一个面向学科教师与教研团队的高密度专业生产力工具，兼具 Web 端与桌面端（Windows / macOS）交付形态。

本方案以 HIG [设计原则](https://developer.apple.com/cn/design/human-interface-guidelines/design-principles)（2026-06-08 重新发布版）的八项原则为依据。HIG 强调这些原则“并非千篇一律地套用”，而是用来在优先级冲突时做取舍；下表给出每项原则在本项目中的落点，后文各节的决策均应能回溯到其中一项。

| 原则 | HIG 要点 | 在本项目中的落点 | 对应章节 |
| :--- | :--- | :--- | :--- |
| **目标感**：创造有意义的产品 | 提供价值、保持专注、不重复造轮子 | 明确核心任务链路（见 1.1），导航与首屏优先服务这条链路 | 1.1、3.2 |
| **能动性**：让用户随心所欲地使用 | 不妨碍工作、直达任务；自由探索，引导可跳过；**可从误操作中恢复** | 少用模态；引导可跳过；删除等操作可撤销 | 3.4、6.5、6.6 |
| **责任感**：以用户最佳利益为核心 | 用途透明、请求许可时说明理由、说明数据如何收集与使用；保护数据、预防滥用 | 题目内容发往第三方 AI、MCP 密钥、局域网共享均需对用户透明并可控 | 6.7 |
| **熟悉感**：基于用户既有认知 | 使用已知概念；视觉与交互一致；**提供清晰反馈** | 沿用桌面应用惯用结构（侧栏 / 工具栏 / 检查器）；同一层级只用一种导航控件、同一状态只有一个来源；统一反馈规范；品牌色与语义色可区分 | 3、4、6.2、6.6 |
| **灵活**：适应不同情境与需求 | 从一开始重视无障碍；**保留用户情境**；考虑多种输入方式；**对每个平台给予同等关注** | 无障碍与紧凑宽度适配；返回时保留筛选与滚动位置；键盘可达；Windows 与 macOS 同等设计 | 6.4、6.5、6.8 |
| **简洁**：清晰直接 | 仅包含必要内容（简洁 ≠ 极简）；措辞精简；**建立层级结构** | 侧栏只放目的地；低频筛选渐进披露；工具栏至多 1 个主操作；文案精确 | 3、5.1、6.3 |
| **匠心**：重视每一个细节 | 质量奠定基调；**尽早原型、试验迭代、真实环境测试**；持续维护 | 设计 Token 与组件统一；Phase 0 原型验证，每个阶段由真实教师走查 | 6.1、6.2、7.1 |
| **愉悦感**：融入人文关怀 | 确定想激发的情绪；创造关键时刻；**不把愉悦当装饰** | **本项目的核心原则之一：尽可能给予用户情绪价值**。在不打断任务的前提下，让教师在每个关键节点感到被肯定、被支持、被照顾 | 1.2 |

### 1.1 核心任务（目标感）

产品价值集中在一条链路上，IA 与交互投入按此排序：

1. **录入**：导入文档/图片/文本（AI 识别）或手动新建题目。
2. **审核**：在导入队列中审阅、查重、修正后入库。
3. **管理与检索**：按知识点、标签、题型等找到题目。
4. **组卷**：把题目组织成试卷，排版、计分、编号。
5. **导出**：输出可打印/可分发的试卷。

推论：
- 链路上每一步都应能**一步直达下一步**（审核完成 → 查看入库题目；选中题目 → 加入组卷；组卷完成 → 导出），不应要求用户回到侧栏重新寻找。
- 学科结构（知识点、标签）与系统管理属于支撑性功能，视觉权重低于链路本身。
- 「概览」是否作为默认首页需在 Phase 0 中验证：若教师打开应用的首要意图是继续未完成的审核或组卷，首页应优先呈现“待审核 / 最近编辑的试卷”，统计图表后置（见 7.3）。

### 1.2 情绪价值（愉悦感）

> **设计原则：尽可能给予用户情绪价值。**
> 出题、审题、组卷是重复且需要高度专注的工作，常常发生在备课、考前等压力较大的时段。产品除了帮教师完成任务，还应让他们在使用过程中感到被肯定、被支持、被照顾。情绪价值是本项目的一等设计目标，与功能、效率同等对待，每个页面与流程在设计评审时都需回答“这里给用户带来了什么感受”。

**目标情绪**

| 情绪 | 含义 | 典型场景 |
| :--- | :--- | :--- |
| **安心** | 不会丢数据、不会出错、出错了也能挽回 | 自动保存、撤销误删、AI 识别结果可审核 |
| **被肯定** | 自己的付出被看见、积累有成果 | 入库数量、贡献榜、题库里程碑 |
| **被支持** | 卡住时有人帮、有路可走 | AI 助手、可执行的空状态与错误提示 |
| **轻松** | 繁琐工作被分担，过程顺畅 | 批量导入、一键组卷、导出即用 |

**落地方式**

- **关键时刻（Moments）**：以下节点必须专门设计反馈，而不只是一条通用的“操作成功”：
  - 第一次成功导入并入库、第一次完成并导出一份试卷——给予带温度的祝贺与下一步引导。
  - 导入识别完成——告诉用户“识别出 N 道题，已帮你查出 M 道疑似重复”，让 AI 分担的工作被看见。
  - 试卷定稿导出——呈现成果摘要（题量、总分、覆盖的知识点），而不是只弹一个下载。
  - 题库/个人贡献达到里程碑（如第 100、1000 道题）——在概览或贡献榜（`ContributorBoard`）中给予肯定。
  - 撤销误删成功——明确告知“已恢复，什么都没丢”。
- **文案的温度**：
  - 空状态说明“可以做什么”并给出按钮，语气鼓励而非冷冰冰的“暂无数据”。
  - 错误信息不责备用户，说明发生了什么、数据是否安全、下一步怎么办。
  - 可依据时间与情境给出得体的问候或关怀（如首页问候、深夜长时间编辑后提醒已自动保存），但不得说教或打扰。
- **陪伴感**：AI 吉祥物（`AiMascot`，用于 AI 面板头部、消息列表与开关按钮）作为情绪化的陪伴角色保留并加强，在 AI 思考、完成、出错时有对应表情或动作，让等待不枯燥。
- **细腻的动效与质感**：完成、加入组卷、拖拽落位等操作使用短促、自然的动效确认；可选的轻量庆祝效果仅用于上述关键时刻。

**边界（与 HIG“不要将愉悦感当成装饰”保持一致）**

- 情绪价值不能以牺牲效率为代价：不阻塞操作、不增加点击、不延长等待；庆祝与问候都可一键关闭或自动消失。
- 同类反馈有频率上限，重复操作（如连续批量入库）只在第一次或达到里程碑时触发，避免变成噪音。
- 遵守 `prefers-reduced-motion`（关闭庆祝动画与吉祥物动作）；设置中提供“减少提示与动效”的开关。
- 情绪化文案同样遵守 i18n 规范，并在各语言中保持自然、得体。

### 1.3 由原则推导的结构规则

- **Sidebar 管位置（Where），Toolbar 管当前页动作（What），Settings 管全局偏好（Preferences）**。
- **同一层级只用一种导航控件、同一状态只有一个来源**：不允许 Sidebar 与页内 Tabs / 分段控制器重复表达同一层级导航。
- **内容优先**：题目正文、数学公式（KaTeX / MathLive）、试卷画布是主角；减少厚重边框与重复装饰卡片，用留白、明度差与轻量材质让界面框架退后。
- **就地操作优先**：优先使用画布内操作、Inspector、Popover 与右键菜单，仅在必须中断确认或聚焦单一任务时使用模态。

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
2. **二级导航割裂**：题库与复合题材料共用侧栏入口，却在页面顶部额外渲染 [QuestionBankNav.vue](../../frontend/app/components/QuestionBankNav.vue) 占用垂直空间；且 `materials/index.vue` 的页标题也是「题库」，位置感模糊。
3. **学科上下文双源**：Sidebar 顶部的 `SubjectSelector` 是全局学科上下文，但 [questions/index.vue](../../frontend/app/pages/questions/index.vue) 与 [knowledge-points/index.vue](../../frontend/app/pages/knowledge-points/index.vue) 又各自用 `Tabs` 按学科切换，用户无法判断“当前在哪个学科”由谁决定。
4. **组卷空间导航重复**：Sidebar 已有「共享空间 / 个人空间」两个入口，[compositions/[scope]/index.vue](../../frontend/app/pages/compositions/[scope]/index.vue) 页内又渲染同义的 scope `Tabs`。
5. **设置分散且不可读**：个人偏好（我的 AI、MCP）与系统配置混在 [settings.vue](../../frontend/app/pages/settings.vue)；用户、学科、操作日志散落在 Sidebar；个人资料/改密码又是用户菜单里的 Dialog；「通用」设置直接以原始 key（如 `AI_EXTRACT_PROMPT`）作为卡片标题。操作日志入口以 `user.id === 1` 硬编码判断可见性。
6. **页头位置感弱**：[PageHeader.vue](../../frontend/app/components/PageHeader.vue) 仅渲染了孤立标题，深层页面（组卷编辑、导入审阅详情）缺少层级面包屑与统一工具栏语义；[knowledge-points/index.vue](../../frontend/app/pages/knowledge-points/index.vue) 传入的 `description` 未被组件声明而被丢弃。
7. **视觉实现不一致**：提示条硬编码 `amber-*` 等颜色而非语义 Token；加载态并存手写 `animate-spin` div、`Loader2`、`Spinner` 三种写法；工具栏按钮尺寸（`size="sm"` 与默认）与排列顺序各页不一。
8. **误操作不可恢复**：题目批量删除使用浏览器原生 `confirm()` 二次确认，删除后没有撤销入口；而后端题目（`crud_question.restore`）、材料题、组卷已支持软删除与恢复接口，前端未利用。
9. **数据去向不透明**：导入识别与 AI 助手会把题目内容、上传文件发送给所配置的 AI 服务商，MCP 密钥继承持有人全部权限，局域网共享会向同网段暴露服务；界面上缺少对这些数据流向与授权范围的说明。
10. **调试页进入产物**：[test.vue](../../frontend/app/pages/test.vue)（组卷画布 Spike 演示）会随正式构建发布。

### 3.2 重构后的三层 IA 模型

| 层级 | 职责 | 承载内容 | 交互形式 |
| :--- | :--- | :--- | :--- |
| **L1：上下文（Context）** | 定义当前工作范围 | 学科切换器（`SubjectSelector`） | Sidebar 顶部固定 Picker；**全站唯一的学科来源**，页面内不得再提供学科 Tabs |
| **L2：核心工作区（Primary Nav）** | 高频业务流转 | 1. **概览**（`/`）<br>2. **资源库**：单题（`/questions`）、材料题（`/materials`）、媒体库（`/media`）<br>3. **导入队列**（`/imports`，保留待审核角标）<br>4. **组卷空间**：共享空间（`/compositions/shared`）、个人空间（`/compositions/personal`）<br>5. **学科大纲**：知识点（`/knowledge-points`）、标签（`/tags`） | Sidebar 主体分组（圆角胶囊选中态）；**每个目的地只在 Sidebar 出现一次**，页内不再重复其兄弟入口 |
| **L3：系统与偏好（Preferences）** | 低频管理与全局设置 | **个人**：账户（资料 / 密码）、外观与语言、我的 AI、MCP 访问<br>**学科**：学科管理、成员（管理员或学科负责人可见）<br>**系统**：通用、全局 AI、Prompt 模板、注册策略、用户管理、操作日志、局域网共享、更新与关于（超管可见） | 统一收拢进设置中心（`⌘,` / 齿轮入口），Sidebar Footer 仅保留用户入口、设置入口与局域网共享状态 |

### 3.3 导航与路由收敛要点

- **单题与材料题**：二者是不同实体类型，均作为 Sidebar「资源库」分组下的独立目的地，**删除** [QuestionBankNav.vue](../../frontend/app/components/QuestionBankNav.vue)，不再用页内横条或分段控制器重复表达；`/materials` 页标题改为「材料题」。
- **学科上下文统一**：删除题库页、知识点页内按学科切换的 `Tabs`，统一读取 `useSubjectContext()` 的当前学科；从导入任务跳转到题库时若需切换学科，应调用全局切换并提示，而不是改写页内 Tab。
- **组卷 scope 去重**：删除 [compositions/[scope]/index.vue](../../frontend/app/pages/compositions/[scope]/index.vue) 内的 scope `Tabs`，scope 只由 Sidebar 决定；原 Tab 旁的 scope 说明改为工具栏副标题。
- **导入路由保持现状**：[imports.vue](../../frontend/app/pages/imports.vue) 是主从布局父路由（内含 `<NuxtPage />`），`imports/index.vue` 与 `imports/[id].vue` 是其子路由，并非冗余；`/import/smart` 仅为指向 `/imports?new=1` 的兼容重定向，予以保留。
- **设置中心路由**：改为嵌套路由 `/settings/:section`；`/users`、`/subjects`、`/activity-logs`、`/about` 保留为重定向到对应设置分区，保证书签与外部链接可用。
- **权限而非身份硬编码**：操作日志等入口的可见性改用 `usePermissions()` 判定，移除 `user.id === 1`。
- **调试页**：[test.vue](../../frontend/app/pages/test.vue) 迁出 `pages/` 或仅在开发环境注册路由，不进入正式产物。

### 3.4 页面模板（Page Archetypes）

全站页面必须归入以下四种模板之一，新页面按模板搭建，避免各页自造布局：

| 模板 | 结构 | 适用页面 |
| :--- | :--- | :--- |
| **A. 集合页（Collection）** | Toolbar（标题 / 搜索 / 筛选 / 主操作 / 更多）→ Filter Chips → 列表或网格 → 选中后底部浮出批量操作条 → 可选右侧 Inspector | 单题、材料题、媒体库、用户、操作日志 |
| **B. 主从分栏（Split View）** | 与 Sidebar 合起来即「侧边栏 / 列表 / 详情」三栏：窄列表或树 + 宽详情；紧凑宽度下退化为逐层推入（Push）导航 | 导入队列（现有实现即参考样板）、组卷文件夹（列表 + 试卷预览）、知识点、标签；设置中心为「分类 / 内容」两栏 |
| **C. 文档编辑（Document）** | 全宽画布，进入时自动折叠 Sidebar；Toolbar 含返回、可编辑标题、保存状态与主操作；配置收进 Inspector，历史类内容用 Sheet | 组卷编辑器、材料题编辑 |
| **D. 专注流程（Focus）** | `empty` 布局，居中单任务，无全局导航 | 登录、注册、初始化、引导 |

**三栏（侧边栏 / 列表 / 详情）不作为全站统一外壳，只用于“逐条处理”的页面。** 判断依据：

- **列表项能否压缩为“标题 + 摘要”**：导入任务、试卷、知识点节点都有清晰的名称，可以放进约 300px 的列表栏；题目不行——[QuestionListItem.vue](../../frontend/app/components/QuestionListItem.vue) 直接渲染完整题干与选项（富文本、公式、图片），教师靠阅读题干挑题，压进窄列表会截断题干、挤压公式。
- **任务是“逐条处理”还是“扫描比较”**：审阅导入任务、查看某份试卷是逐条处理，适合三栏；挑题、比较、多选加入题篮需要同时看到多道题，适合宽列表（模板 A），详情退到右侧检查器（类似 Finder / 照片的“内容 + 检查器”，而不是邮件的“列表 + 正文”）。
- **宽度预算**：教师常用的 Windows 笔记本 1920×1080 + 150% 缩放，网页可用宽度只有 1280 CSS px；而“侧栏 240 + 列表 340 + 详情 ≥ 640（富文本可读下限）+ 检查器/AI 320”合计 1540px，无法容纳。

题库可在工具栏分段控制器中提供「列表 / 网格 / 预览」三种呈现，其中「预览」即三栏（窄列表 + 题目详情），适合逐题审校；默认仍为宽列表。这与“分段控制器只切换同一内容的呈现方式”的规则一致。

---

## 4. 空间与多栏布局体系

将 [default.vue](../../frontend/app/layouts/default.vue) 演进为桌面级多栏外壳：Sidebar + 主内容区 + 可选右侧栏。主内容区内部按 3.4 的页面模板组织（模板 B 会在主内容区内再分出列表栏，构成三栏）：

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
  - **左侧**：Sidebar 显示/隐藏按钮（见 4.2）+ 真实层级面包屑（支持点击返回上级，如 `共享空间 > 高一期中 > 数学试卷`）或视图分段控制器（仅用于同一内容的不同呈现方式，如列表/网格，不得用于在不同目的地之间导航）。
  - **右侧**：全局命令触发器（`⌘K` 提示） + 当前页面核心动作按钮（最多 1 个主色 Prominent CTA） + Inspector / AI 面板切换按钮。

### 4.2 侧边栏显示/隐藏按钮

按钮固定在**统一工具栏最左侧**，且 Sidebar 展开、折叠为图标栏或完全隐藏时，**按钮的屏幕位置都保持不变**。理由：
- 平台惯例：macOS 访达、邮件、备忘录、Xcode 把侧栏按钮放在工具栏最前端（红绿灯按钮右侧）；Windows 的 Outlook、资源管理器、VS Code 也在左上角。两个平台的用户都会先在这里找。
- 空间稳定：按钮若放在 Sidebar 内部，侧栏收起时会随之移位或消失；固定在工具栏起始端则始终可预期。
- 控制对称：左上角控制左侧栏，右上角控制右侧栏（Inspector / AI），每个开关都在它所控制的面板同一侧。

| 情境 | 位置与行为 |
| :--- | :--- |
| Windows / Web | 统一工具栏最左侧，位于面包屑或标题之前 |
| macOS 隐藏标题栏（见 6.4） | 红绿灯按钮右侧（约 x = 78px）；位于窗口拖拽区内，但按钮本身可点击 |
| Sidebar 折叠为图标栏 | 按钮留在原位，不移入图标栏 |
| 文档编辑页（模板 C） | 进入时 Sidebar 自动收起，按钮仍在原位，可随时展开 |
| 紧凑宽度（< 1024px） | 同一位置，改为打开 Sidebar 抽屉（`Sheet`） |

- 删除现有 [AppSidebar.vue](../../frontend/app/components/AppSidebar.vue) 底部的折叠按钮（它离所控制的区域最远，且与用户菜单挤在一起）。
- `SidebarRail`（侧栏边缘的点击/拖拽区域）与快捷键（见 6.5）仅作辅助，不能替代按钮；按钮 Tooltip 中注明快捷键。
- 按钮图标随状态切换（`PanelLeftOpen` / `PanelLeftClose`），并带 `aria-label` 与 `aria-expanded`。

### 4.3 按宽度逐级收起

| 可用宽度（CSS px） | 行为 |
| :--- | :--- |
| ≥ 1440 | 全部展开：Sidebar + 主内容（含模板 B 的列表栏）+ 右侧栏 |
| 1280 – 1440 | 打开 Inspector 或 AI 面板时，Sidebar 自动折叠为图标栏（用户手动展开的状态优先） |
| 1024 – 1280 | 模板 B 页面在图标栏之外只保留「列表 + 详情」；右侧栏以浮层覆盖详情区，而不是再挤出一栏 |
| < 1024 | Sidebar、Inspector、AI 面板均为 `Sheet`；主从分栏退化为逐层推入 |

- **右侧最多一栏**：Inspector 与 AI 面板互斥；在模板 B 页面中，右侧栏打开时以浮层覆盖详情区，不形成第四栏。
- 自动折叠不改写用户的偏好：宽度恢复后回到用户上次选择的状态。

### 4.4 上下文感知右侧栏（Inspector + AI）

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
  - 左侧：带图标与分组标题的导航列表（分 `个人`、`学科`、`系统` 三组，与 3.2 节 L3 一致，按权限动态显隐）。
  - 右侧：固定阅读宽度（560px，居中）的 **Inset Grouped List（内嵌圆角分组卡片）**，每行严格保持“左侧标题与说明 + 右侧 Switch / Select / Action”对齐。
  - 侧栏与内容区标题栏同高（52px）：侧栏标题栏放侧栏按钮（见 4.2）与“设置”标题，下方为紧凑搜索框。
  - 分组规则：分组标题（12px，弱化色）在卡片外上方，说明文字在卡片外下方；**彼此无关的设置各自成卡**，不强行合并到一个大分组；分组标题右侧可放文字操作（如“＋ 新建”）。
  - 行内状态用“圆点 + 文字 + 箭头”（如“● 使用中 ›”）；由环境变量或管理员锁定的设置显示“🔒 环境变量”并禁用开关，在说明中写明修改方式（责任感：让用户知道为什么不能改）。

---

## 6. 视觉与交互规范

### 6.1 表面、材质与色彩

在 [tailwind.css](../../frontend/app/assets/css/tailwind.css) 中优化以下基础 Token：
- **表面四级**（对应 shadcn Token）：

  | 级别 | Token | 浅色 | 深色 | 用途 |
  | :--- | :--- | :--- | :--- | :--- |
  | 基底 | `--background` | `#FFFFFF` | `#1C1C1E` | 窗口正文区 |
  | 弱化 | `--muted` | `#F5F5F7` | `#232325` | 侧栏、输入框底、分组背景 |
  | 抬升 | `--secondary` / `--card` / `--popover` | `#F2F2F4`（卡片与浮层为 `#FFFFFF`） | `#2C2C2E` | 次要按钮、深色模式下的卡片与浮层 |
  | 强调 | `--accent` | `#E8E8ED` | `#3A3A3C` | 悬停、按下底色（`#3A3A3C` 上不放辅助文字，对比度 3.95） |
- **边框三级**：`--border-muted`（浅 `black/5%`、深 `white/5%`）用于列表与分组内分隔线；`--border`（8%）用于卡片描边与面板分界；`--border-accented`（14%，同 `--input`）用于输入框与需要强调的边界。
- **颜色只表达含义，不做装饰**：界面中除品牌色外只出现中性色与语义色；用户自定义的颜色（如标签 `tag.color`）只出现在小圆点与图标上，文字保持中性色，不使用大面积彩色徽章。
- **分隔线优先于卡片**：列表与设置项用 1px `--border-muted` 分隔线区分，卡片只用于真正独立的内容块，不层层套框。
- **阴影只用于浮层**：Popover、DropdownMenu、Dialog、浮动操作条使用柔和阴影；列表、卡片、面板不使用阴影。
- **半透明材质**：Toolbar、Popover、DropdownMenu、悬浮批量条统一使用 `backdrop-blur-xl` + 半透明背景色 + `border-border/60` 细边框。
- **Sidebar 选中态**：移除当前 `border-l-2` 左侧竖条，改为圆角矩形填充：**不透明浅色品牌底** `--selection`（浅色 `color-mix(in oklab, var(--tint) 13%, #fff)`、深色 `color-mix(in oklab, var(--tint) 20%, #1C1C1E)`）+ `--tint-soft-foreground` 文字 + `font-medium`。不用半透明 `--tint-soft`（叠在灰色侧栏上会发灰），也不用深色实心主色块（大面积深色显得沉重、老旧）。实测文字对比度：浅色 ≥ 6.06、深色 ≥ 6.79。
- **实心主色只用于小面积控件**：主按钮、开关、复选框、计数徽标；导航选中、列表选中、筛选标记等大面积状态一律使用浅色品牌底。
- **圆角体系**：依据 HIG [Buttons](https://developer.apple.com/design/human-interface-guidelines/buttons)——“prefer circular or capsule-shape buttons… The more rounded a button's shape, the easier it is for people to look steadily at it”；横排按钮用胶囊、竖排按钮用圆角矩形。shadcn 默认的 `rounded-md`（8px，32px 高按钮上仅为高度的 1/4）偏方，按下表替换：

  | 元素 | 形状 |
  | :--- | :--- |
  | 单独或横排的文字按钮（工具栏主操作、对话框/确认框底部按钮、空状态按钮） | 胶囊 `rounded-full` |
  | 纯图标按钮（工具栏图标、侧栏按钮、关闭按钮） | 圆形 `rounded-full` |
  | 分段控制器（外框与选中块）、搜索框、筛选标记、徽标、浮动操作条 | 胶囊 |
  | 竖排按钮、整行宽度按钮、菜单项、侧栏导航项、列表选中项 | 圆角矩形 8px（加 `.hig-rect` / 不使用胶囊） |
  | 输入框、多行文本框、下拉选择框 | 圆角矩形 8px |
  | 卡片、分组列表 / 弹层、对话框、Sheet | 12px / 16px |

  嵌套元素保持**同心圆角**：内层圆角 = 外层圆角 − 内边距（例如 16px 圆角、16px 内边距的对话框里，卡片圆角不得大于外框）；胶囊容器内的选中块同为胶囊。落地方式：修改 `ui/button` 的 `buttonVariants` 基础类为 `rounded-full`，为竖排/整行场景提供 `shape: 'rect'` 变体；`AlertDialogAction` / `AlertDialogCancel` 复用 `buttonVariants`，自动生效。
- **侧栏导航**：行高 32px、项间距 2px（选中与悬停底色互不相连）、文字 14px、图标与文字间距 10px、选中项圆角 8px；分组间距 20px，分组标题 12px 半粗弱化色。主应用侧栏图标为 18px 线性图标（描边 1.75）配品牌着色；设置侧栏使用 **22px 圆角方形彩色图标底块**（圆角 6px，约 27%，与侧栏选中项 8px 圆角同心；白色 13px 图标，描边 2.2）。沿用 macOS 系统设置与 iOS 设置的惯例，且与 App 图标同属圆角方形；不用圆形，以免与圆形的纯图标按钮、头像、状态图形混淆，底块颜色使用系统色（蓝、绿、靛、红、紫、橙、青、灰、粉），仅作装饰配合文字标签，不用于文字。

- **状态组件统一**：加载态只用 `Spinner`（行内）或 `Skeleton`（占位），空状态只用 `Empty` 并附带可执行操作；移除手写 `animate-spin` div。

### 6.2 品牌色与语义色

**决策：品牌主色由 `#2F7A6B` 调整为清透 `#007C84`，并建立完整色阶与语义色体系，纳入 Phase 1。**

现状问题（已实测，WCAG 2.1 相对亮度公式）：
- 现行 `#2F7A6B`（HSL 168°）偏绿，与成功色 `#248a3d` 色相差小，「已加入」与「已保存」难以区分；
- 深色模式下主色文字对比度仅 3.54:1；浅底胶囊上的主色小字约 4.36:1；现行候选成功色 `#248a3d` 对白底 4.40:1，均未达 4.5；
- 没有色阶，悬停、浅底等状态靠 `/10`、`/90` 透明度临时推导，在半透明材质上发灰。

调整后（OKLCH 色相 200°）越过绿/青分界，落在成功绿与信息蓝之间；仍是青绿色系，延续品牌识别。选型过程：Gemini 先提出同色相微调的霁青 `#1B7076`（色度与原色相当）；预览中发现霁青在小面积控件上偏灰、显得“老旧”，而按 Apple 的做法强调色只用于按钮、开关、角标等小面积控件，小面积更需要饱和度来表达“可交互/已激活”，因此在同一色相上把饱和度提升到 sRGB 色域边界，得到清透 `#007C84`，目标情绪由“沉稳”转向“清新、轻松”。霁青与“无主色”方案仍保留在预览页供对照。

清透的对比度余量比霁青小（白字 4.98、侧栏灰底上文字 4.57），因此两条约束必须遵守：小号文字不直接使用 `--tint`，浅底与选中态文字一律用 `--tint-soft-foreground`；主按钮悬停/按下只加深、不提亮。

**品牌色阶（清透，OKLCH 色相 200°，色度呈钟形，全部位于 sRGB 色域内）**

| 50 | 100 | 200 | 300 | 400 | 500 | **600（基准）** | 700 | 800 | 900 | 950 |
| :-- | :-- | :-- | :-- | :-- | :-- | :-- | :-- | :-- | :-- | :-- |
| `#EAFBFC` | `#D3F4F6` | `#A8E8EC` | `#6ED4D9` | `#28BAC1` | `#009BA3` | **`#007C84`** | `#00656B` | `#005257` | `#003A3D` | `#002325` |

**角色 Token**

| Token | 浅色 | 深色 | 用途 |
| :--- | :--- | :--- | :--- |
| `--primary` | `#007C84` | `#007C84` | 实心主按钮、选中的开关/复选框填充 |
| `--primary-foreground` | `#FFFFFF` | `#FFFFFF` | `--primary` 上的文字与图标 |
| `--primary-hover` / `--primary-active` | `#00656B` / `#005257` | `#007177` / `#00656B` | 悬停/按下实色阶梯，取代 `hover:bg-primary/90` |
| `--tint` | `#007C84` | `#44D6D6` | 品牌着色文字、链接、线性图标、进度条 |
| `--tint-soft` / `--tint-soft-foreground` | `rgb(0 124 132 / .10)` / `#006166` | `rgb(68 214 214 / .16)` / `#85E4E3` | 侧栏选中项、筛选标记、徽标浅底及其文字 |
| `--ring` | `rgb(0 124 132 / .72)` | `rgb(68 214 214 / .60)` | 焦点环；组件侧使用 `ring-ring`，不得再叠加 `/50` |

**语义色**（每组含主色、`-soft` 浅底、`-soft-foreground` 浅底文字）

| 语义 | 浅色主色 | 浅色浅底文字 | 深色主色 | 深色浅底文字 |
| :--- | :--- | :--- | :--- | :--- |
| success（叶绿） | `#18742A` | `#135D21` | `#34D058` | `#6BE084` |
| warning（琥珀） | `#9E4700` | `#7D3700` | `#FFB340` | `#FFC870` |
| info（钴蓝） | `#185ADB` | `#1246AD` | `#66A8FF` | `#91C0FF` |
| destructive（绯红） | `#C61724` | `#9E111C` | `#FF6B63` | `#FF948E` |

关键对比度（实算）：白字/主按钮 浅深均 4.98，悬停 6.83（深色 5.79）；`--tint`/白底 4.98，/侧栏 `#F5F5F7` 4.57；深色 `--tint` `#44D6D6`/窗口 `#1C1C1E` 9.59、/分组 `#2C2C2E` 7.85；浅底与选中态文字 `#006166` ≥ 5.83（深色 `#85E4E3` ≥ 6.03）；侧栏选中 `--selection` 上文字 浅 6.06、深 7.43；深色主按钮边界对窗口 `#1C1C1E` 3.42、对分组 `#2C2C2E` 2.80——按 WCAG 1.4.11，按钮由文字标签识别、开关由滑块位置表达状态，不依赖填充边界，因此可接受，但分组/浮层上的主色控件不得只靠填充色表达状态；四组语义色在白底与深色底上的主色、浅底文字均 ≥ 4.5。色阶中 500 `#009BA3` 及更浅的阶不得配白字（3.38）。

**强调色的使用范围（参照 Apple 的做法）**

依据 HIG [Color › App accent colors](https://developer.apple.com/design/human-interface-guidelines/color) 与 [Branding](https://developer.apple.com/design/human-interface-guidelines/branding)：macOS 应用强调色只作用于按钮、选中高亮与侧栏图标，且用户在系统设置中选择非“多彩”强调色时会被覆盖；HIG 要求“judiciously”使用强调色，主要用于主要操作与状态指示，并把品牌表达移入内容层、让品牌始终让位于内容；内容色彩丰富时工具栏宜用单色外观。Apple 自家应用（备忘录、音乐等）的品牌色同样只出现在选中、按钮与图标上，界面框架保持中性；访达、Xcode 等专业工具基本只用系统强调色。据此：

| 位置 | 用色 |
| :--- | :--- |
| 界面框架：窗口背景、工具栏、侧栏底色、卡片、分隔线 | 中性色（见 6.1 表面四级、边框三级） |
| 主按钮、开关、复选框、单选、焦点环、未读/待审核角标、链接、侧栏图标 | 品牌强调色（`--primary` / `--tint`） |
| 侧栏选中项、列表选中项、筛选标记 | 浅色品牌高亮（`--selection` / `--tint-soft`），不用大面积实心主色 |
| 空状态插画、情绪时刻、首页问候、AI 伙伴 | 品牌色进入内容层，可更饱满 |
| 状态 | 只用语义色，不借用品牌色 |

推论：强调色只覆盖小面积控件，主色取值（7.3）的影响面因此可控；同一颜色不得同时表达“可交互”和“非交互文字”（HIG：Avoid using the same color to mean different things）。

**使用规则**
- 凡配白字的实心底一律用 `bg-primary text-primary-foreground`；`--tint` 只用于文字、图标、细线和进度条（深色模式下 `--tint` 为浅青，配白字仅 2.07:1）。
- 浅底上的文字用对应的 `-soft-foreground`，不直接用主色。
- 状态用“图形 + 颜色”双重编码，保证色觉障碍用户仅凭形状可辨（同形状的彩色圆点不算双重编码）：

  | 状态类别 | 图形 | 颜色 | 适用 |
  | :--- | :--- | :--- | :--- |
  | 待处理 | ○ 虚线空心圆 | 中性灰 | 排队中的导入、未审核题目、草稿试卷 |
  | 进行中 | ◐ 半填充圆 | info | 识别中、审核中 |
  | 已完成 | ● 实心圆 + 对勾 | success | 已入库、已审核、已定稿 |
  | 需要关注 | ▲ 三角 + 感叹号 | warning | 暂停、疑似重复、即将过期 |
  | 失败 | ⯃ 八边形 + 叉 | destructive | 识别失败、无法读取 |
- **难度信号格**：题目难度（`questions.difficulty`，1–5）用 1–5 格递增信号格表示，最高级用 warning 色；不用纯数字或星星。
- 语义色在 `@theme` 中暴露为 Tailwind 颜色，全站替换硬编码的 `amber-*`、`emerald-*` 等状态色（如 [default.vue](../../frontend/app/layouts/default.vue) 的无学科提示、导入暂停提示）。

**改动清单**（无需手绘位图）
- `frontend/app/assets/css/tailwind.css`：色阶、角色 Token、语义色；`ui/button` 等原语改用实色悬停与 `ring-ring`，`link` 变体改用 `--tint`。
- `frontend/public/logo.svg`：`#2F7A6B` → `#007C84`；`docs/public/logo.svg` 仍为旧版 `#3B82F6`，一并统一。
- `backend/app/branding.py`：`_STABLE = (47, 122, 107)` → `(0, 124, 132)`；托盘、`.ico`、`.icns`、启动图均由此常量生成。预览渠道的琥珀色 `_PREVIEW` 不变。
- `frontend/app/spa-loading-template.html`：HIG Branding 明确“Avoid using a launch screen as a branding opportunity”——加载页存在时间太短，不承载品牌表达。改为与应用背景一致的中性底色（浅色 `#FFFFFF` / 深色 `#1C1C1E`，跟随系统配色）+ 居中 logo 与轻量加载指示，移除整屏深色品牌光晕；品牌表达移到首次使用的欢迎/引导页（`onboarding`）与情绪时刻。
- [about.vue](../../frontend/app/pages/about.vue)：悬停阴影中的硬编码 `rgb(47,122,107,…)` 改为 Token。
- 风险：老用户的系统图标缓存可能短暂显示旧色，色相变化小，影响可忽略。

候选值已应用于设计系统预览（`frontend/design-preview/hig.css`，“基础”页含色阶与新旧对比；顶部可切换“清透 / 霁青 / 无主色”对照）。

### 6.3 排版与数字

- **系统字体栈**：`-apple-system, BlinkMacSystemFont, "SF Pro Text", "PingFang SC", "Segoe UI", "Microsoft YaHei UI", "Noto Sans CJK SC", sans-serif`，使每个平台都使用其原生界面字体（macOS：苹方；Windows：微软雅黑 UI；Linux：Noto Sans CJK）。通过 `@theme` 定义为 `--font-sans` / `--font-mono`（等宽：`"SF Mono", ui-monospace, Menlo, Consolas, monospace`），并同时开启 `-webkit-font-smoothing: antialiased` 与 `-moz-osx-font-smoothing: grayscale`。
- **等宽数字**：所有题号、分值、统计计数、页码统一附加 `tabular-nums` 类，确保对齐稳定、数字变化不抖动。
- **字号阶梯**：正文 14px / 行高 1.55。舒展感来自**行高与留白**，而不是放大或缩小字号——此前 14px 配约 1.43 行高显得拥挤。macOS 原生正文为 13pt，但那是针对 Retina 屏与苹方/SF 字体；本项目大量用户在 Windows 笔记本（125–150% 缩放）上以微软雅黑阅读，13px 中文偏小，故按“灵活”原则取 14px。中文最小字号 11px：

  | 样式 | 字号 / 行高 / 字重 | 用途 |
  | :--- | :--- | :--- |
  | Large Title | 26 / 1.25 / 700 | 集合页标题、设置页标题 |
  | Title | 20 / 1.3 / 600 | 分区、对话框标题 |
  | Headline | 15 / 1.4 / 600 | 工具栏标题、卡片与列表项标题 |
  | Body | 14 / 1.55 / 400 | 界面正文、控件、侧栏导航 |
  | Callout | 13 / 1.45 / 400 | 工具栏次要文字、说明 |
  | Footnote | 12 / 1.4 / 400 | 元信息、时间、分组标题与说明 |
  | Caption | 11 / 1.3 / 500 | 角标、徽标 |

  禁止页面内出现阶梯外的字号；单个页面常用的不超过 4 级。字号样式在 `tailwind.css` 中用 Tailwind v4 的 `@utility`（如 `text-large-title`、`text-headline`、`text-footnote`）定义，以便与 `md:`、`dark:` 等变体组合，而不是写成普通 CSS 类。
- **两种正文**：界面正文 14 / 1.55，用于控件与短文本；**阅读正文 15 / 1.6**，用于题干、选项、解析、摘录等含公式与上下标的长文本，给 KaTeX 分式与上下标留出空间。
- **等宽字体仅用于编号**：题目 ID、导入批次号、版本号使用 `"SF Mono", ui-monospace, Menlo, Consolas, monospace` 并配合 `tabular-nums`；正文与数值统计不用等宽字体。
- **图标**：统一 `@lucide/vue`，仅使用 16 / 20 两档尺寸。

### 6.4 无障碍、动效与适配

- 状态不只依赖颜色：见 6.2 的图形编码规则。
- 尊重 `prefers-reduced-motion`：将 `animation-duration` / `transition-duration` 设为 `0.01ms`（而非 `animation: none`），使 `animationend` / `transitionend` 仍会触发，避免依赖这些事件卸载的弹层（reka-ui Presence、Vue `<Transition>`）卡住；庆祝类装饰动画直接隐藏；与 `prefers-contrast: more`（加深边框、去除半透明材质）。
- **动效**：统一 200–300ms、`ease-out`（`cubic-bezier(0.22, 1, 0.36, 1)`），Token 为 `--duration-fast` 200ms / `--duration-base` 250ms / `--duration-slow` 300ms。详情与检查器自右侧推入；`Sheet` 从其停靠的一侧滑入，对话框淡入并轻微缩放（桌面端不采用 iOS 式自底部弹出）；动效只用于说明空间关系与状态变化，不做装饰。
- 所有纯图标按钮必须同时具备 `aria-label` 与 Tooltip；焦点环清晰可见；桌面端最小可点击区域 28px。
- 紧凑宽度：按 4.3 的断点逐级收起；< 1024px 时 Sidebar、Inspector、AI 面板均退化为 `Sheet`，主从分栏退化为逐层推入。
- macOS 桌面端（可选，需先验证 `pywebview` 能力）：隐藏标题栏，Sidebar 延伸至顶部并为红绿灯按钮留出安全区，Toolbar 作为窗口拖拽区域；侧栏按钮紧邻红绿灯（见 4.2）。

### 6.5 模态与快捷键体系

- **Modality 分级**：
  - 破坏性确认 / 冲突覆盖 → 紧凑型 `AlertDialog`。
  - 短小、自包含的创建任务（如新建导入、新建文件夹、新建标签） → 居中 `Dialog`（统一顶部标题 + 底部右侧主按钮规范）。
  - **题目编辑**：属性类快速修改（题型、难度、知识点、标签、来源、状态）在右侧 Inspector 内就地完成；题干/答案/解析等富文本完整编辑进入独立页面 `/questions/[id]`（模板 C），不再以 Dialog 承载大型编辑器。迁移期间 `QuestionEditDialog` 可作为兜底保留，但不再新增调用方。
  - 辅助属性、历史时间线 → 非阻塞 `Inspector` 或侧滑 `Sheet`。
  - 禁止在 Dialog 内再次打开 Dialog（AlertDialog 确认除外）。
- **平台对等**：快捷键按平台惯例分别设计并在 Windows 与 macOS 上各自验证，不得只把 `⌘` 机械替换为 `Ctrl`；界面中的快捷键提示按当前平台显示（`⌘K` / `Ctrl+K`）。
- **全局快捷键（基于已有 `ui/command`）**：
  - `⌘K` / `Ctrl+K`：呼出全局命令面板（快速跳转页面、切换学科、新建题目/组卷、切换深浅色）。
  - `⌘,` / `Ctrl+,`：打开设置中心。
  - `⌃⌘S`（macOS）：折叠/展开左侧导航栏（对齐 macOS 显示/隐藏边栏的惯例）。Windows / Linux 下的组合待定：`Ctrl+Shift+S` 与 Firefox 截图、多数编辑器的「另存为」冲突，需另选（见 7.3）。**不得使用 `⌘B`**：Tiptap 富文本编辑器中 `Mod-b` 为加粗，而 [SidebarProvider.vue](../../frontend/app/components/ui/sidebar/SidebarProvider.vue) 当前在 window 上监听 `⌘B`/`Ctrl+B`（`SIDEBAR_KEYBOARD_SHORTCUT = "b"`），在编辑器内按下会同时加粗并折叠侧栏，需一并修正。
  - `⌘F` / `Ctrl+F`：聚焦当前页搜索框；`⌘N` / `Ctrl+N`：当前上下文的「新建」；`⌥⌘I` / `Ctrl+Alt+I`：切换 Inspector；`⌘J` / `Ctrl+J`：切换 AI 助手。
  - 快捷键在可编辑区域（Tiptap、MathLive、输入框）获得焦点时，必须先让位于编辑器自身的同名绑定。

### 6.6 反馈、撤销与恢复（熟悉感 · 能动性）

- **反馈分级**：
  - 行内状态（保存中 / 已保存 / 保存失败）→ 工具栏微字或控件旁提示，不弹窗。
  - 操作结果（已删除 N 题、已加入组卷）→ `vue-sonner` Toast，**可撤销的操作在 Toast 中提供「撤销」按钮**，并附带「前往查看」等后续动作。
  - 长任务（导入识别、批量操作、导出）→ 显示进度与当前步骤，离开页面后仍可在侧栏角标或导入队列中看到状态，完成时通知。
  - AI 调用 → 明确区分「生成中」「已完成」「失败（原因 + 重试）」，失败原因复用 `ai_errors` 的分类，告诉用户是暂时性故障、配置问题还是文档问题。
- **撤销优先于确认**：对已支持软删除的实体（题目、材料题、组卷），删除改为「立即执行 + Toast 撤销」，不再先弹确认框；只有不可恢复的操作（物理删除、覆盖他人修改、删除学科等）才使用 `AlertDialog` 确认，且确认按钮文案写明后果（如「永久删除 12 道题」）。
- **禁止浏览器原生对话框**：移除 `confirm()` / `alert()`，统一使用 `AlertDialog` 与 Toast。
- **编辑可回退**：富文本与组卷画布保持编辑器内撤销/重做；组卷版本（`CompositionVersionsSheet`）作为更长周期的恢复手段，在 Toolbar 中可见。
- **引导可退出**：初始化与引导流程（`setup`、`onboarding`）的每一步都应说明目的，非必需步骤可跳过并可在设置中稍后完成。

### 6.7 信任与数据透明（责任感）

- **AI 数据流向**：在新建导入、AI 助手首次使用以及 AI 服务商配置处，说明「哪些内容会被发送给哪个服务商」；当前任务使用的服务商与模型在导入详情和 AI 面板中可见。
- **MCP 密钥**：创建密钥时明确说明密钥继承持有人的全部权限、仅用于 MCP；列表中显示创建时间与最近使用时间，支持一键吊销。
- **局域网共享**：开启前说明共享范围（同一网络内可访问的地址）；开启期间在侧栏底部持续显示状态，可随时关闭。
- **权限可理解**：因权限不足而不可用的操作，应说明原因（如「仅学科负责人可编辑」），而不是静默隐藏或报错。
- **敏感信息**：密钥类设置默认遮蔽，仅在用户主动查看时显示；不在日志、Toast 或错误信息中回显完整密钥。

### 6.8 情境保留（灵活）

- **返回不丢状态**：从题目详情、组卷编辑等深层页面返回列表时，保留筛选条件、排序、分页、滚动位置与选中项（利用页面 keepalive，并把筛选条件同步到 URL query，以便刷新与分享后仍可还原）。
- **切换学科**：切换后当前页面保持同一目的地（如仍在「题目」），筛选条件中与学科无关的部分保留，学科相关的部分（知识点、标签）清空并提示。
- **跨端一致**：紧凑宽度与桌面宽度之间切换时，内容与控件位置保持可预测，过渡使用自然动画（遵守 `prefers-reduced-motion`）。
- **未保存修改**：离开含未保存修改的页面时给出提示；组卷画布优先自动保存。

---

## 7. 渐进式实施路线图与约束

### 7.1 实施阶段

每个 Phase 均需满足下列验收标准方可合入；此外，Phase 1–5 完成后都需请至少 2 位真实教师用户按 1.1 的核心任务链路走查一遍，并记录问题回流到下一阶段（匠心：在真实环境中测试）；走查时同时记录用户在各节点的感受（愉悦感），作为情绪价值是否达成的依据。

0. **Phase 0 — 原型与验证**
   - 用可点击原型（可直接在 `frontend` 中以功能开关实现低保真壳层，或使用设计工具）验证新的侧栏分组、首页内容、题目检查器与设置中心结构。
   - 设计系统预览已就绪：`frontend/design-preview/`（候选 Token 见 `hig.css`，仅在预览页生效），`pnpm dev` 后访问 `/design`（基础）、`/design/components`、`/design/app`（应用框架）、`/design/moments`（情绪时刻）、`/design/settings`。路由仅在开发模式注册，不进入正式构建；评审确定后再将 Token 迁入 `app/assets/css/tailwind.css` 并删除该目录及 `tailwind.css` 中对应的 `@source`。
   - 观察 3–5 位教师完成「导入一份试卷 → 审核入库 → 组一份卷 → 导出」，记录卡点与用时。
   - 在 1280、1440、1920 三种可用宽度下分别走查，验证 4.3 的收起规则，以及题库「宽列表」与「预览（三栏）」两种呈现的取舍。
   - **验收**：确定 7.3 中的待决事项；核心链路各步骤不存在找不到入口的情况。
1. **Phase 1 — 设计 Token 与壳层（Shell）升级**
   - 落地 6.2 品牌色与语义色：Token、色阶与语义色写入 tailwind.css；同步更新 logo、`branding.py`、启动加载页与 about.vue 硬编码色。
   - 调整 [tailwind.css](../../frontend/app/assets/css/tailwind.css) 材质、圆角与字体变量：表面四级与边框三级 Token、`@theme` 字体、`@utility` 字号样式；可点击元素（含 `label[for]`、`summary`、`select`）统一 `cursor: pointer`；微调 `ui/sidebar`、`ui/tabs`（Segmented Control）、`ui/button`、`ui/switch` 基础样式。
   - 重构 [AppSidebar.vue](../../frontend/app/components/AppSidebar.vue) 信息分组与 [PageHeader.vue](../../frontend/app/components/PageHeader.vue) 为 Unified Toolbar（含真实面包屑与 `⌘K` 入口）。
   - 统一学科上下文（移除页内学科 Tabs）、移除组卷 scope Tabs 与 `QuestionBankNav`；修正侧栏快捷键冲突；`test.vue` 不进入产物。
   - 侧栏按钮移至统一工具栏最左侧并删除侧栏底部的折叠按钮（4.2）；实现 4.3 的宽度断点与右侧栏互斥规则。
   - 按 6.1 圆角体系调整 `ui/button`（默认胶囊 + `rect` 变体）、`ui/tabs`（分段控制器）、搜索框与徽标。
   - 抽出基础组件：`Inspector`、`FilterBar`（含 Filter Chips）、`SelectionBar`、`StatusGlyph`（6.2 图形状态）、`DifficultyBars`（难度信号格）。
   - **验收**：Sidebar 顶层入口由 13 个降至 9 个（不含用户菜单）；同一层级导航只有一种控件；全站无硬编码状态色与主色 RGB；6.2 列出的颜色组合在浅/深色模式下对比度均达标；状态全部使用图形编码；列表不再使用带阴影的卡片；所有页面使用新 Toolbar。
2. **Phase 2 — 设置中心与系统管理收敛**
   - 将 [settings.vue](../../frontend/app/pages/settings.vue) 改造为 macOS Inset Grouped 风格，并整合个人偏好与系统级管理入口；拆分为 `/settings/:section` 嵌套路由，旧路由重定向。
   - 「通用」设置以可读名称与说明展示，原始 key 仅作为次要信息。
   - 落地 6.7：AI 服务商数据流向说明、MCP 密钥权限说明与最近使用时间、局域网共享状态常驻提示。
   - **验收**：用户、学科、操作日志、关于均只能从设置中心进入；所有旧地址可正确重定向；可见性全部经由 `usePermissions()` 判定；每个会把数据发出本机的功能都有可见说明。
3. **Phase 3 — 题库与导入工作流重构**
   - 改造 [questions/index.vue](../../frontend/app/pages/questions/index.vue) 筛选器与底部悬浮批量操作条；题目属性编辑迁入 Inspector，新增 `/questions/[id]` 完整编辑页；材料题、媒体库、标签、知识点套用模板 A / B；优化导入审阅主从布局。
   - 落地 6.6 撤销规范（题目 / 材料题 / 组卷删除改为 Toast 撤销，移除原生 `confirm()`）与 6.8 情境保留（筛选同步 URL、返回保留滚动与选中）。
   - **验收**：在题库中完成「筛选 → 选择 → 修改属性」全流程无需打开模态（确认类除外）；误删的题目可在 Toast 中一键恢复；从详情返回列表后筛选与滚动位置不变。
4. **Phase 4 — 组卷编辑器与 Inspector 协同**
   - 将组卷编辑器分散的设置面板整合进右侧统一 Inspector，与 [ChatSidePanel.vue](../../frontend/app/components/chat/ChatSidePanel.vue) 协同切换。
   - **验收**：编辑器 Toolbar 至多 1 个主色操作；Inspector 与 AI 面板同一时刻只显示其一。
5. **Phase 5 — 键盘、无障碍与桌面打磨**
   - `⌘K` 命令面板与 6.5 节全部快捷键；无障碍与紧凑宽度适配（6.4 节）；macOS 标题栏融合（视 `pywebview` 验证结果）。
   - 实现 1.2 中的关键时刻反馈、吉祥物状态表情与“减少提示与动效”开关（空状态与错误文案的温度要求从 Phase 1 起即适用于所有改动页面）。
   - **验收**：主要流程可全键盘完成；深色模式与高对比度模式下通过对比度检查；快捷键与字体在 Windows 和 macOS 桌面端分别实机验证；1.2 列出的每个关键时刻都有专门设计的反馈。

### 7.2 工程约束检查清单

- **i18n 规范**：所有新增或调整的 UI 文案仅编辑 `frontend/i18n/locales/zh-CN.json`，并通过 `pnpm i18n:sync` → 翻译 → `pnpm i18n:apply` → `pnpm i18n:check` 闭环验证，确保 `i18n.test.ts` 通过。
- **KeepAlive 兼容**：由于页面启用了全局 `keepalive`，新封装的 Toolbar 状态、Breadcrumb、Inspector Tab 均需基于 `route` / `computed` 响应式驱动，禁止在模块作用域或普通 `const` 中缓存翻译文本或路由状态。
- **权限一致性**：系统设置与管理入口的收敛必须复用 `usePermissions()`（`isAdmin` / `isManagerSomewhere` / `can()`），不破坏现有路由守卫（[admin.ts](../../frontend/app/middleware/admin.ts)、[auth.global.ts](../../frontend/app/middleware/auth.global.ts)）。
- **验证要求**：每个 Phase 完成后需运行 `pnpm typecheck` 与 `pnpm test` 确保类型与单测无回归。

### 7.3 待决事项

| 事项 | 本文默认方案 | 备选 |
| :--- | :--- | :--- |
| 题目完整编辑的承载方式 | Inspector 快速编辑 + `/questions/[id]` 独立页 | 保留 `QuestionEditDialog` |
| 设置中心是否使用独立布局（替换主 Sidebar） | 独立布局，左上角提供返回 | 嵌入主布局内容区 |
| macOS 标题栏融合是否纳入范围 | 纳入 Phase 5，先做 `pywebview` 可行性验证 | 不做 |
| 默认首页 | 由 Phase 0 验证决定；倾向「待审核 + 最近试卷」在前、统计在后 | 保持现有统计概览 |
| Windows / Linux 折叠侧栏快捷键 | 待定（避开 `Ctrl+B` 与 `Ctrl+Shift+S`） | 不提供快捷键，仅保留工具栏按钮与 Rail |
| macOS 桌面端是否跟随系统强调色 | 暂不跟随，统一使用品牌强调色 | 跟随：用户在系统设置中选择非“多彩”强调色时，以 CSS `AccentColor` / `AccentColorText` 系统颜色替换 `--primary` / `--tint`（贴合 HIG 对 macOS 强调色的约定）；需先验证 pywebview（WKWebView）能否读取，且派生的浅色高亮与文字须重新校验对比度；Windows（WebView2）与 Web 端保持品牌色 |
