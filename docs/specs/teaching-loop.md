# 教学闭环：归属、投放与学情设计

> 上级文档：[learning-architecture.md](./learning-architecture.md)（总体架构）  
> 相关文档：[question-bank-and-composition-ownership.md](./question-bank-and-composition-ownership.md)、[assessment-grading.md](./assessment-grading.md)（阅卷批改）  
> 代码注释按章节号引用本文（如 `teaching-loop.md §7.1`），调整结构时请保持既有编号不变。

---

## 1. 背景与目标

教学闭环覆盖“布置 → 批改（线下录分）→ 学情分析 → 巩固组卷”。设计上有两个出发点：

1. **与题库解耦**：名册、评测、投放与错题本归属个人或团队空间（`owner_type` + `owner_id`），不挂在题库（`subject_id`）下。否则同一批学生要跨题库重复建档，跨题库综合卷无法布置，错题本也会被题库割裂。
2. **统一投放**：同一份定稿可用于考试 / 作业，受众可以是单人、单班、多班或年级统考，也可以分批投放或补考。

---

## 2. 核心领域抽象（四个正交维度）

```text
  [1. 内容源]                [2. 评测快照]                 [3. 投放任务与策略]               [4. 受众解析器]
CompositionVersion  ──▶  Assessment / Version    ──▶    AssessmentSession          ◀──   Targets（多态受众）
 （不可变稿件）             （冻结题面+评分标准）         • owner_type + owner_id           • classroom_ids[]
                                                         • purpose: exam/homework          • student_ids[]
                                                         • settings: 策略预设              • 自动去重并保留 group_label
                                                         • delivery & grading 状态机
```

1. **内容与投放分离**：`CompositionVersion` 无“考试/作业”属性；同一个 `AssessmentVersion` 可被复用创建多个 `AssessmentSession`（平行班分批考、补考、个人重练）。
2. **场景策略化（零特例表）**：考试（`exam`）、作业（`homework`）共用同一套表、状态机与统计引擎，仅由 `AssessmentSession.purpose` 与 `settings` JSON 承载行为预设。
3. **多态受众解析**：`Classroom ↔ Student` 本身是多对多分组模型（可同时承载行政班、走班、培优组）；投放时接收 `classroom_ids[] + student_ids[]`，在事务内按 `student_id` 去重并展平冻结为 `AssessmentParticipation`。
4. **多班统考分班对比**：在 `AssessmentParticipation` 上冻结 `source_classroom_id`（`SET NULL`）和 `group_label`（班级名快照），既不破坏快照不可变性，又天然支持多班/年级统考的分班筛选与横向对比。

---

## 3. 数据模型

### 3.1 归属与约束

沿用 [composition.py](../../backend/app/models/composition.py) 的 `OwnerType`（`user` / `team`），下表中带归属的表统一使用 `owner_type: String(20)` + `owner_id: Integer`（均 `NOT NULL`，`owner_id` 无数据库外键）。模型定义见 [assessment.py](../../backend/app/models/assessment.py)。

| 表名 | 归属 / 关键字段 | 约束与索引 |
| :--- | :--- | :--- |
| `students` | `owner_type`, `owner_id` | `UniqueConstraint(owner_type, owner_id, student_no)`；`UniqueConstraint(owner_type, owner_id, user_id)`；`Index(owner_type, owner_id)` |
| `classrooms` | `owner_type`, `owner_id` | `UniqueConstraint(owner_type, owner_id, name)`；`Index(owner_type, owner_id)` |
| `assessments` | `owner_type`, `owner_id` | `Index(owner_type, owner_id, status)` |
| `assessment_sessions` | `owner_type`, `owner_id`, `purpose`（`exam` / `homework`） | `Index(owner_type, owner_id, grading_status)`；`Index(owner_type, owner_id, purpose)` |
| `assessment_participations` | `source_classroom_id`（`FK classrooms.id ON DELETE SET NULL`，可空）、`group_label`（可空） | `Index(session_id, group_label)` |
| `student_mistakes` | 跟随学生归属，一个学生跨题库共用一份错题本；按题库筛选时 join `questions.subject_id` | `UniqueConstraint(student_id, question_id)` |

