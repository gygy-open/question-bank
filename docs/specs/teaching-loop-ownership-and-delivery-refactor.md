# 教学闭环重构方案：与题库解耦及多场景统一投放

> 分支：`feat/teaching-loop`  
> 状态：已实施（R1–R4）  
> 前置规格：[teaching-loop-phase1.md](./teaching-loop-phase1.md) · [question-bank-and-composition-ownership.md](./question-bank-and-composition-ownership.md)

---

## 1. 背景与重构动因

在完成 Phase 1（Stage A + Stage B）后，当前实现暴露出两类结构性摩擦：

1. **名册与评测强绑定 `subject_id`（题库）**：
   - 组稿（`Composition`）已按 [question-bank-and-composition-ownership.md](./question-bank-and-composition-ownership.md) 与题库解耦，归属到 `owner_type (user / team) + owner_id`。
   - 但 `Student`、`Classroom`、`Assessment`、`AssessmentSession`、`StudentMistake` 仍强挂在 `subject_id` 下，导致同一批学生跨题库重复建档、跨题库综合卷无法自然布置、学生错题本被题库撕裂、全局导航与左侧题库选择器心智冲突。
2. **投放入口被写死为“单个班级 + 一次性创建”**：
   - 真实教学中，同一份稿件可能是**考试 / 作业 / 练习**，受众可能是**单人 / 单班 / 多班 / 年级统考**，且同一份定稿可能需要分批投放或补考。
   - 底层模型（`AssessmentVersion` → `AssessmentSession` → `AssessmentParticipation`）已天然具备通用性，只需放开受众解析器与场景策略，并在界面层将技术概念翻译为教师自然动作。

因为当前仍在 `feat/teaching-loop` 开发分支且无线上存量数据，可直接删除本分支上的两份迁移文件并合并重建一份干净的数据库迁移。

---

## 2. 核心领域抽象（四个正交维度）

```text
  [1. 内容源]                [2. 评测快照]                 [3. 投放任务与策略]               [4. 受众解析器]
CompositionVersion  ──▶  Assessment / Version    ──▶    AssessmentSession          ◀──   Targets（多态受众）
 （不可变稿件）             （冻结题面+评分标准）         • owner_type + owner_id           • classroom_ids[]
                                                         • purpose: exam/homework/practice • student_ids[]
                                                         • settings: 策略预设              • 自动去重并保留 group_label
                                                         • delivery & grading 状态机
```

1. **内容与投放分离**：`CompositionVersion` 无“考试/作业/练习”属性；同一个 `AssessmentVersion` 可被复用创建多个 `AssessmentSession`（平行班分批考、补考、个人重练）。
2. **场景策略化（零特例表）**：考试（`exam`）、作业（`homework`）、练习（`practice`）共用同一套表、状态机与统计引擎，仅由 `AssessmentSession.purpose` 与 `settings` JSON 承载行为预设。
3. **多态受众解析**：`Classroom ↔ Student` 本身是多对多分组模型（可同时承载行政班、走班、培优组）；投放时接收 `classroom_ids[] + student_ids[]`，在事务内按 `student_id` 去重并展平冻结为 `AssessmentParticipation`。
4. **多班统考分班对比**：在 `AssessmentParticipation` 上冻结 `source_classroom_id`（`SET NULL`）和 `group_label`（班级名快照），既不破坏快照不可变性，又天然支持多班/年级统考的分班筛选与横向对比。

---

## 3. 数据模型变更

### 3.1 归属字段统一（摘除 `subject_id`）

沿用 [composition.py](../../backend/app/models/composition.py) 的 `OwnerType`（`user` / `team`），所有教学闭环表统一改用 `owner_type: String(20)` + `owner_id: Integer`：

