# 题库与组稿归属：学科更名为题库，组稿归属到人与团队

关联：#31（跨题库组卷）

## 背景

### 问题定义

现在所有数据都挂在“学科”（`subjects`）下，组稿（`compositions` / `folders`）也是。`subject_id NOT NULL`，服务层有十余处 `question.subject_id != comp.subject_id` 校验，只能从一个学科选题。

用户按年级或教材建了多个“学科”（如“七上数学”“八上数学”），实际把它们当作**题库**使用。复习卷、跨年级卷需要从多个题库选题，现在只能分别组卷、导出后手工拼接（#31）。

另一个问题是共享语义：`scope_type=shared` 的组稿实际是“该学科全体成员可见”。卷子是人和教研组的产出，不属于题库。等组稿能跨题库，“共享给某学科”就没有意义了。

### 现有能力

- `Subject` 已承载完整的题库语义：题目、材料（stimulus）、知识点、标签/标签分类、媒体、Prompt、学科设置、成员角色（`subject_members`，viewer/editor/manager）都与它强关联。
- 权限内核 `app/core/permissions.py` 的 `can(user, perm, subject_id=..., resource=None)` 预留了资源级判定入口。
- 题目可见性：`visible_questions_filter` / `is_question_visible`，规则是“可访问题库内，且公开或自己创建”。
- 组稿已有私有内容检查：`ensure_private_items_allowed` 禁止私有题进入共享空间，并覆盖定稿版本；支持 `publish_private` 一键公开自己的私有题。
- 组稿节点冻结题面快照，`question_id` / `stimulus_id` 是指向源题的引用。

## 目标

1. 界面上把“学科”统一改称**题库**。数据层和 API 仍沿用 `subject`，不做破坏性改名。
2. 题目、材料、知识点、标签、媒体、成员继续与题库强关联，本方案不改变这部分。
3. 组稿和文件夹归属于**人或团队**，不再归属题库。
4. 共享支持两种方式，可以同时使用：
   - 归属团队，团队成员按团队角色访问；
   - 对单份组稿添加**协作者**（个人或团队），按授权角色访问。
5. 组稿可引用当前用户能读取的任意题库中的题（解决 #31）。
6. **严格快照策略**：组稿内引用的每一项来源内容，组稿受众中的每个人都必须能读取。
7. 前向兼容：归属和授权都使用 `principal_type + principal_id` 形态，将来扩展到机构、班级等主体或题库授权团队时，不需要再迁移组稿。

### 非目标

- 题目跨题库共享或移动、跨题库查重（查重仍按题库）。
- 题库级的“学科”分类（如把“七上数学”“八上数学”归到“数学”）。见“后续演进”。
- 动态 RBAC、自定义角色。

## 已确认的决策

| 项 | 决定 |
| --- | --- |
| 改名深度 | 本期只改**界面文案**（中文“学科”→“题库”）。表名、API 路径、MCP 参数保留 `subject`，文档注明 subject = 题库 |
| 规划范围 | 出全量改进计划（本文），分期落地 |
| 共享模型 | **团队归属 + 单份协作者**两者都支持；协作者**不可再分享**（仅组稿 owner 可管理授权） |
| 团队权限 | 任意已登录用户均可创建团队（创建者成为 manager）；团队角色含 `viewer` / `editor` / `manager`（与题库角色同构） |
| 来源不可读 | **严格**：受众中任一成员读不到某来源题，该题就不允许进入组稿，相关的分享和移动操作也被拒绝；历史共享组稿中后改为私有的题升级后按严格策略脱敏 |
| W3 快捷修复 | 拉人进团队因缺少题库权限触发 W3 时，若操作人是对应缺失题库的 manager，支持一键补授该题库 `viewer` 权限 |
| 迁移策略 | 单版本一步到位迁移（不做双写与兼容路由），依靠迁移前自动备份与迁移测试兜底 |

## 术语

| 界面 | 代码/数据 | 含义 |
| --- | --- | --- |
| 题库 | `Subject` / `subject_id` | 题目及其知识点、标签、成员的容器 |
| 团队 | `Team`（新增） | 一组用户，用于共享组稿 |
| 归属者 | `owner_type` + `owner_id` | 组稿或文件夹的拥有者：某个用户或某个团队 |
| 协作者 | `CompositionGrant`（新增） | 单份组稿上额外授权的用户或团队 |
| 受众 | Audience（运行时计算） | 能看到某份组稿的全部非超管用户 |
| 主题库 | `default_subject_id` | 组稿的默认题库：选题器默认值、AI 上下文、导入来源。**不是约束** |

## 数据模型

### 新增

```text
teams
  id, name(255), description(500)?, created_by, created_at, updated_at, deleted_at?,
  member_revision Integer        -- 成员变更时 +1，用于并发校验（见“并发”）
  legacy_subject_id → subjects?  UNIQUE  -- 迁移创建的“题库共享团队”映射（实时派生题库成员），普通团队为 NULL

team_members
  id, team_id → teams (CASCADE), user_id → user (CASCADE),
  role String(20)  -- viewer / editor / manager，应用层校验（与 subject_members 同一惯例）
  created_at
  UNIQUE(team_id, user_id)

composition_grants
  id, composition_id → compositions (CASCADE),
  principal_type String(20)  -- user / team
  principal_id   Integer     -- 多态，无 DB FK；服务层校验存在性
  role String(20)            -- viewer / editor
  created_by, created_at
  UNIQUE(composition_id, principal_type, principal_id)

composition_sources                  -- 持久授权事实表（记录快照捕获时的授权状态，复制/定稿时继承，不可随意丢弃）
  id, composition_id → compositions (CASCADE),
  holder_type String(20)   -- node / version
  holder_id   String(64)   -- 节点 ID 或版本 ID
  source_type String(20)   -- question / stimulus / media
  source_id   Integer
  source_revision Integer? -- 快照对应的来源修订；media 为 NULL（资产内容不可变）
  subject_id  Integer      -- 捕获时来源所属题库
  is_restricted Boolean NOT NULL DEFAULT false -- 捕获时来源是否为私有（显式标记，避免 created_by 为 NULL 时误判公开）
  restricted_to_user_id Integer?               -- is_restricted=true 时的作者 ID；未知作者为 NULL（默认拒绝非超管读取）
  INDEX(composition_id), INDEX(source_type, source_id), INDEX(subject_id)
```

`composition_sources` 按“持有者（节点或定稿版本）× 来源 × 修订”持久记录**快照捕获时**的授权事实，有两个作用：

