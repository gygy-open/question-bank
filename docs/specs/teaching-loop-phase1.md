# 教学闭环 Phase 1：任务路线图与边界规格

> 分支：`feat/teaching-loop`  
> 状态：Phase 1（Stage A + Stage B）已全部实施并通过 Gate；归属与投放已按 [teaching-loop-ownership-and-delivery-refactor.md](./teaching-loop-ownership-and-delivery-refactor.md) 重构（下文涉及 `subject_id` 归属与题库权限门禁的描述以该文档为准）  
> 底座来源：`origin/feat/assessment-gradebook`（commit `54c743c`）

---

## 1. 总目标与阶段边界

本阶段围绕**“布置 → 批改（线下录分） → 学情分析 → 反向巩固组卷”**打通教学闭环，严格分两段推进：**先移植适配底座并跑通全量测试（Stage A），再做学情与错题闭环增量（Stage B）**。

### 1.1 本期明确要做（In-Scope）

- **Stage A（底座移植与 `main` 适配）**
  - 名册域：`Student`（预留可空 `user_id`）、`Classroom`、`ClassroomStudent`（原按题库 `subject_id` 隔离；重构后改为归属个人或团队空间 `owner_type + owner_id`）。
  - 评测域：`Assessment` → `AssessmentVersion`（冻结 `prompt_snapshot` 与私有 `scoring_spec`）→ `AssessmentItem` → `AssessmentSession` → `AssessmentParticipation` → `AssessmentAttempt` → `AssessmentResponse` → `ResponseGrade`（追加式评分账本 + CAS 乐观锁）。
  - 线下录分与 Excel v2：行级草稿录分、Excel 导出 / 预检 / SHA-256 幂等原子导入、单场次逐题得分率统计。
  - 适配当前 `main` 的组稿归属模型、Alembic 迁移头、Capability 门禁、UI HIG 与单源 i18n。
- **Stage B（Phase 1 学情闭环增量）**
  - 知识点维度的班级薄弱点诊断（关联 `question_knowledge_points` 聚合各知识点得分率）。
  - 学生个人错题本（自动沉淀未满分/错题记录，支持“待巩固 / 已掌握”状态流转与导出）。
  - 一键生成班级/个人巩固变式卷（优先从 `question_relations` 抽取变式题，不足时按知识点 + 难度从题库检索，生成新的 `Composition` 草稿；同步暴露为 AI 工具）。

### 1.2 本期明确不做（Out-of-Scope，仅在模型层留口子）

- **Phase 2 范围**：学生独立登录账号门户、学生端在线答题页面、基于 `AnswerSpec` 的客观题自动判分引擎。
- **Phase 3 范围**：答题卡/作业拍照上传、Worker 异步视觉识别切题与 AI 辅助批改复核台。
- **教务 ERP 化功能**：排课、考勤、跨校成绩排名、家长端小程序等。

---

## 2. 底座与当前 `main` 的适配清单（Stage A 硬约束）

移植 `origin/feat/assessment-gradebook` 时，**禁止直接 merge**，必须逐项解决以下 4 处架构漂移：

### A1. 组稿归属模型适配（原分支假设 `scope == 'shared'`）
- **现状差异**：当前 `main` 已将 `Composition` 重构为 `owner_type`（`user` / `team`）+ `owner_id`，且允许跨题库引用题目（见 [question-bank-and-composition-ownership.md](./question-bank-and-composition-ownership.md)）。
- **适配规则**：
  - 创建评测时，不再校验 `composition.scope == 'shared'`，改为校验**当前操作人对该 `CompositionVersion` 所属组稿具备可读权限**，且组稿已启用赋分（`numbering_enabled` / `scoring_enabled`）。
  - 评测原挂载在目标 `subject_id` 下，重构后与名册一样归属个人或团队空间；跨题库组稿中的每道题仍通过 `source_question_id` / `source_question_revision` 追溯来源。
  - 前端版本预览页（`compositions/[scope]/[id]/versions/[versionNo].vue`）的“创建评测”入口需兼容 `me` / `team` / `shared-with-me` 路由参数。