| 表名 | 变更前 | 变更后 | 约束与索引 |
| :--- | :--- | :--- | :--- |
| `students` | `subject_id NOT NULL` | `owner_type`, `owner_id` (`NOT NULL`) | `UniqueConstraint(owner_type, owner_id, student_no)`；`UniqueConstraint(owner_type, owner_id, user_id)`；`Index(owner_type, owner_id)` |
| `classrooms` | `subject_id NOT NULL` | `owner_type`, `owner_id` (`NOT NULL`) | `UniqueConstraint(owner_type, owner_id, name)`；`Index(owner_type, owner_id)` |
| `assessments` | `subject_id NOT NULL` | `owner_type`, `owner_id` (`NOT NULL`) | `Index(owner_type, owner_id, status)` |
| `assessment_sessions` | `subject_id NOT NULL` | `owner_type`, `owner_id` (`NOT NULL`) + **`purpose`** (`String(20)`, 默认 `'exam'`) | `CheckConstraint("purpose IN ('exam', 'homework', 'practice')")`；`Index(owner_type, owner_id, grading_status)`；`Index(owner_type, owner_id, purpose)` |
| `assessment_participations` | 无分组快照 | 新增 **`source_classroom_id`** (`FK classrooms.id ON DELETE SET NULL`, 可空) + **`group_label`** (`String(255)`, 可空) | `Index(session_id, group_label)` |
| `student_mistakes` | `subject_id NOT NULL` + `UQ(subject_id, student_id, question_id)` | 去掉 `subject_id` 强归属，改为 `UniqueConstraint(student_id, question_id)` | 一个学生跨题库共用同一份完整错题本；按题库筛选时直接 join `questions.subject_id` |

> **不变量约束**：
> - `ClassroomStudent` 成员必须与 `Classroom` 属于同一个 `(owner_type, owner_id)`。
> - `AssessmentSession` 与其所属 `Assessment`、以及投放时引用的所有 `Classroom` / `Student` 必须属于同一个 `(owner_type, owner_id)`。
> - `AssessmentVersion.composition_version_id` 允许引用**当前操作人可读、且目标空间受众同样可读**的组稿定稿（个人、团队、协作者共享均支持），无同空间强绑限制；判定细则见 §7.1。

### 3.2 迁移清理与重建

1. 删除分支上新增的两份迁移文件：
   - `backend/alembic/versions/f1b293e401d0_add_assessment_domain_tables.py`
   - `backend/alembic/versions/7f34869f07a9_add_student_mistakes_table.py`
2. 基于 `main` 的迁移头 `8e0d00d1f9f5`，重新 `alembic revision --autogenerate -m "add teaching loop tables"`，合并生成单一干净迁移。
3. 保持 SQLite 与 MySQL 8.0 双库兼容，确保 `tests/test_migrations.py` 零漂移通过。

---

## 4. 权限体系重构（从题库权限彻底剥离）

1. **清理 [permissions.py](../../backend/app/core/permissions.py)**：
   - 撤回 `VIEW_ASSESSMENT`、`EDIT_SCORE`、`MANAGE_ASSESSMENT`，题库 `Permission` 回归纯粹的题库与题目管理。
   - 同步清理前端 [usePermissions.ts](../../frontend/app/composables/usePermissions.ts) 中的对应常量。
2. **新建 `backend/app/services/assessment_authz.py`**（对标 [composition_authz.py](../../backend/app/services/composition_authz.py)）：
   - 个人空间（`owner_type == 'user'`）：仅本人与超管拥有全部能力（`VIEW` / `EDIT` / `MANAGE`）。
   - 团队空间（`owner_type == 'team'`）：复用 `user_team_roles(db, user)` 映射 [TeamRole](../../backend/app/models/team.py)：

| 团队角色 | 查看名册/任务/成绩/学情 | 录分/导分/改错题状态 | 建任务/复用布置/管理班级与学生 |
| :--- | :---: | :---: | :---: |
| `viewer` | ✅ | ❌ | ❌ |
| `editor` | ✅ | ✅ | ✅（任课老师日常建任务、维护团队全部名册）* |
| `manager` | ✅ | ✅ | ✅ |

> *注：此处默认允许团队 `editor` 创建任务与维护名册，贴合备课组内普通任课老师的日常操作；若需收紧为仅 `manager` 可改名册，只需调整 `assessment_authz.py` 中单个角色阈值常量。本轮模型不含“班级负责人”字段，因此 `editor` 可维护的是**团队全部**班级与学生，而非仅“自己的班”，详见 §7.4。*