- 严格校验和“成员变动影响哪些组稿”都能用 SQL 完成，不用扫节点 JSON；
- 判定依据是快照被捕获时的状态，而不是来源**当前**的状态（见“不变量 I”）。

**依赖记录跟随冻结内容，不跟随修订号**。`source_revision` 表示节点 `content` 实际冻结的那一版，只有在**改写冻结内容**的路径中才更新（同步、整卷导入、新加节点）。`acknowledge_question_updates` 只把节点的 `question_revision` 改成最新，冻结内容不变，所以**不更新依赖记录**。存在 `is_restricted = true` 的记录时，“确认更新”返回 422 `composition.sync_required`，必须做一次真正的同步，否则私有时期的旧内容会借“确认”变成可分享。

**媒体依赖**：凡是草稿节点 `content` 或定稿版本快照（含历史快照中的 `snapshot.nodes[].question` 等各版本可渲染字段）中出现的 `asset:<id>`，都按 `source_type='media'` 登记依赖，`subject_id` 为资产所属题库。登记范围包括：
- 题目快照中的图片（草稿与各历史版本格式）；
- `rich_text` / `heading` 块里粘贴的图片；
- `edit_question_node` 本地改题后新增的图片。

非 `content` 用途的资产（头像、个人私有上传）不能出现在组稿中，W1 直接拒绝。这样一来，媒体的可读性也纳入了不变量 I，跨题库的团队成员不会看到裂图。

所有会写入节点或版本的路径都必须在同一事务内维护该表（`duplicate_composition` 与 `finalize_version` 直接**继承**原节点的捕获时授权记录，不重新按来源当前状态推断）：
- `replace_nodes`、各类同步、`edit_question_node`、`acknowledge_question_updates`（只校验，不改依赖记录）；
- `duplicate_composition`（继承可读节点的依赖记录）；
- `finalize_version`（继承当前节点的依赖记录，并登记版本快照中的媒体依赖）；
- 整卷导入；
- 恢复删除（重新校验 W1/W2）。

由测试保证：任意写路径执行后，表中记录的来源集合与节点/版本内容一致，且捕获时授权事实不丢失。

### 修改

| 表 | 变更 |
| --- | --- |
| `compositions` | `scope_type` → `owner_type`（`user` / `team`）；`owner_id` 改为 NOT NULL，并**删除指向 `user.id` 的外键**（改为多态，见下）；`subject_id` 更名为 `default_subject_id`，改为可空；索引改为 `(owner_type, owner_id)` |
| `folders` | 同上（`owner_type` + `owner_id`，删除用户外键）；去掉 `subject_id`；父子文件夹的归属必须一致（服务层保证） |
| `composition_versions` | `subject_id` 改为可空（保留历史值，新版本写入 `default_subject_id`） |
| `composition_nodes` | 不变。来源题库由 `question_id` / `stimulus_id` 反查，快照内容不变 |

删除原有的 `ScopeType` 枚举。

**多态归属的完整性**：`owner_id` 和 `principal_id` 不建 DB 外键，由服务层保证引用的用户或团队存在。

- ORM 的 `Composition.owner` 改为两个只读关系：`owner_user` 和 `owner_team`，通过 `primaryjoin` 加 `owner_type` 条件实现。
- 删除约束：
  - **删除团队**：团队只做软删除；仍拥有**未删除或软删除**组稿、文件夹的团队不能删除（409，需要先转移或彻底清理）；删除团队时在同一事务内同步撤销该团队作为协作者的全部 `composition_grants`；
  - **删除用户**：现在的 `DELETE /users/{id}` 直接调用 `crud_user.user.remove`。由于多态 `owner_id` 与 `composition_grants` 移除了 DB 外键，硬删除用户前必须在服务层显式检查并拒绝仍被组稿/文件夹归属或协作者授权引用的用户（409），避免留下无主组稿或悬空授权；其余外键引用维持现状。
    - 有内容的用户：改为提供“停用”，即禁止登录、从团队中移除、撤销授权和 API key。停用后，归属该用户的组稿留在原处，只有超管能按 ID 访问。
    - 如需移交，由超管显式执行 `transfer`，受 W2 约束：在私有状态下捕获、只对该用户开放的内容不能转给他人，必须先删除这些节点或对应的定稿版本。
    - 停用属于用户管理的增量功能，可以和 P2 一起做。没有停用功能之前，删除用户的行为保持现状。
  - **删除题库**：沿用现状，仅允许删除无题库内容（题目、材料、媒体等外键引用为空）的空题库；此外：
    - `compositions.default_subject_id` 与 `composition_versions.subject_id` 设为 `ON DELETE SET NULL`；
    - 若存在 `teams.legacy_subject_id = subject_id` 的关联题库团队，服务层拒绝删除（409，提示先将该团队“转为独立团队”或转移/清理其组稿），避免清空 `legacy_subject_id` 后派生成员瞬间归零；
    - `composition_sources.subject_id` 不建级联删除（保留历史来源题库标识，便于读时脱敏与审计）。

## 访问控制

### 组稿角色

`composition_role(user, comp) -> None | viewer | editor | owner`，取以下各项的最大值：

1. 超管：`owner`。
2. `owner_type=user` 且 `owner_id=user.id`：`owner`。
3. `owner_type=team` 且用户是该团队成员：团队 manager → `owner`，editor → `editor`，viewer → `viewer`。
4. `composition_grants` 命中用户本人，或命中用户所在团队：取授权的 `role`。

| 动作 | 所需角色 |
| --- | --- |
| 查看、导出、查看版本与时间线 | viewer |
| 编辑节点、同步题目、定稿、改标题与设置、复制 | editor |
| 删除与恢复 | 用户归属：owner；**团队归属：editor**（与现状一致：今天学科 editor 就能删共享组稿） |
| 管理协作者、转移归属 | owner |

**超管不扩大可见范围**：今天超管在列表中只能看到共享组稿和自己的个人组稿，`_resolve_scope` 把 personal 固定为当前用户。新方案下 `composition_role` 对超管返回 `owner`，只用于**按 ID 访问**时的判权（与今天按 ID 的行为一致）。`GET /compositions` 不会为超管列出他人的个人组稿，也不会列出他不是成员的团队组稿。如果以后需要“全站组稿”管理视图，另做一个带审计的管理端点。