> **不变量约束**：
> - `ClassroomStudent` 成员必须与 `Classroom` 属于同一个 `(owner_type, owner_id)`。
> - `AssessmentSession` 与其所属 `Assessment`、以及投放时引用的所有 `Classroom` / `Student` 必须属于同一个 `(owner_type, owner_id)`。
> - `AssessmentVersion.composition_version_id` 允许引用**当前操作人可读、且目标空间受众同样可读**的组稿定稿（个人、团队、协作者共享均支持），无同空间强绑限制；判定细则见 §7.1。

---

## 4. 权限体系（与题库权限无关）

1. 题库 [permissions.py](../../backend/app/core/permissions.py) 只管题库与题目，不包含评测 / 名册权限项。
2. 空间判权集中在 [assessment_authz.py](../../backend/app/services/assessment_authz.py)（对标 [composition_authz.py](../../backend/app/services/composition_authz.py)）：
   - 个人空间（`owner_type == 'user'`）：仅本人与超管拥有全部能力（`VIEW` / `EDIT` / `MANAGE`）。
   - 团队空间（`owner_type == 'team'`）：复用 `user_team_roles(db, user)` 映射 [TeamRole](../../backend/app/models/team.py)：

| 团队角色 | 查看名册/任务/成绩/学情 | 录分/导分/改错题状态 | 建任务/复用布置/管理班级与学生 |
| :--- | :---: | :---: | :---: |
| `viewer` | ✅ | ❌ | ❌ |
| `editor` | ✅ | ✅ | ✅（任课老师日常建任务、维护团队全部名册）* |
| `manager` | ✅ | ✅ | ✅ |

> *注：此处默认允许团队 `editor` 创建任务与维护名册，贴合备课组内普通任课老师的日常操作；若需收紧为仅 `manager` 可改名册，只需调整 `assessment_authz.py` 中单个角色阈值常量。当前模型不含“班级负责人”字段，因此 `editor` 可维护的是**团队全部**班级与学生，而非仅“自己的班”，详见 §7.4。*

3. **Capability 门禁**：
   - [capabilities/assessments.py](../../backend/app/capabilities/assessments.py) 中所有评测 / 名册 Capability 使用 `Authz.CUSTOM`，经 `assessment_authz` 判权，不加入 `UNGATED_ALLOWLIST`。

---

## 5. 后端 API 契约

路由不带 `/subjects/{subject_id}` 前缀，与 `/api/v1/compositions` 同构，使用 `?owner=me|team:{id}` 指定空间（默认 `me`）：