3. **Capability 门禁更新**：
   - [capabilities/assessments.py](../../backend/app/capabilities/assessments.py) 中所有评测/名册 Capability 改为 `authz = Authz.CUSTOM`（或自定义 `authorize()` 调用 `assessment_authz`），保持 `UNGATED_ALLOWLIST` 为空，确保 `test_capability_registry.py` 全绿。

---

## 5. 后端 API 契约调整

路由全面去掉 `/subjects/{subject_id}` 前缀，与 `/api/v1/compositions` 同构，使用 `?owner=me|team:{id}` 指定空间（默认 `me`）：

### 5.1 名册与错题本
- `GET / POST /api/v1/students?owner=me|team:{id}`
- `POST /api/v1/students/batch?owner=me|team:{id}`（支持批量导入/粘贴名单，消除逐个录入痛点）
- `GET / POST /api/v1/classrooms?owner=me|team:{id}`
- `GET / PUT /api/v1/classrooms/{classroom_id}/students`
- `GET /api/v1/students/{student_id}/mistakes?status=...&subject_id=...`
- `PATCH /api/v1/students/{student_id}/mistakes/{mistake_id}`
- `POST /api/v1/students/{student_id}/remedial-composition`（候选题 = 错题本原题 + 个人学情薄弱知识点补充，见 §7.10）
- `GET /api/v1/students/{student_id}/learning-profile?subject_id=...&purpose=...&from=...&to=...`（学生跨场次个人学情，见 §7.10）

### 5.2 任务（评测与投放）
- `GET /api/v1/assessments?owner=me|team:{id}`
- `GET /api/v1/assessments/assignment-preview?composition_version_id=...`（布置弹窗“更多设置”的逐题清单与默认“计入错题本”勾选）
- `POST /api/v1/assessments`（**一键布置快捷接口**，同时创建 `Assessment` + `v1` + 首次 `AssessmentSession`）：
  ```json
  {
    "owner": "me",
    "composition_version_id": 12,
    "title": "第一次月考",
    "purpose": "exam",
    "classroom_ids": [1, 2],
    "student_ids": [],
    "session_name": "第一次月考 · 高一(1)班等2个班",
    "settings": {}
  }
  ```
- `POST /api/v1/assessments/{assessment_id}/sessions`（**复用同一份定稿再布置**给其他班级或补考学生，接收同样的 `purpose` / `classroom_ids` / `student_ids` / `session_name` / `settings`）。
- `GET /api/v1/assessment-sessions?owner=me|team:{id}&purpose=...&grading_status=...`（列表返回 `purpose`、`audience_summary`、`participant_count`、`graded_participant_count`、`group_labels`）。
- `GET /api/v1/assessment-sessions/{session_id}`
- `PATCH /api/v1/assessment-sessions/{session_id}/settings`（修改 `AssessmentSessionSettings`；开始批改后错题相关设置锁定，返回 409）
- `POST /api/v1/assessment-sessions/{session_id}/grading/start`
- `POST /api/v1/assessment-sessions/{session_id}/grading/finalize`
- `GET /api/v1/assessment-sessions/{session_id}/gradebook?page=1&page_size=20&group_label=...`（支持按班级筛选；`ungrouped=true` 筛选“未分班”，见 §7.5）
- `GET /api/v1/assessment-sessions/{session_id}/item-statistics?group_label=...`
- `GET /api/v1/assessment-sessions/{session_id}/knowledge-point-statistics?group_label=...`（附带各班级横向对比摘要 `group_comparisons`，单班/个人时为空）
- `POST /api/v1/assessment-sessions/{session_id}/remedial-composition`（支持传 `group_label` 为单个薄弱班生成巩固卷；跨用户全部可读题库补题，默认生成到任务所属空间，规则见 §7.9）
- `PATCH /api/v1/assessment-attempts/{attempt_id}/grades`
- `GET /api/v1/assessment-sessions/{session_id}/gradebook.xlsx`
- `POST /api/v1/assessment-sessions/{session_id}/grade-imports/preview | apply`

### 5.3 AI 工具联动更新
- 更新 [ai/tools/assessments.py](../../backend/app/ai/tools/assessments.py) 中的 `generate_remedial_composition`：移除必填 `subject_id` 参数，改为直接按 `session_id` 或 `student_id`（及可选 `group_label`）调用。