入口统一为 `permissions.can(user, perm, resource=comp)`。组稿能力从 `Scope.SUBJECT` 改为资源级判定（`Authz.CUSTOM` 或新增 `Scope.RESOURCE`）。`load` 先于 `authorize` 的约定保持不变：无角色返回 404。

**目标归属的写权限**单独检查，来源可读性检查不能代替它：

- 创建或复制到 `(user, X)`：只能是本人，即 `X = actor.id`。超管可以指定其他人。
- 创建或复制到 `(team, T)`：操作人必须是团队 T 的 editor 或以上。
- 转移归属：操作人必须是原组稿的 owner，**并且**对目标归属有上述写权限。
- 授予协作者：操作人必须是组稿 owner。被授权的用户必须处于**启用状态**、被授权的团队必须**未软删除**，无需对方同意。
- **超管降级**：超管不计入 `Audience(C)`，当超管被降级为普通用户时，其作为团队成员或被授权方加入的组稿受众会实际扩大；降级接口按 W3 触发受众校验（或记录审计并在读时脱敏兜底）。

文件夹与组稿归属一致性：`owner_type=user` 只有本人可见；`owner_type=team` 对团队成员可见，editor 及以上可增删改。创建、复制、编辑或转移组稿时，若指定 `folder_id`，必须校验该文件夹未删除且 `(owner_type, owner_id)` 与组稿完全一致；转移归属时，必须原子地指定目标主体的合法 `folder_id` 或置空移至根目录。协作者共享的组稿不进入对方的文件夹树，出现在“与我共享”列表中。

### 团队

- 团队 manager 可管理成员和团队信息；超管可管理全部团队。
- **关联题库的团队**（`legacy_subject_id` 非空，由数据迁移自动创建）：成员**不单独存储**，由 `subject_members(legacy_subject_id)` 实时派生，角色同名映射（viewer/editor/manager）。这样题库新增或移除成员时，共享组稿的可见范围与升级前完全一致。
  - **新创建的题库永远不自动创建关联团队**；这类团队仅作为历史共享组稿的迁移产物存在。
  - 这类团队在界面上标为“题库共享区”，附简短说明（为何成员只读），成员列表链接到题库成员管理。
  - 题库 manager 可以执行“**转为独立团队**”：把当时的成员复制到 `team_members`，并清空 `legacy_subject_id`。该操作不可逆，需要确认。
  - 派生成员天然具备**该题库**的读权限。但如果这类团队的组稿引用了其他题库的题，给题库 S 加成员就可能违反不变量 I，所以 `subject_members` 的写入也属于 W3（见“写时校验”）。组稿全部只引用本题库内容时，这项检查不会拦截。
- **创建团队**：任意已登录用户均可创建团队，创建者自动成为该团队的 `manager`。团队角色包含 `viewer` / `editor` / `manager`（与题库角色同构）。

### 审计日志

团队与组稿归属相关的权限敏感操作统一写入全局 `activity_log`（与现有题库成员变更日志同口径）：

- 团队创建、软删除、成员增删与角色变更、关联题库团队“转为独立团队”；
- 组稿归属转移（`transfer`）、协作者授权增删改。

## 严格快照策略

### 不变量

定义：

- `Audience(C)`：归属用户，或归属团队的全部成员，加上所有授权主体展开后的用户。超管不计入。
- `Deps(C)`：`composition_sources` 中该组稿的全部记录，包括当前节点和**全部定稿版本**的记录，也包括来源已软删除的记录，因为冻结快照仍会暴露其内容。
- `Readable(u, d)`，`d` 为一条依赖记录：
  - `u` 在 `d.subject_id`（**捕获时**的题库）有成员关系；
  - 并且 `d.is_restricted == False`，或（`d.restricted_to_user_id` 非空且等于 `u`）。（当 `is_restricted == True` 且 `restricted_to_user_id IS NULL` 时，作者未知，对所有非超管用户均不可读。）

判定依据**捕获时**的授权事实，而不是来源的当前状态。原因：私有题的旧修订被冻结进快照后，即使作者改写内容并公开新修订，旧快照中从未公开过的内容也不能因此变成可分享。只有把节点同步到新的公开修订，生成新的依赖记录，才能解除限制。定稿版本中的记录永远不变。

**不变量 I**：`∀ d ∈ Deps(C), ∀ u ∈ Audience(C): Readable(u, d)`

推论：

- 在私有状态下捕获的内容，只能存在于受众恰好是创建者本人的组稿中（个人归属，且没有协作者）。这是现有“私有题不进共享空间”规则的一般化，替换 `ensure_private_items_allowed` 中按 scope 的判断。
- 跨题库的公开题，要求受众中的每个人在这些题库里都有成员关系。

判定方式（SQL）：

1. 题库缺口：`Audience(C) × distinct(Deps(C).subject_id)` 中，缺少 `subject_members` 记录的 `(user, subject)` 对。
2. 私有缺口：`Deps(C)` 中 `is_restricted = true` 且（`restricted_to_user_id IS NULL` 或 `Audience(C) ≠ {restricted_to_user_id}`）的记录。

### 写时校验（会改变来源或受众的操作）

| # | 操作 | 违反时 |
| --- | --- | --- |
| W1 | 增加或替换节点、同步或编辑题目、复制组稿、定稿、恢复、整卷导入成组稿 | 422 `composition.source_not_readable` |
| W2 | 创建到团队、转移归属、添加协作者（用户或团队） | 422，同上（替代 `COMPOSITION_PRIVATE_ITEMS_IN_TARGET`） |
| W3 | 向团队添加成员（该团队拥有组稿，或被授权为协作者）；**也包括**给题库 S 添加成员或提升角色（`PUT /subjects/{S}/members/{user}`）——只要存在 `legacy_subject_id = S` 的关联题库团队，就等于给该团队添加成员 | 422 `team.member_lacks_source_access`，列出受影响的组稿和缺失的题库；若操作人对全部缺失题库均拥有 `manager` 权限（或超管），支持带 `grant_missing_bank_viewer=true` 在同一写事务内一键补授缺失题库的 `viewer` 角色。**闭包要求**：补授题库权限可能同时把该用户纳入对应题库的关联团队，服务端必须对补权后受影响的全部关联团队一并计算并校验 W3 闭包（若有二级缺口则整体回滚并返回完整缺口，避免绕过或循环死锁） |

**错误详情同样按权限脱敏**：
- 只有操作人当前 `Readable` 的来源才返回内容预览；
- 其他来源只返回 `id`、所属题库名、`reason`（`private` / `no_bank_access`）；
- 缺口用户只列出操作人有权看到的用户名（团队成员、题库成员），其余只给计数。