### A2. Alembic 迁移链重接
- **现状差异**：旧分支迁移 `6f2d70c895a4` 基于老版本 `d4e5f6a7b8c9`；当前 `main` 已推进至 `f6a0c3d4e5b7_media_references.py` 等版本。
- **适配规则**：
  - 将评测域建表迁移重新生成/挂载到当前 `main` 的最新 `head` 上。
  - 保持 SQLite 与 MySQL 8.0 双库兼容（遵循 `backend-migrations.instructions.md`）。
  - 必须通过 `tests/test_migrations.py`（含 SQLite 建库与升级验证）。

### A3. Capability 门禁与后端代码规范
- 所有评测与名册 Capability 必须注册到 [registry.py](../../backend/app/capabilities/registry.py) 并配置正确的权限门禁（重构后统一 `Authz.CUSTOM` + `assessment_authz.py` 按空间判权，题库 `Permission` 中的评测项已撤回），**严禁加入 `UNGATED_ALLOWLIST`**，确保 `test_capability_registry` 通过。
- 统一使用 timezone-aware `_utcnow()`，不引入 `datetime.utcnow()` 弃用警告。

### A4. 前端导航、UI HIG 与单源 i18n
- 侧边栏入口统一在 [appNav.ts](../../frontend/app/lib/appNav.ts) 注册（新增“教学闭环”分组：`班级与学生`、`任务与批改`），不直接魔改 `AppSidebar.vue` 硬编码菜单。
- 所有新增 UI 文案统一写入 [zh-CN.json](../../frontend/i18n/locales/zh-CN.json)，不手改其他语言文件；完成后执行 `pnpm i18n:sync`（或 `pnpm i18n:check`）与 `pnpm typecheck`。
- 遵循全局 `NuxtPage keepalive` 约定，详情页/列表页使用 `onActivated` 刷新数据。

---

## 3. 分阶段实施路线图与验收 Gate

| 里程碑 | 核心交付物 | 完成标志（Gate） |
| :--- | :--- | :--- |
| **A1. 后端模型与迁移** | `models/assessment.py`、`alembic` 新迁移、权限常量、CRUD | `uv run pytest tests/test_migrations.py tests/test_assessment_models.py` 全绿 |
| **A2. 后端服务、Capability 与 Excel** | `assessment_service.py`、`assessment_excel.py`、`capabilities/assessments.py`、`api/v1/endpoints/assessments.py` | `uv run pytest tests/test_api_assessment_*.py tests/test_capability_registry.py` 全绿 |
| **A3. 前端名册与成绩册** | `appNav.ts` 接入、`/rosters`、`/assessments`、`/assessments/sessions/[id]`、组稿版本页入口、`zh-CN.json` 文案 | `pnpm typecheck && pnpm test && pnpm i18n:check` 全绿 |
| **B1. 知识点学情诊断** | 按知识点聚合得分率统计 API + 场次详情页“知识点诊断”视图 | 新增后端聚合单测通过，前端类型与 i18n 检查通过 |
| **B2. 学生个人错题本** | `MistakeRecord` 模型/迁移与自动沉淀逻辑 + 错题状态流转（待巩固/已掌握）+ 学生错题列表页 | 录分/改分后自动同步错题记录的单测通过 |
| **B3. 一键生成巩固/变式卷** | 基于场次薄弱点或学生错题创建 `Composition` 草稿的 Capability + AI 工具注册 | 能端到端生成可编辑/导出的巩固卷草稿，并有对应测试覆盖 |

---

## 4. 防跑偏工作约定

1. **严格串行过 Gate**：A1 未通过迁移与模型测试前，不进入 A2；Stage A 未全绿前，不开 Stage B。
2. **只做当前里程碑内的改动**：不顺手重构无关的题库/导入模块，发现耦合问题仅修复与本次改动直接相关的部分。
3. **每次切换里程碑前更新进度**：对照上表 Gate 验证结果，确认无遗漏后再推进下一步。