---

## 6. 前端 UI/UX 重构方案

遵循 [ui-guidelines.md](../development/ui-guidelines.md) 规范，**将底层模型翻译为教师自然语言，按场景渐进式披露**：

### 6.1 空间与导航
- [appNav.ts](../../frontend/app/lib/appNav.ts) 保持“教学闭环”分组下的两个入口：**`任务与批改`（`/assessments`）** 与 **`班级与学生`（`/rosters`）**。
- 两页均**彻底脱离 `useSubjectContext()`**；页头使用 `PageHeader`，仅当用户加入了团队时在 `#leading` / 工具条展示“我的 / 团队名”空间切换器（单人模式零噪音隐藏）。

### 6.2 统一“布置任务”弹窗组件（`AssignCompositionDialog.vue`）
- **消灭手动输入 `compositionVersionId`**：
  - 从组稿编辑页 / 定稿预览页点击 **“布置”** → 自动锁定当前稿件定稿（编辑页若未定稿则一键自动定稿后进入布置）；
  - 从“任务与批改”列表页点 **“布置任务”** → 第一步通过可搜索的稿件选择器挑选已有定稿。
- **三步极简表单**：
  1. **任务类型分段切换**：`考试` | `作业` | `练习`（自动套用默认规则，高级选项折叠在“更多设置”）。
  2. **布置给谁**：默认展示班级多选胶囊（勾 1 个 = 单班，勾多个 = 多班联考，实时展示去重后总人数）；切换“指定学生”可勾选单个/若干学生（个人练习、补考）。
  3. **任务名称**：自动按 `稿件名 · 班级/人数` 预填，通常无需修改。
- 任务行菜单 `⋯` 与详情页提供 **“再布置给其他班级/学生”**，静默复用 `POST /assessments/{id}/sessions`。

### 6.3 场景自适应的“任务详情页”（`/assessments/sessions/[id]`）
- **成绩册 Tab**：
  - 单班 / 个人任务：保持干净矩阵录分表；
  - 多班联考（`group_labels.length > 1`）：表头自动浮现 **“按班级筛选”** 下拉框。
- **学情诊断（题目统计 + 知识点诊断）**：
  - 多班联考时，顶部自动展示 **“各班对比”** 卡片（各班均分、满分率、已评人数），支持切换按全员或单个班级查看薄弱点，并针对全员或特定薄弱班一键生成巩固卷。

### 6.4 “班级与学生”页（`/rosters`）
- 采用 Template B 左右分栏布局（左侧班级/分组列表，右侧成员管理 + 完整名册）。
- 新增 **“批量导入学生”** 弹窗（支持粘贴 `学号 姓名` 文本行，批量创建并可选直接加入当前选中班级）。
- 点击任意学生进入学生详情，分 **“错题本”**（`/rosters/students/[id]/mistakes`，跨题库订正清单，可按题库/状态筛选）与 **“学情”**（`/rosters/students/[id]/profile`，跨场次知识点与成绩走势，见 §7.10）两个 Tab，并可一键生成个人巩固练习。

---

## 7. 待决问题与默认决策

> 以下为方案评审中识别的风险点。每项给出**默认决策**，实施时按默认执行；如需调整，先改本节再动代码。

### 7.1 跨空间引用稿件的快照可见性

- **问题**：`AssessmentVersion` 会把题面与评分标准冻结为快照。若允许引用“操作人个人可读”的稿件布置到团队空间，团队内其他成员（含 `viewer`）即可通过快照看到原本无权查看的内容，绕过组稿授权、W3 不变量与 `restricted_node_ids_for_viewer` 脱敏。
- **默认决策**：布置时要求稿件对**目标空间受众**可读：
  - 目标为个人空间（`owner_type == 'user'`）：操作人可读即可。
  - 目标为团队空间（`owner_type == 'team'`）：稿件须归属该团队，或该团队作为协作者被授予（`CompositionGrant`）读权限；同时复用 [composition_authz.py](../../backend/app/services/composition_authz.py) 的 `compute_audience` + `check_invariant_i` 校验团队全体成员对稿件引用题库的可读性。
  - 不满足时返回 `409`，前端提示“请先将稿件共享给该团队”。