私有题仍支持 `publish_private`：仅限本人创建的私有题一键公开，沿用现有逻辑。公开后需要**同步节点**生成新的依赖记录才能通过校验；在同一请求内，由服务端对受阻节点自动同步。

**这是一处行为变化**：定稿版本中的依赖记录不可变，所以只要某个定稿版本在私有状态下捕获过内容，`publish_private` 加上 `transfer` 仍会失败。现在的 `move_composition_to_shared` 会把版本一起放行，因为它只检查来源**当前**是否私有。错误详情要标明受阻项属于哪个版本（`holder_type=version`、`version_no`），界面引导用户“删除该定稿版本”或“复制为新稿（不含历史版本）”。这一项列入兼容清单。

### 并发

W1–W3 可能并发执行，各自检查时都通过，合起来却破坏不变量 I。例如一个请求加入跨库题，同时另一个请求给团队加入新成员。规则如下：

- 所有 W 操作在同一事务内：
  1. **最先加锁，避免旧快照**：在 MySQL 默认 `REPEATABLE READ` 隔离级别下，若锁前已有普通 `SELECT`，锁后再普通 `SELECT` 仍会看到旧快照。因此写事务必须先按全局 ID 升序锁定涉及的团队行（归属团队、被授权团队、快捷补权涉及的关联团队），MySQL 用 `SELECT ... FOR UPDATE`（并对随后读取成员、授权、题库成员的查询使用当前读 `FOR SHARE`/`FOR UPDATE`）；SQLite 用 `BEGIN IMMEDIATE` 串行化写事务（具体做法见下）；
  2. 再锁定组稿行（现有 `_guarded_write` 的 revision 检查）；若锁后发现锁集合发生变化（如并发新增了授权团队），回滚重试；
  3. 然后计算最新受众与依赖，完成写入。
- W3 成功后 `teams.member_revision + 1`。授权变更时组稿 `revision + 1`。
- 撤权类操作（R1–R4）不加锁，由读时脱敏兜底。

**SQLite 的实现要求**：`AsyncSession` 默认使用延迟事务（deferred `BEGIN`），第一条读语句就会开启事务。之后再升级为写锁时，不会等待 `busy_timeout`，而是直接返回 `SQLITE_BUSY`。所以：
- W 操作必须使用专门的写会话辅助函数，例如 `async with write_transaction(db)`；
- 在这个会话的**第一条语句之前**执行 `BEGIN IMMEDIATE`（通过 SQLAlchemy 的 `begin` 事件钩子，或在专用连接上设置 `isolation_level`）；
- capability 的 `load`、`authorize` 都放在这个事务内执行；如果已经在别的事务里读过，拿到锁之后要重新读取；
- 依赖链上的 `get_current_user` 读取用的是另一个会话，或者在进入写会话前已经结束，不能和写会话共用未提交的事务。

P3 需要专门测试：并发写入在 SQLite 下排队执行，不报 `SQLITE_BUSY`。

### 撤权不被阻止：读时脱敏兜底

以下操作属于收紧权限，出于安全考虑**必须总能成功**，因此可能让存量组稿违反不变量 I：

- R1 移除题库成员或降级为无权限
- R2 题目或材料由公开改为私有（不影响已捕获的依赖记录，但同步时按新状态捕获）
- R3 题目或材料被移到其他题库（如有此能力）
- R4 移除团队成员（只会缩小受众，不会违反 I，列在这里是为了完整）

兜底规则：

- **读时脱敏**：返回组稿详情、版本快照、错误详情，以及 `question-revisions`、题组更新状态等所有子资源接口时，对 `Readable(viewer, d)` 为假的节点，服务端去除冻结内容与来源变更信息（不暴露来源 ID、修订号或新增小题 ID），只返回占位信息（`restricted: true`，来源题库名、题型），前端显示“无权查看此题”。
- **导出不脱敏，直接拒绝**：草稿或版本中只要含有当前用户不可读的依赖，导出（包括下载、打包）返回 422 `composition.export_restricted`，并列出受限节点。不允许导出一份“缺了几道题”的试卷。
- 存在脱敏节点时，该用户不能**同步或编辑这些节点**，可以删除这些节点。
- **脱敏的作用范围**：
  - `question` 节点受限：同时去掉它的冻结内容、`props` 中的局部覆盖，以及所有 `source_question_node_id` 指向它的 `answer_item` / `answer_space` 中的内容覆盖（保留位置和分值）；
  - `question_group` 的材料受限：**整个题组**脱敏，包括材料和全部小题，因为小题离开材料无法理解，单独显示还可能泄露材料内容；
  - 题组中某道小题受限、材料可读：只遮挡这道小题；
  - `media` 依赖受限：去掉对应的 `asset:<id>`，换成占位，节点其余部分照常返回。
- 撤权操作的响应附带 `affected_compositions` 计数，用于提示。不做阻断。

**恢复路径**：删除当前稿中的受限节点后，当前稿可以继续编辑和导出。但定稿版本不可变，仍属于 `Deps(C)`，所以这份组稿依然不能再分享或转移。为此提供两种恢复方式：

- “**复制为新稿（不含历史版本）**”：只复制操作人可读的节点；
- 组稿 owner 可以**删除指定定稿版本**：删除前确认，记录组稿事件，连带删除该版本的依赖记录和媒体引用。

脱敏在 crud/service 的读出口统一处理，不依赖前端。

### 媒体

组稿不扩大媒体的可读范围。媒体的读取、列表、下载和打包导出继续按资源**所属题库**的成员关系授权，不把 `media_references` 当作授权依据。在不变量 I 下，组稿受众本来就是来源题库的成员，跨题库组稿不需要额外的媒体授权。

已知遗留问题（不在本期，单独立项）：私有题的图片目前对同题库成员可直接读取。读时脱敏只去除节点内容，不能阻止通过媒体直链读取，所以脱敏节点的媒体 ID 也不在响应中返回。

## API

### 新增