### 5.1 名册与错题本
- `GET / POST /api/v1/students?owner=me|team:{id}`（列表支持 `keyword`、`classroom_id`、`unassigned=true` 筛选，每名学生附带所在的全部班级）
- `PATCH / DELETE /api/v1/students/{student_id}`（删除规则见 §7.11）
- `POST /api/v1/students/batch?owner=me|team:{id}`（支持批量导入/粘贴名单，消除逐个录入痛点）
- `GET / POST /api/v1/classrooms?owner=me|team:{id}`
- `PATCH / DELETE /api/v1/classrooms/{classroom_id}`（改名 / 删除，见 §7.11）
- `GET / POST /api/v1/classrooms/{classroom_id}/students`（读取 / 加入已有学生，已在班内的跳过）
- `DELETE /api/v1/classrooms/{classroom_id}/students/{student_id}`（移出班级，幂等）
- `GET /api/v1/students/{student_id}/mistakes?status=...&subject_id=...&knowledge_point_id=...`（按知识点筛选只含直接关联的题，与个人学情口径一致）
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
- `GET /api/v1/assessment-sessions?owner=me|team:{id}&purpose=...&grading_status=...`（列表返回 `purpose`、`audience_summary`、`participant_count`、`graded_participant_count`、`group_labels`，以及布置时引用的稿件定稿 `composition`，供下载原卷；稿件彻底删除后为空）。
- `GET /api/v1/assessment-sessions/{session_id}`
- `PATCH /api/v1/assessment-sessions/{session_id}/settings`（修改 `AssessmentSessionSettings`；开始批改后错题相关设置锁定，返回 409）
- `POST /api/v1/assessment-sessions/{session_id}/grading/start`（仅为兼容保留，见 §7.6.1）
- `POST /api/v1/assessment-sessions/{session_id}/grading/finalize`
- `POST /api/v1/assessment-sessions/{session_id}/grading/reopen`（重新打开批改，见 §7.6.1）
- `GET /api/v1/assessment-sessions/{session_id}/gradebook?page=1&page_size=20&group_label=...`（支持按班级筛选；`ungrouped=true` 筛选“未分班”，见 §7.5）
- `GET /api/v1/assessment-sessions/{session_id}/item-statistics?group_label=...`
- `GET /api/v1/assessment-sessions/{session_id}/knowledge-point-statistics?group_label=...`（附带各班级横向对比摘要 `group_comparisons`，单班/个人时为空）
- `POST /api/v1/assessment-sessions/{session_id}/remedial-composition`（支持传 `group_label` 为单个薄弱班生成巩固卷；跨用户全部可读题库补题，默认生成到任务所属空间，规则见 §7.9）
- `PATCH /api/v1/assessment-attempts/{attempt_id}/grades`
- `PATCH /api/v1/assessment-participations/{participation_id}/attendance`（标记出席 / 缺席 / 请假 / 未交，见 §7.12）
- `GET /api/v1/assessment-sessions/{session_id}/grading-items`（批改用的完整题目，含答案与解析，需要 `EDIT`）
- `GET /api/v1/assessment-sessions/{session_id}/gradebook.xlsx`
- `POST /api/v1/assessment-sessions/{session_id}/grade-imports/preview | apply`

### 5.3 AI 工具
- [ai/tools/assessments.py](../../backend/app/ai/tools/assessments.py) 中的 `generate_remedial_composition` 直接按 `session_id` 或 `student_id`（及可选 `group_label`）调用。

---

## 6. 前端 UI/UX

遵循 [ui-guidelines.md](../development/ui-guidelines.md) 规范，**将底层模型翻译为教师自然语言，按场景渐进式披露**：

> **界面用词**：“任务”“评测”“场次”“投放”只用于代码与本文，不出现在教学闭环的界面上。动作统一叫“布置”，对象直接叫“考试 / 作业”，合称“作业与考试”。

### 6.1 空间与导航
- [appNav.ts](../../frontend/app/lib/appNav.ts) 的教学闭环分组下有两个入口：**`作业与考试`（`/assessments`）** 与 **`班级与学生`（`/rosters`）**。
- 两页均**彻底脱离 `useSubjectContext()`**；页头使用 `PageHeader`，仅当用户加入了团队时在 `#leading` / 工具条展示“我的 / 团队名”空间切换器（单人模式零噪音隐藏）。

### 6.2 统一布置弹窗组件（`AssignCompositionDialog.vue`）
- **消灭手动输入 `compositionVersionId`**：
  - 从组稿编辑页 / 定稿预览页点击 **“布置”** → 自动锁定当前稿件定稿（编辑页若未定稿则一键自动定稿后进入布置）；
  - 从“作业与考试”列表页点 **“布置作业或考试”** → 第一步通过可搜索的稿件选择器挑选已有定稿。
- **三步极简表单**：
  1. **布置为**：`考试` | `作业`（自动套用默认规则，高级选项折叠在“更多设置”）。
  2. **布置给谁**：默认展示班级多选胶囊（勾 1 个 = 单班，勾多个 = 多班联考，实时展示去重后总人数）；切换“指定学生”可勾选单个/若干学生（个人练习、补考）。
  3. **名称**：自动按 `稿件名 · 班级/人数` 预填，通常无需修改。只有这一个名称输入框，对应 `AssessmentSession.name`；`Assessment.title` 自动取稿件标题，不让教师填写。