- 冻结后的快照不再随稿件授权变化回收，属于预期行为（与快照不可变语义一致）。

### 7.2 跨题库错题本的可见性

- **问题**：`StudentMistake` 引用活的 `questions` 行。教师失去某题库权限后，错题本仍可能展示该题库题目。
- **默认决策**：
  - 读取错题本时按 `viewer_accessible_subjects(db, viewer)` 过滤 `questions.subject_id`；不可见条目不返回明细，仅在响应中附带 `hidden_count`，前端展示“N 道题因无题库权限已隐藏”。
  - 生成巩固卷（个人 / 班级 / 场次）时同样跳过不可见题目。
  - `AssessmentItem.source_question_id` 为空的条目（稿件内自建、未入库的题）**不沉淀**为错题，仅在成绩册与题目统计中体现。

### 7.3 团队删除与归属转移

- **问题**：`owner_id` 无数据库外键；当前 [delete_team](../../backend/app/services/team_service.py) 只检查组稿与文件夹，团队名下的学生、班级、评测会成为孤儿数据。
- **默认决策**：
  - `delete_team` 的“仍有内容”检查扩展到 `students`、`classrooms`、`assessments`，任一存在即返回 `409 TEAM_HAS_CONTENT`。
  - 本轮**不提供**评测 / 名册的归属转移能力（后续按需对标 `transfer_composition` 单独立项）。
  - 用户删除沿用现有用户删除流程对个人空间组稿的处理口径，不在本轮新增特殊逻辑。

### 7.4 团队 editor 的名册权限粒度

- **问题**：模型中没有“班级负责人”字段，无法实现“editor 只管自己班”。
- **默认决策**：本轮团队 `editor` 可维护**团队全部**班级与学生（§4 表格已同步）。若后续需要按班授权，再增加 `Classroom.owner_user_id`（或班级成员角色表）并在 `assessment_authz.py` 中细化。

### 7.5 多态受众的去重与分组规则

- **默认决策**：
  - 展平顺序：先按请求中 `classroom_ids` 的顺序逐班展开，再追加 `student_ids`。
  - 同一学生命中多个班级时，`source_classroom_id` / `group_label` 取 **`classroom_ids` 中第一个**命中的班级。
  - 仅通过 `student_ids` 加入、且未被任何所选班级覆盖的学生：`source_classroom_id` 与 `group_label` 均为 `NULL`。
  - 筛选键保持 `group_label`：同一场次内班级名在同一时刻按 `UniqueConstraint(owner_type, owner_id, name)` 冻结，场次内唯一，且班级删除后仍可筛选；`NULL` 分组通过 `?ungrouped=true` 筛选，前端显示为“未分班”。

### 7.6 `purpose` 与 `settings` 的最小契约

- **问题**：若三类任务除名称外无行为差异，“自动套用默认规则”无实质内容；`settings` 也容易沦为任意 JSON。
- **默认决策**：
  - 新增 Pydantic 模型 `AssessmentSessionSettings`（`extra="forbid"`），本轮包含三项，**均只控制错题本（订正清单）的沉淀**，不影响成绩册与任何学情统计（见 §7.10）：

| 字段 | 类型 | 含义 | 默认 |
| :--- | :--- | :--- | :--- |
| `record_mistakes` | `bool` | 本任务是否沉淀错题 | 按 `purpose` 预设 |
| `mistake_threshold` | `Decimal`，`(0, 1]` | 单题得分率**低于**该值才记为错题，由教师在布置时输入 | `1.0`（未满分即记，与现行为一致） |
| `mistake_excluded_item_keys` | `list[str]` | 不计入错题本的条目（`AssessmentItem.item_key`），由教师逐题勾选，如作文、开放探究题 | 见下方“默认勾选规则” |

  - 各 `purpose` 的默认预设（教师可在“更多设置”中覆盖）：