```text
GET    /teams                         我所在的团队（超管：全部）
POST   /teams
PATCH  /teams/{id}      DELETE /teams/{id}
GET    /teams/{id}/members
PUT    /teams/{id}/members/{user_id}  {role}       受 W3 约束
DELETE /teams/{id}/members/{user_id}

GET    /compositions?owner=me|team:{id}|shared-with-me&folder_id=&q=&default_subject_id=
POST   /compositions                  {title, owner_type, owner_id?, default_subject_id?, folder_id?}
GET|PATCH|DELETE /compositions/{id}
...    /compositions/{id}/nodes | versions | events | question-revisions | ...（与现有子资源一一对应）
POST   /compositions/{id}/transfer    {owner_type, owner_id, publish_private?}   受 W2 约束
GET    /compositions/{id}/grants
PUT    /compositions/{id}/grants      {principal_type, principal_id, role}       受 W2 约束
DELETE /compositions/{id}/grants/{grant_id}

GET|POST|PATCH|DELETE /folders?owner=me|team:{id}
```

### 导入相关

- `GET /import-tasks`：`subject_id` 改为**可选**。不传时返回操作人在全部可访问题库中的任务（`accessible_subject_ids`），不再回退到 `last_active_subject_id` 后报 400。传入时行为与现在一致。
- `POST /subjects/{subject_id}/paper-imports[/preview]`：题目仍然写入路径中的题库。“保存为组稿”改用 `owner_type`、`owner_id` 指定归属（不再接受旧的 `scope` 字段）。目标归属的写权限和 W1 都要检查。
- `auto_commit` 导入任务保存成组稿时，归属取任务创建者本人；如果任务创建时指定了团队，就用该团队，执行时重新检查写权限，失败则降级为本人，并在任务结果中注明。

### 移除项与错误码

- 移除旧端点 `/subjects/{subject_id}/compositions/*`、`/subjects/{subject_id}/folders/*` 以及 `move_composition_to_shared`（统一使用 `POST /compositions/{id}/transfer`）。
- 错误码：
  - 新增 `composition.source_not_readable`、`team.member_lacks_source_access`、`team.*`；
  - 移除 `COMPOSITION_QUESTION_OTHER_SUBJECT`；
  - `COMPOSITION_PRIVATE_ITEMS_IN_TARGET` 合并到 `source_not_readable`，用 `reason: private | no_bank_access` 区分。

### MCP 与站内 AI

- 工具名不变（`composition_*`），组稿相关工具移除 `scope_type`，改用可选的 `owner` 参数，`subject_id` 改为可选（用作默认题库）。工具描述用英文说明 `subject` 即 question bank。
- `app/ai/tools/compositions.py` 的 `_resolve_subject` 改为“`default_subject_id` → 会话当前题库”，只用于选题和上下文，不再做约束。
- 团队和协作者管理首期不暴露为 MCP 工具，登记到 `EXCLUDED_CAPABILITIES`。

### 媒体引用

`media_refs.sync_composition_refs(db, composition_id, subject_id)` 去掉 `subject_id`。登记时的校验改为“资源所属题库 ∈ `Deps(C)` 的题库，或资源由操作人上传到该组稿”。版本引用保持 `validate=False`。引用登记只用于回收，**不作为读取授权**（见“严格快照策略 → 媒体”）。

## 前端

### 题库上下文：从全局下放到“题库”导航组

现状：`useSubjectContext`（localStorage `currentSubjectId` → `last_active_subject_id` → 第一个学科）是**全局**上下文，选择器位于侧边栏顶部（`AppSidebar.vue` → `SubjectSelector.vue`），作用于整个应用。这带来两个问题：

- 组稿可以跨题库后，顶部仍然显示“当前：七上数学”，用户会误以为组稿也只限于这个题库。这也违反“同一件事只有一种表达”。
- 链接里不带题库。分享 `/questions?...` 后，对方打开看到的是**他自己**当前的题库。`imports/[id].vue` 只能先切换全局题库，再弹提示告诉用户“已切换”。

决定：**题库选择器改为“题库”导航组的组头，只作用于该组下的页面。**“大纲”组（知识点、标签）并入题库组。侧边栏结构如下：

```text
首页
导入
── 题库  [七上数学 ▾] ──      ← SubjectSelector 作为组头
   题目 · 材料 · 媒体 · 知识点 · 标签
── 组稿 ──
   我的 · 团队 A · 团队 B · 与我共享
```

- `lib/appNav.ts` 的 `AppNavGroup` 新增可选字段 `header: 'subject-selector'`。`library` 组改名为 `bank`，并吸收 `syllabus` 组的知识点和标签。`compositions` 组的条目改为动态生成：“我的”、按团队列出、“与我共享”。命令面板读取同一份定义。
- 侧边栏折叠成图标栏时，组头显示 `SubjectAvatar`，点击后展开题库菜单。
- `useSubjectContext` 及其 localStorage key 保留，只是作用范围收窄到题库组。旧数据不受影响。

### 各区域的上下文

| 区域 | 上下文 | 调整 |
| --- | --- | --- |
| 题目 / 材料 / 媒体 / 知识点 / 标签 | 当前题库 | 行为不变。URL 加可选参数 `?bank=<id>`：打开时如果与当前题库不同，**并且 `id` 在 `subjects` 列表中**（用户是成员），就自动切换并提示（沿用 `imports/[id].vue` 的做法）；不是成员时不切换，提示“无权访问该题库”，并从 URL 中去掉该参数。页面写入 URL 时总是带上这个参数，链接因此可以分享。没有该参数时使用当前题库（向后兼容） |
| 组稿列表与编辑器 | 归属者（我的 / 团队 / 与我共享） | 不读取 `currentSubjectId`。选题器有自己的题库切换，默认用组稿的 `default_subject_id`，没有时用当前题库。题目卡片的元信息行只在来源题库与主题库不同时显示题库名 |
| 导入队列 | 跨题库 | 列表显示所有可访问题库的任务；行内元信息带题库名；新增“题库”`FilterPill`（默认不筛选）。新建导入时在对话框里选择题库，默认当前题库 |
| 首页 | 跨题库 | “继续工作”改为按组稿归属列出。统计卡保持按题库统计，卡片标题处提供题库切换，默认当前题库。多题库汇总依赖 `dashboard_service` 改造，放在后续 |
| 试题篮 | 跨题库 | 按题库分组展示（`groupedBySubject`）。生成组稿用拆分按钮：主体“合并生成一份组稿”，▾“按题库分别生成” |
| AI 助手 | 跟随所在页面 | 题库页用当前题库；组稿页用组稿的 `default_subject_id`；其他页不传。`useGlobalChat` 不再固定读取 `currentSubjectId`，改由页面通过 `provide` 提供上下文 |
| 设置中心 | 分组 | `lib/settingsSections.ts` 的“个人 / 学科 / 系统”改为“个人 / 题库 / 团队 / 系统”。题库分区仍作用于当前题库，分区标题处显示题库名并允许切换；这是设置页里唯一显示题库名的地方 |