- 提交按钮与成功提示随类型变化（“布置考试”/“考试已布置”）。
- 列表行菜单 `⋯` 与详情页提供 **“再布置给其他班级/学生”**，静默复用 `POST /assessments/{id}/sessions`。

### 6.3 场景自适应的“任务详情页”（`/assessments/sessions/[id]`）
- **成绩册 Tab**：
  - 单班 / 个人任务：保持干净矩阵录分表；
  - 多班联考（`group_labels.length > 1`）：表头自动浮现 **“按班级筛选”** 下拉框。
- **学情诊断（题目统计 + 知识点诊断）**：
  - 多班联考时，顶部自动展示 **“各班对比”** 卡片（各班均分、满分率、已评人数），支持切换按全员或单个班级查看薄弱点，并针对全员或特定薄弱班一键生成巩固卷。

### 6.4 “班级与学生”页（`/rosters`）
- 页面首先用来**看学生**，其次才是维护名单。采用 Template B 左右分栏：左侧选“全部学生 / 未分班 / 某个班级”（窄屏收成下拉），右侧只列所选范围的学生，点整行进入学生详情。当前班级写入 `?class=`。
- 主操作只有 **“添加学生”**，弹窗内三种方式：粘贴名单（默认，可直接从 Excel 复制两列）、从已有学生中选、单个添加，都直接加入目标班级（默认当前班级）。学号已存在时沿用原档案，姓名不一致须提示。
- 成员增减即时生效，“移出本班”可撤销，不设“勾选成员 → 保存”的编辑态。修改、删除、改名等低频操作收进行尾和班级标题旁的“⋯”。
- 还没有班级和学生时只引导一步“新建班级”，建好后自动打开“添加学生”。
- 点击学生姓名进入学生详情（`/rosters/students/[id]`），分两个平级 Tab：**“学情”**（默认，跨场次知识点与成绩走势，见 §7.10）与 **“错题本”**（`?tab=mistakes`，跨题库订正清单，可按状态筛选）。两个 Tab 共用题库筛选（选项为查看者可访问的全部题库），并可一键生成个人巩固练习。
- 学情里有失分的知识点可点击，切到错题本并只看该知识点的错题（`?tab=mistakes&kp=...`）。不计入错题本的题只在学情统计，因此可能没有对应错题，空状态须说明原因。
- 学情与错题本不拆成独立页面或导航入口：两者都针对同一个学生，个人巩固卷也同时用到两边的数据。

---

## 7. 关键决策

> 每项记录问题与当前决策；如需调整，先改本节再动代码。

### 7.1 跨空间引用稿件的快照可见性

- **问题**：`AssessmentVersion` 会把题面与评分标准冻结为快照。若允许引用“操作人个人可读”的稿件布置到团队空间，团队内其他成员（含 `viewer`）即可通过快照看到原本无权查看的内容，绕过组稿授权、W3 不变量与 `restricted_node_ids_for_viewer` 脱敏。
- **决策**：布置时要求稿件对**目标空间受众**可读：
  - 目标为个人空间（`owner_type == 'user'`）：操作人可读即可。
  - 目标为团队空间（`owner_type == 'team'`）：稿件须归属该团队，或该团队作为协作者被授予（`CompositionGrant`）读权限。团队成员对稿件所引用内容的可读性已由组稿侧不变量在建稿 / 添加团队协作者时保证，布置时不重复校验。
  - 不满足时返回 `409`，前端提示“请先将稿件共享给该团队”。
- 冻结后的快照不再随稿件授权变化回收，属于预期行为（与快照不可变语义一致）。

### 7.2 跨题库错题本的可见性

- **问题**：`StudentMistake` 引用活的 `questions` 行。教师失去某题库权限后，错题本仍可能展示该题库题目。
- **决策**：
  - 读取错题本时按 `viewer_accessible_subjects(db, viewer)` 过滤 `questions.subject_id`；不可见条目不返回明细，仅在响应中附带 `hidden_count`，前端展示“N 道题因无题库权限已隐藏”。
  - 生成巩固卷（个人 / 班级 / 场次）时同样跳过不可见题目。
  - `AssessmentItem.source_question_id` 为空的条目（稿件内自建、未入库的题）**不沉淀**为错题，仅在成绩册与题目统计中体现。