| `purpose` | `record_mistakes` | `attempt_limit` | `closes_at` |
| :--- | :---: | :---: | :--- |
| `exam` | `true` | `1` | 不预填 |
| `homework` | `true` | 不限 | 布置弹窗建议填写截止时间 |
| `practice` | `false`（练习不污染正式错题本） | 不限 | 不预填 |

  - **默认勾选规则（由教师决定，系统不写死分值线）**：题型无法区分作文与数理解答题（二者均为 `free_response`），各学科大题分值也差异很大，因此是否计入错题本交给教师：
    - 布置弹窗“更多设置”列出全部条目及“计入错题本”勾选框，**默认全部勾选**；
    - 仅来源题目带有“作文”“写作”标签的条目默认不勾选；
    - 提供快捷操作：教师输入分值 N，一键取消“分值 ≥ N 的解答题（`free_response`）”的勾选；
    - 错题阈值 `mistake_threshold` 以百分比输入框呈现（默认 100%）。
  - **错题沉淀规则相应调整**（`_sync_student_mistake`）：仅当 `record_mistakes == true`、条目不在 `mistake_excluded_item_keys` 中、且 `score / max_score < mistake_threshold` 时记为错题；“更正为不再满足条件且该错题仅来自本场次”时删除该记录（原“更正为满分”规则的推广）。
  - **生效时机**：三项错题相关设置在录入第一个分数之前可改（`grading_status == 'not_started'`）；首次录分或导分会自动进入 `in_progress` 并锁定设置，避免已沉淀的错题与设置不一致而需要回溯重算。
  - 后续新增行为项（如是否公布答案、在线作答限时）一律以字段形式加入 `AssessmentSessionSettings`，禁止写入未声明的键。

### 7.6.1 批改流程简化

- **不再需要手动“开始评分”**：布置后即可直接录分或导入 Excel；第一笔成绩写入时，任务自动从 `not_started` 进入 `in_progress`（事件 `grading_started`，`payload.auto = true`）。`POST .../grading/start` 仅为兼容保留，界面不再展示。
- **统计与定稿解耦**：题目统计、知识点诊断、分班对比、错题本、个人学情都随每次录分实时更新，统计页标注“已完整录分 x / y 人”。
- **“定稿”改名为“完成批改”**：只做两件事——校验应考学生已全部录完分（缺考 / 请假除外）、把成绩锁为只读；为后续“向学生公布成绩”预留节点。
- **可撤销**：有录分权限的人可“重新打开批改”（`POST .../grading/reopen`，`finalized → in_progress`），用于录错、申诉改分；每次重开记录 `grading_reopened` 事件（操作人、时间）。错题设置保持锁定。
- 界面状态文案：未录分 / 录分中 / 已完成批改。

### 7.7 布置入口的“一键自动定稿”

- **问题**：从组稿编辑页布置时自动定稿，会静默生成新的 `CompositionVersion`。
- **默认决策**：未定稿时弹出确认（“将先把当前稿件定稿为 vN，再进入布置”），确认后定稿并进入布置；布置弹窗内始终展示所引用的定稿版本号。

### 7.8 名册按空间隔离的取舍

- **说明**：同一位真实学生在个人空间与团队空间需分别建档，两边错题本互不合并。这是“名册归属空间”的直接代价，本轮**接受**；跨空间学生合并不在本轮范围内。

### 7.9 巩固卷的默认落点

- **默认决策**：巩固卷默认生成到**所属任务的空间**（团队任务 → 该团队空间，并走团队组稿的 W3 校验）；若操作人在该团队无写权限（`viewer`），则回落到操作人个人空间。个人错题本生成的巩固卷同理，按学生所属空间决定。

### 7.10 错题本与学生个人学情分离

- **问题**：当前错题本同时承担“订正清单”和“个人学情档案”两个职责。按 §7.6 排除作文等条目后，单个学生跨场次的薄弱点（如“连续三次作文低于 30 分”）会从个人视角消失。场次级学情（题目统计、知识点诊断、分班对比、场次巩固卷）直接从 `ResponseGrade` 聚合，不读错题本，因此不受影响。
- **默认决策**：拆分为两个数据源：

| 职责 | 数据源 | 受 §7.6 错题设置影响 |
| :--- | :--- | :---: |
| 错题本（订正清单：需要重做原题直到掌握） | `StudentMistake` | ✅ |
| 学生个人学情（长期薄弱点与趋势） | 实时聚合该学生跨场次的最新 `ResponseGrade` | ❌（全部条目计入） |