### 其他调整

- **改名**：只改 `zh-CN.json` 中的“学科”文案（包括 `subjectSelector.*`、引导页“创建第一个题库”、设置分区），然后执行 `pnpm i18n:sync`，交给 `翻译` agent，再执行 apply 和 check。en-US 统一用 “question bank”。`desktop_i18n.py` 和面向用户的后端提示一并修改。**i18n key、路由、文档路径不变**。题目数据、导出内容、Prompt 等内容语言不改。
- **组稿导航与路由**：用 `/compositions/me`、`/compositions/team/[id]`、`/compositions/shared-with-me` 替代 `/compositions/[scope]`。旧路由的重定向规则：
  - `/compositions/shared` → 当前题库对应的团队（`legacy_subject_id`），没有时 → “我的”；
  - `/compositions/personal` → “我的”；
  - `/compositions/{scope}/{id}[/versions/{n}]` → 按组稿 ID 跳到新地址。
- **组稿 Inspector**：“文稿”分段新增“归属”和“主题库”；新增“共享”分段，用于管理协作者和转移归属。违反 W2 时，在分段内列出受阻项和处理建议，不使用嵌套对话框。
- **团队管理**：设置 → 团队，采用模板 B 分栏（团队列表 + 成员）。删除成员用 `undoToast()`。关联题库的团队（“题库共享区”）成员列表只读，链接到题库成员管理，并提供“转为独立团队”，转换前用 `confirmAction()` 确认。
- **受限内容**：脱敏节点显示持久的 `StatusGlyph` 加“无权查看此题”（附来源题库名），`BlockMenu` 只提供“删除”。存在受限节点时，导出按钮仍可点击，点击后说明原因并提供“复制为新稿（不含历史版本）”。
- **单人模式降噪**：桌面个人版默认只有单个用户。当系统仅存在当前用户、且用户未加入任何团队也没有收到协作者共享时，侧边栏折叠/隐藏“与我共享”等协作入口（组稿区直接进入“我的”），避免给单人用户增加协作概念噪音；启用局域网共享或存在多用户/团队后自然展示。
- **规范与文档同步**：`docs/development/ui-guidelines.md` 中“当前学科只由全局选择器表达”改为本节的规则；同步更新中英文用户文档（`docs/` 与 `docs/en/` 下的 `subjects-and-tags.md`、`mcp.md`、`permissions.md`、`interface.md`、`desktop/upgrade.md`、`server/operations.md` 等）及 README。

### 前端分期

| 步骤 | 内容 | 依赖 |
| --- | --- | --- |
| U1（随 P1） | 改名；选择器下放到题库组头；“大纲”并入题库组；设置分组改名 | 无，纯前端 |
| U2 | 题库页 `?bank=` 深链；导入队列跨题库列表和题库筛选 | 后端导入列表支持不传 `subject_id` |
| U3（随 P5） | 组稿导航与路由、选题器跨库、试题篮合并、AI 上下文跟随页面、Inspector“共享”分段、受限内容渲染 | P3、P4 |
| U4（随 P2、P6） | 团队管理、与我共享 | P2、P6 |
| U5（后续） | 首页多题库汇总 | `dashboard_service` 改造 |

## 数据迁移

采用**单版本一步到位迁移**：直接切换为最终表结构，不保留旧列、不做双写、不设过渡版本，依靠迁移前自动备份与充分的迁移测试兜底。

**备份、回退与发布**：
- 桌面端（SQLite）：执行迁移前（无活跃写入时），使用 `sqlite3.Connection.backup()` 生成一致性在线快照 `app.db.bak-<revision>-<时间>`（避免直接拷贝主文件与 `-wal`/`-shm` 导致快照不一致），保留最近 3 份。迁移失败或需要回退到旧版本时，启动界面明确提示备份文件所在目录（如 `%APPDATA%\QuestionBank` / macOS Application Support）与恢复步骤。
- Docker（MySQL）：发布说明给出 `mysqldump` 备份命令，`migrate` 服务的日志也打印提示，并明确注明前后端镜像需同步升级（防范 `:latest` 不同步或未备份风险）。
- **版本号与发布说明**：本次包含不可逆表结构变更及 REST/MCP breaking change，按 SemVer 升次/主版本；Release Notes 顶部提供 **Breaking Changes 与升级/恢复指南**，同步更新 `docs/desktop/upgrade.md`、`docs/server/operations.md` 及对应英文版。
- **`downgrade()`**：在文件头注明属于有损操作（无法还原跨题库归属与独立团队），执行时打印受影响的组稿数；线上回退以恢复迁移前备份为准。

Alembic revision 步骤（SQLite 使用 `batch_alter_table`，使用纯 SQL / `sa.table` 保持自包含，不 import `app.models`，可重复执行）：

1. 创建 `composition_grants`、`composition_sources`（`teams`、`team_members` 已由 P2 迁移创建；若未单独发布 P2，按依赖顺序先执行 P2 迁移）。
2. 每个存在 `shared` 组稿或文件夹的题库 S，创建团队 `S.name`（同名时追加后缀），设置 `legacy_subject_id = S`。成员不复制，由题库成员实时派生（见“团队”）。
3. 迁移 `compositions`（**先删旧 CHECK 约束/旧外键再回填**，避免原约束 `shared 时 owner_id IS NULL` 阻塞团队 ID 回填；SQLite 重建被子节点/版本外键引用的表时，在受控迁移连接上临时关闭 `foreign_keys`，重建后执行 `PRAGMA foreign_key_check` 与行数校验）：
   - 通过过渡列或重建表新增 `owner_type` 与多态 `owner_id`（移除原 `owner_id → user.id` 外键），按旧列回填：
     - `personal` 回填为 `(user, 原 owner_id)`；
     - `shared` 回填为 `(team, 第 2 步的团队)`。
   - 删除 `scope_type` 与旧约束，将 `subject_id` 更名为可空的 `default_subject_id`（`ON DELETE SET NULL`），重建 `(owner_type, owner_id)` 索引。