### 7.3 团队删除与归属转移

- **问题**：`owner_id` 无数据库外键；若删除团队时不检查，名下的学生、班级、评测会成为孤儿数据。
- **决策**：
  - [delete_team](../../backend/app/services/team_service.py) 的“仍有内容”检查除组稿与文件夹外，还包括 `students`、`classrooms`、`assessments`，任一存在即返回 `409 TEAM_HAS_CONTENT`。
  - 当前**不提供**评测 / 名册的归属转移能力（后续按需对标 `transfer_composition` 单独立项）。
  - 用户删除沿用现有用户删除流程对个人空间组稿的处理口径，没有特殊逻辑。

### 7.4 团队 editor 的名册权限粒度

- **问题**：模型中没有“班级负责人”字段，无法实现“editor 只管自己班”。
- **决策**：当前团队 `editor` 可维护**团队全部**班级与学生（§4 表格已同步）。若后续需要按班授权，再增加 `Classroom.owner_user_id`（或班级成员角色表）并在 `assessment_authz.py` 中细化。

### 7.5 多态受众的去重与分组规则

- **决策**：
  - 展平顺序：先按请求中 `classroom_ids` 的顺序逐班展开，再追加 `student_ids`。
  - 同一学生命中多个班级时，`source_classroom_id` / `group_label` 取 **`classroom_ids` 中第一个**命中的班级。
  - 仅通过 `student_ids` 加入、且未被任何所选班级覆盖的学生：`source_classroom_id` 与 `group_label` 均为 `NULL`。
  - 筛选键保持 `group_label`：同一场次内班级名在同一时刻按 `UniqueConstraint(owner_type, owner_id, name)` 冻结，场次内唯一，且班级删除后仍可筛选；`NULL` 分组通过 `?ungrouped=true` 筛选，前端显示为“未分班”。

### 7.6 `purpose` 与 `settings` 的最小契约

- **问题**：若各类任务除名称外无行为差异，“自动套用默认规则”无实质内容；`settings` 也容易沦为任意 JSON。
- **决策**：
  - `settings` 由 Pydantic 模型 `AssessmentSessionSettings`（`extra="forbid"`）校验，其中三项**只控制错题本（订正清单）的沉淀**，不影响成绩册与任何学情统计（见 §7.10）：

| 字段 | 类型 | 含义 | 默认 |
| :--- | :--- | :--- | :--- |
| `record_mistakes` | `bool` | 本任务是否沉淀错题 | `true` |
| `mistake_threshold` | `Decimal`，`(0, 1]` | 单题得分率**低于**该值才记为错题，由教师在布置时输入 | `1.0`（未满分即记） |
| `mistake_excluded_item_keys` | `list[str]` | 不计入错题本的条目（`AssessmentItem.item_key`），由教师逐题勾选，如作文、开放探究题 | 见下方“默认勾选规则” |

  - 考试的 `attempt_limit` 默认为 `1`，作业不限。不需要沉淀错题的作业（如随堂练习），布置时关闭“计入错题本”即可。

  - **默认勾选规则（由教师决定，系统不写死分值线）**：题型无法区分作文与数理解答题（二者均为 `free_response`），各学科大题分值也差异很大，因此是否计入错题本交给教师：
    - 布置弹窗“更多设置”列出全部条目及“计入错题本”勾选框，**默认全部勾选**；
    - 仅来源题目带有“作文”“写作”标签的条目默认不勾选；
    - 提供快捷操作：教师输入分值 N，一键取消“分值 ≥ N 的解答题（`free_response`）”的勾选；
    - 错题阈值 `mistake_threshold` 以百分比输入框呈现（默认 100%）。
  - **错题判定规则**（`learning_record_service.sync_participation`）：仅当 `record_mistakes == true`、条目不在 `mistake_excluded_item_keys` 中、且 `score / max_score < mistake_threshold` 时，学习记录标为错题。错误次数与最近得分由学习记录推导，改分、清空分数后随之更新；`StudentMistake` 只保存掌握状态与备注。
  - **生效时机**：三项错题相关设置在录入第一个分数之前可改（`grading_status == 'not_started'`）；首次录分或导分会自动进入 `in_progress` 并锁定设置，避免已沉淀的错题与设置不一致而需要回溯重算。
  - 后续新增行为项（如是否公布答案、在线作答限时）一律以字段形式加入 `AssessmentSessionSettings`，禁止写入未声明的键。