- **接口**：`GET /api/v1/students/{student_id}/learning-profile?subject_id=...&purpose=...&from=...&to=...`，返回：
  - `knowledge_points`：按知识点的累计得分率、涉及题数、最近一次得分率，按得分率升序；
  - `sessions`：每个场次的总得分率时间序列（成绩走势）；
  - `items_by_type`：按 `item_type` 的得分率；并单列 `free_response` 条目（如作文）的逐次得分率曲线；
  - `hidden_count`：因无题库权限被过滤的条目数（口径同 §7.2）。
- **口径**：
  - 不新建表，复用 `_collect_session_item_scores` 与知识点映射逻辑，聚合维度由“单场次”改为“单学生 × 多场次”。
  - 默认统计全部 `purpose`（考试、作业、练习做错的题都反映学习情况）；可用 `purpose` 参数筛选。注意这与错题本口径独立：练习默认 `record_mistakes = false` 只影响订正清单。
  - 仅统计 `grading_status != 'not_started'` 的场次，每个作答条目取最新一版评分。
  - 知识点归属题库，跨题库时按 `subject_id` 分组返回；题目可见性过滤同 §7.2。
- **个人巩固卷配题**：`POST /students/{student_id}/remedial-composition` 的候选题改为两部分合并：错题本中 `active` / `practicing` 的原题 + 个人学情中得分率低于阈值的薄弱知识点补充题。作文这类不适合重做原题的条目，由其关联知识点补充同类题。
- **前端**：学生详情拆为两个 Tab —— **“错题本”**（订正清单与状态流转）与 **“学情”**（知识点雷达/排行 + 成绩走势 + 大题得分曲线）。

---

## 8. 分步实施路线与验收 Gate

| 里程碑 | 核心改动 | 验收 Gate |
| :--- | :--- | :--- |
| **R1. 模型、权限与迁移重建** | 重写 `models/assessment.py`、删除旧两份迁移并重建单一迁移、撤回题库 `Permission` 评测项、新建 `assessment_authz.py`、更新 `crud_assessment.py` | `uv run pytest tests/test_migrations.py tests/test_assessment_models.py` 全绿 |
| **R2. 后端服务、多态投放、API 与 AI 工具** | 重构 `assessment_service.py`（多态受众解析、`purpose`、复用 `sessions`、跨题库 B1/B2/B3、分班对比）、落实 §7 默认决策（稿件可见性校验、错题本过滤、`delete_team` 检查、`AssessmentSessionSettings` 及错题沉淀阈值/排除、学生个人学情接口）、更新 `capabilities/assessments.py`、`endpoints/assessments.py`、`ai/tools/assessments.py` 与后端测试 | `uv run pytest tests/test_api_assessment_*.py tests/test_api_teams.py tests/test_ai_tools.py tests/test_capability_registry.py tests/test_capability_permissions.py tests/test_mcp.py` 全绿；新增用例覆盖：跨空间稿件布置被拒、受众去重与分组归属、无权题库错题隐藏、团队有名册/评测时删除被拒、阈值与排除条目不沉淀错题但仍计入场次统计与个人学情、开始批改后错题设置锁定 |
| **R3. 前端空间解耦与 UX 升级** | 更新 `types/assessment.ts` / `lib/assessments.ts` / `useAssessments.ts`、新建 `AssignCompositionDialog.vue`、重构 `/assessments`、`/assessments/sessions/[id]`、`/rosters`、`/rosters/students/[id]/mistakes`、新建 `/rosters/students/[id]/profile`（学情 Tab）、布置弹窗“更多设置”中的错题沉淀阈值与逐题“计入错题本”勾选，以及组稿页布置入口、同步 `zh-CN.json` + `en-US.json` | `pnpm typecheck && pnpm test && pnpm i18n:check` 全绿 |
| **R4. 联调与文档收口** | 更新 [teaching-loop-phase1.md](./teaching-loop-phase1.md) 状态链接，确认本地 `app.db` 重建升级无异常并提交 commit | 前后端全量测试通过，工作区干净 |