4. 迁移 `folders`：按同样顺序（先解除旧约束与外键）回填 `owner_type` 与多态 `owner_id`，删除 `scope_type` 与 `subject_id`。
5. `composition_versions.subject_id` 改为可空（`ON DELETE SET NULL`，保留历史值）。
6. 回填 `composition_sources`：扫描全部草稿节点与历史定稿版本快照（含 `snapshot.nodes[].question` 等各版本题面与媒体路径，涵盖已软删除的来源）。因为历史上没有记录捕获时的可见性，统一按**来源当前状态**保守回填：
   - 当前私有，记为 `is_restricted = True, restricted_to_user_id = created_by`（`created_by` 为空时仍标记受限，不会误判公开）；
   - 当前公开，记为 `is_restricted = False, restricted_to_user_id = NULL`。
   这是保守做法：凡是现在私有的来源，都只对作者开放（作者未知时默认仅超管可读）。
7. **审计**：迁移结束后，对全部组稿和版本计算不变量 I，把违反项写入迁移日志，包括组稿数、受限来源数、原因分布。不修改数据，由读时脱敏兜底。例如，题目被加入旧 shared 组稿后又改为私有，就会产生违反项。

迁移后大多数旧 shared 组稿满足 I，因为受众是原题库成员、来源都来自该题库。但**不保证**全部满足，读时脱敏必须在首次读取时就生效。P3 不能先于读时脱敏上线。

迁移生成的团队是“关联题库的团队”，成员由题库成员实时派生，所以升级前后共享组稿的可见范围一致（见“团队”）。

## 向后兼容清单

项目已有线上用户。下表列出所有兼容面及其处理方式，**每一项都是发布前必须满足的条件**。

| 兼容面 | 现状 | 风险 | 处理 |
| --- | --- | --- | --- |
| 数据库升级 | 启动时自动 `alembic upgrade head`（桌面端 `tray.py` / `run.py`；Docker 的 `migrate` 服务） | 迁移失败或需回退旧版本 | 单版本一步到位迁移；桌面端迁移前自动备份、Docker 发布说明与日志提示 `mysqldump`；回退通过恢复备份完成（见“数据迁移”） |
| 共享组稿的可见范围 | 题库成员即可见，随成员变化实时更新 | 如果复制成员，升级后新加入题库的成员看不到 | 关联题库的团队，成员由题库成员实时派生 |
| 删除和恢复共享组稿 | 题库 editor 即可 | 如果要求 owner，editor 会失去这个能力 | 团队归属时，editor 即可删除和恢复 |
| 超管 | 列表看不到他人的个人组稿 | 如果超管直接为 owner，会扩大可见范围 | 列表不扩大，按 ID 判权不变 |
| 个人组稿 | 被移出题库后完全无法访问 | — | 新方案下仍能访问，受限节点被脱敏，可见范围不扩大 |
| 已在共享组稿中、后改为私有的题 | 其他成员能看到快照 | 升级后**变为脱敏**，属于可见的行为变化 | 有意为之（严格策略）。迁移审计列出受影响的组稿；发布说明写明；作者可以重新公开并同步 |
| 旧 REST 端点 | `/subjects/{id}/compositions/*`、`/folders/*`、`/paper-imports`（`scope` 字段） | 外部脚本或未同步更新的前端调用报错 | 直接移除，不维护兼容路由；桌面端前后端同包发布无错配，Docker 在发布说明注明前后端需同步升级 |
| 前端路由和深链 | `/compositions/{shared,personal}` 与 `/compositions/{scope}/{id}[/versions/{n}]` | 书签、聊天记录里的链接、导入任务结果里的 `composition_scope` 链接（`imports/[id].vue`、`ImportReview.vue`）失效 | 保留旧路由，**按组稿 ID 重定向到新地址**（详情页和版本页都覆盖）；列表页按“前端”一节的规则重定向；导入结果中的旧 `composition_scope` 照常解析 |
| MCP 工具 | `composition_*` 的输入要求 `scope_type`；输出带 `scope_type` 和 `subject_id`；`ScopeType` 有描述 | 外部 AI 客户端的旧提示词和工作流会报错 | 工具名不变，直接将 `scope_type` 替换为 `owner`（输出不再含 `scope_type`），在发布说明中标注 breaking change |
| 站内 AI 客户端工具 | `useAiClientTools` 的 `scope` 参数，导航到 `/compositions/{scope}/{id}`；后端 `app/ai/tools/client.py` 的 `PAGE_KEYS` 中有 `compositions_shared`、`compositions_personal` | 旧会话中的工具调用、模型记住的页面 key | 直接切换为 `compositions_me`、`compositions_team`、`compositions_shared_with_me`；历史会话中的旧页面链接由前端旧路由重定向兜底 |
| 带定稿版本的组稿转为共享 | `move_composition_to_shared` 加 `publish_private` 时，版本一起放行（只看来源当前是否私有） | 版本中在私有状态下捕获过的内容会阻止转移 | 有意的变化（严格策略）。错误详情标明版本，界面引导删除版本或复制为新稿 |
| 导出含受限内容的组稿 | 不存在这种情况 | — | 新增 422 `composition.export_restricted` |
| 首页组稿统计 | `dashboard_service._overview` 按 `Composition.subject_id` 计数，范围是 shared 加本人的 personal | 归属改变后口径不清 | U5 之前：按 `default_subject_id = 当前题库`，并且操作人 `composition_role` 不为空来统计，与升级前对当前题库的计数一致（关联题库团队即原 shared） |
| 删除用户 | 直接硬删除，有引用时因外键失败 | — | 行为不变；新增“停用” |
| 组稿事件 | 历史数据里有 `moved_to_shared` 事件类型 | 时间线无法渲染 | 保留该事件类型的渲染；新增 `transferred` |
| 导入任务 | 已完成任务的 `result_summary` 中保存了 `composition_scope` | 链接失效 | 同“前端路由”；不改写历史 JSON |
| 其他读取 `scope_type` 的服务 | `dashboard_service.py`、`media_library.py`（`_composition_visible`）、`paper_import_service.py`、`import_task_service.py`、`mcp_server/tools.py`、`crud_stimulus.py` | 漏改后权限出错或直接报 `ScopeType` 导入错误（媒体库、材料引用统计可能泄露或报错） | P3 一并改成按 `composition_role` 判定；增加测试，对比升级前后同一用户看到的组稿、材料引用和媒体集合 |
| 旧媒体路径迁移（`media_migration.py`） | 引用 `Composition.subject_id` 与 `media_refs.sync_composition_refs(..., subject_id)` | 老版本用户跨多版升级触发旧媒体迁移时报错 | P3 同步改用可空的 `default_subject_id` 与新签名，并补回归测试 |
| 界面改名与中英文文档 | i18n key 不变，只改文案；`docs/features/subjects-and-tags.md` 等文档的路径不变 | 文档外链失效、中英文文档与界面术语脱节 | 只改文案，不改 key、路由、文档路径；分期同步更新 `docs/` 与 `docs/en/` 对应页面及 README |
| 种子数据和脚本 | `scripts/seed` 通过 capability 写入 | 种子脚本报错 | 随 P3 一起更新 |