### 7.6.1 批改流程简化

- **不再需要手动“开始评分”**：布置后即可直接录分或导入 Excel；第一笔成绩写入时，任务自动从 `not_started` 进入 `in_progress`（事件 `grading_started`，`payload.auto = true`）。`POST .../grading/start` 仅为兼容保留，界面不再展示。
- **统计与定稿解耦**：题目统计、知识点诊断、分班对比、错题本、个人学情都随每次录分实时更新，统计页标注“已完整录分 x / y 人”。
- **“完成批改”（`finalize`）**：只做两件事——校验应考学生已全部录完分（缺席 / 请假 / 未交除外）、把成绩锁为只读；为后续“向学生公布成绩”预留节点。
- **可撤销**：有录分权限的人可“重新打开批改”（`POST .../grading/reopen`，`finalized → in_progress`），用于录错、申诉改分；每次重开记录 `grading_reopened` 事件（操作人、时间）。错题设置保持锁定。
- 界面状态文案：未录分 / 录分中 / 已完成批改。

### 7.7 布置入口的“一键自动定稿”

- **问题**：从组稿编辑页布置时自动定稿，会静默生成新的 `CompositionVersion`。
- **决策**：未定稿时弹出确认（“将先把当前稿件定稿为 vN，再进入布置”），确认后定稿并进入布置；布置弹窗内始终展示所引用的定稿版本号。

### 7.8 名册按空间隔离的取舍

- **说明**：同一位真实学生在个人空间与团队空间需分别建档，两边错题本互不合并。这是“名册归属空间”的直接代价，当前**接受**；跨空间学生合并不在当前范围内。

### 7.9 巩固卷的默认落点

- **决策**：巩固卷默认生成到**所属任务的空间**（团队任务 → 该团队空间，并走团队组稿的 W3 校验）；若操作人在该团队无写权限（`viewer`），则回落到操作人个人空间。个人错题本生成的巩固卷同理，按学生所属空间决定。

### 7.10 错题本与学生个人学情分离

- **问题**：若错题本同时承担“订正清单”和“个人学情档案”两个职责，按 §7.6 排除作文等条目后，单个学生跨场次的薄弱点（如“连续三次作文低于 30 分”）会从个人视角消失。场次级学情（题目统计、知识点诊断、分班对比、场次巩固卷）直接从成绩聚合，不读错题本，因此不受影响。
- **决策**：拆分为两个数据源：

| 职责 | 数据源 | 受 §7.6 错题设置影响 |
| :--- | :--- | :---: |
| 错题本（订正清单：需要重做原题直到掌握） | 学习记录中标为错题的部分 + `StudentMistake`（掌握状态与备注） | ✅ |
| 学生个人学情（长期薄弱点与趋势） | 该学生的全部学习记录 | ❌（全部条目计入） |

- **接口**：`GET /api/v1/students/{student_id}/learning-profile?subject_id=...&purpose=...&from=...&to=...`，返回：
  - `knowledge_points`：按知识点的累计得分率、涉及题数、最近一次得分率，按得分率升序；
  - `sessions`：每个场次的总得分率时间序列（成绩走势）；
  - `items_by_type`：按 `item_type` 的得分率；并单列 `free_response` 条目（如作文）的逐次得分率曲线；
  - `hidden_count`：因无题库权限被过滤的条目数（口径同 §7.2）。