## 分期

| 期 | 内容 | 可独立发布 |
| --- | --- | --- |
| P1 | 界面改名：学科 → 题库（i18n、中英文用户文档、README、桌面端文案），题库选择器下放到题库导航组（U1） | ✅ |
| P2 | 团队模型：`teams` / `team_members`，API、审计日志、设置页 | ✅（不影响组稿） |
| P3 | 数据库迁移（一步到位 + 备份 + 关联题库的团队）+ `composition_role` + 目标写权限 + `composition_sources` + 去掉同学科约束 + 不变量 I（W1–W3）+ 并发锁 + 读时脱敏（含错误详情）+ 媒体引用 + 题库删除约束 + 恢复路径 + 兼容清单中的服务改造（含 `crud_stimulus.py`、`media_migration.py`） | 需与 P4/P5 同发 |
| P4 | 新 API、移除旧组稿路由、归属转移审计日志、MCP 与 AI 工具（含中英文 MCP 文档更新） | 与 P3/P5 同发 |
| P5 | 前端：导航、单人模式降噪、Inspector 共享分段、跨库选题器、试题篮合并、旧路由重定向、用户与升级文档同步 | 与 P3/P4 同发 |
| P6 | 协作者（`composition_grants`）、授权审计日志与“与我共享” | ✅ |

P6 拆出来，是因为团队归属已经能覆盖 #31 和原有共享场景，协作者可以作为增量。数据形态在 P3 一次定好。

## 测试要点

- 权限：`composition_role` 各来源（本人、团队角色、用户授权、团队授权、超管）取最大值；无角色返回 404。
- 不变量 I：
  - 跨题库加题（受众都有权限时成功；有成员缺权限时 422 并列出缺口）；
  - 私有题只能进入“仅本人”的组稿；
  - 转移到团队、添加协作者、团队加成员各自的拒绝路径；
  - 定稿版本中的来源也参与检查；
  - **旧修订**：私有时捕获、之后公开的题，同步前不能分享，同步后可以；
  - 每条写路径（替换节点、同步、编辑、复制、定稿、恢复、导入）执行后，`composition_sources` 与按快照重建的结果一致。
- 目标写权限：不能创建或转移到自己不是 editor 的团队；普通用户不能指定他人为个人归属。
- 并发：并发执行“加跨库题”和“团队加新成员”，最终不变量 I 成立，其中一方失败或重试。
- 错误详情：不可读来源不返回预览；不可见用户不暴露用户名。
- Gemini 审查补充的测试：
  - 关联题库团队的组稿引用了其他题库时，给本题库加成员触发 W3；
  - 有私有限制时，“确认更新”返回 `sync_required`；
  - 富文本中粘贴其他题库的图片，受 W1 约束；
  - 题组材料受限时整组脱敏；`answer_item` 的局部覆盖随题目一起去掉；
  - 没有任何题库的用户也能创建个人组稿与文件夹（`default_subject_id` 为 NULL）；
  - 不传 `subject_id` 的 `GET /import-tasks` 返回跨题库结果；
  - `?bank=` 指向无权访问的题库时不切换。
- 撤权：移除题库成员之后，读取、导出、版本快照都被脱敏，导出被拒；删除受限节点后当前稿恢复可用，但仍不能分享，直到复制为新稿（不含版本）或删除相关定稿版本。
- 迁移审计：构造“加入 shared 后改为私有”的数据，确认审计能报告，且读取时已脱敏。
- 迁移：personal、shared、文件夹树、版本数据（含历史快照媒体与 `created_by IS NULL` 私有题）迁移前后受众一致；SQLite（含 `PRAGMA foreign_key_check` 与行数校验）与 MySQL 都覆盖。
- **升级前后等价**：用一份升级前的样例库，分别以 admin、editor、viewer、无成员关系的用户身份，对比升级前后看到的组稿列表、能执行的操作（查看、编辑、删除）、媒体库引用的可见性。除了兼容清单中标为“有意变化”的项，其余必须一致。
- **备份**：SQLite 迁移前通过 `sqlite3.Connection.backup()` 生成一致性备份并轮转；校验备份文件可恢复且完整；迁移失败时备份仍在。
- **W3 快捷补权与归属一致性**：`grant_missing_bank_viewer=true` 触发二级关联题库团队缺口时整体回滚；创建/复制/转移组稿时跨主体 `folder_id` 被拒绝，转移默认归入根目录或目标主体合法目录；`question-revisions` 等子接口对受限来源同样脱敏。
- **关联题库的团队**：题库新增或移除成员后，团队组稿的可见性实时跟随；转为独立团队后不再跟随；新创建的题库不会自动创建关联团队；删除存在关联团队的题库返回 409，转为独立团队后空题库可正常删除且不产生 0 成员孤儿团队。
- **审计日志**：团队创建/软删除/成员变更/转为独立团队、组稿转移归属、协作者授权变更均写入 `activity_log`。
- **遗留服务适配**：`crud_stimulus.py` 材料引用统计与 `media_migration.py` 旧媒体迁移在新表结构下正常工作。
- **旧路由重定向**：`/compositions/shared/{id}`、`/compositions/personal/{id}/versions/{n}` 正确重定向。
- 媒体：跨题库组稿的媒体引用登记和回收；脱敏节点的响应中不含媒体 ID。
- 前端：
  - i18n check；
  - `appNav` 分组与组头（含折叠态）及单人模式降噪；
  - `?bank=` 深链切换，以及不带参数时的回退；
  - 组稿页不受当前题库影响；
  - 旧组稿路由重定向；
  - 试题篮合并生成；
  - 脱敏节点渲染。

## 后续演进（不在本期）

- 给题库加可空的 `discipline` 字段（数学、英语…），用于分组、筛选和 AI Prompt 默认值。
- 题库成员支持团队主体：`subject_members` 增加 `principal_type`，实现“团队整体授权某题库”。届时 W3 的缺口会大幅减少。
- 归属主体扩展到机构、班级：`owner_type` / `principal_type` 增加取值即可，表结构不变。