- **口径**：
  - 只读学习记录（`learning_records`），由成绩推导并在同一事务内更新，见 [learning-architecture.md](./learning-architecture.md) §6.2。
  - 默认统计全部 `purpose`（考试、作业做错的题都反映学习情况）；可用 `purpose` 参数筛选。这与错题本口径独立：`record_mistakes = false` 只影响订正清单。
  - 每个作答条目取最新一版评分。知识点取条目自己的标注，没有标注时取所关联题目的。
  - 知识点归属题库，跨题库时按 `subject_id` 分组返回；题目可见性过滤同 §7.2。
- **个人巩固卷配题**：`POST /students/{student_id}/remedial-composition` 的候选题由两部分合并：错题本中 `active` / `practicing` 的原题 + 个人学情中得分率低于阈值的薄弱知识点补充题。作文这类不适合重做原题的条目，由其关联知识点补充同类题。
- **前端**：学生详情分为两个 Tab —— **“学情”**（默认；知识点排行 + 成绩走势 + 按题型 + 大题逐次得分）与 **“错题本”**（订正清单与状态流转）。

### 7.11 学生与班级的修改和删除

- **问题**：学生和班级会被历史作业、考试引用，随意删除会让成绩失去归属。
- **决策**：
  - 学生只要被布置过作业或考试（存在 `AssessmentParticipation`，不论是否录分）就不能删除，返回 `409 assessment.student_has_records`；不再带的学生应移出班级。从未布置过的学生可以直接删除。
  - 删除班级只解除成员关系，学生档案和历史成绩都保留。
  - 修改姓名、学号或班级名不影响已布置的作业和考试，它们继续显示布置时冻结的快照；界面在修改弹窗里说明这一点。
  - 班级成员按单条增减，不提供整体替换接口，避免两位老师同时编辑时互相覆盖。

### 7.12 缺席、请假与未交

- **问题**：布置时所有学生默认出席。没有标记入口时，只要有一人没来或没交就无法完成批改；用 0 分代替又会污染统计、学情与错题本。
- **决策**：
  - 缺席、请假与未交的学生不需要录分，不计入任何统计与学情，也不参与 AI 建议分的一键确认；作业列表的录分进度以应评人数（`gradable_participant_count`）为分母。
  - 已有分数的学生也可以标记：成绩历史保留，本次的学习记录与错题随之移除；改回出席时按现有成绩恢复。
  - “未交”表示参加了但没交，与缺席分开记录。收到该学生的答卷后自动改回出席；缺席与请假由老师判断，不自动更改。
  - 完成批改后锁定，需先重新打开批改。每次修改记录 `attendance_changed` 事件。
  - 手机收卷页只显示出席状态，不提供修改：收卷凭证只用于查看名单和上传照片。

---

## 8. 范围与后续规划

当前支持线下录分，以及拍照收卷、人工与 AI 辅助批改。以下能力尚未实现或仅部分实现，模型层预留了扩展点（如 `students.user_id`）。`assessment_responses.answer_payload` 目前记录 AI 识别并经老师确认的作答，见 [assessment-grading.md](./assessment-grading.md) §4.9：

- **学生端与自动判分**：学生独立登录、在线答题页面、基于 `AnswerSpec` 的客观题自动判分。
- **阅卷批改**：以人工阅卷为主干，支持拍照、扫描件等多种方式收答卷；规则判分与 AI 只提供建议分，经老师确认后计入成绩。首期（手机扫码、按学生拍照收卷，AI 建议分）与整叠收卷（扫描件与连拍，AI 分卷）已实现；按题批阅待做，答题卡为可选项，架构与计划见 [assessment-grading.md](./assessment-grading.md)。
- **不建题库也能布置**：已实现，平时作业只填题号即可布置，设计见 [learning-architecture.md](./learning-architecture.md) §4。
- **学生端、自主刷题与 AI 教学**：分层、边界与演进顺序见 [learning-architecture.md](./learning-architecture.md)。

明确不做教务 ERP 类功能：排课、考勤、跨校成绩排名、家长端小程序等。
