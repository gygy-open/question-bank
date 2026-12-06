# 稿件内编辑题目

## 背景

稿件中的每道题都存着一份冻结副本（`composition_nodes.content`，结构为 `QuestionContentSnapshot`），导出和定稿只读这份副本。过去这份副本只能通过“同步此题”整体刷新为题库内容，用户无法只为某篇稿件改题干或答案。

## 保存方式

在题目块菜单中选择“编辑题目”，保存时有三种方式（默认“只改本稿”）：

| 方式 | 效果 | 实现 |
|---|---|---|
| 只改本稿 | 只修改节点副本，题库不变 | `POST .../question-nodes/edit`（`composition.edit_question_node`） |
| 同步到题库 | 修改题库原题，本稿同步到最新 | `PUT /questions/{id}`，再 `POST .../question-nodes/sync` |
| 另存为新题 | 在题库新建派生题，本稿改用新题 | `POST /questions/{id}/derived-questions`，再保存节点（`question_id` 变化时服务端重新冻结） |

- “只改本稿”不能改题型（422 `composition.question_type_locked`）；内容按题库写入的草稿标准校验（422 `composition.question_content_invalid`）。
- “同步到题库”和“另存为新题”的查重沿用题库规则：命中时弹出确认，用户确认后带 `allow_duplicate` 重试。
- 共享稿件中“另存为新题”创建的题目强制公开。材料题中的小题暂不支持“另存为新题”。
- 引用同一道题的其他稿件不会自动改变，只会显示“题库有更新”。

## 本地修改标记

- `composition_nodes.content_locally_modified` 表示副本与题库不同。
- `question_revision` 表示“本稿已确认过的题库版本”：题库版本更高时显示“题库有更新”。
- 普通保存（`replace_nodes` 不带 `content`）保留库内副本和标记。节点带 `content_locally_modified: true` 和 `content` 时以客户端副本为准——插入稿件或复制块会生成新节点 id，靠这一点保留本地修改；新节点仍校验所引用题目可见。
- 创建副本、定稿都会带上本地副本；版本快照的题目投影带 `locally_modified`。
- 同步（包括“撤销本稿修改”）会用题库内容覆盖副本并清除标记，时间线事件记录被丢弃的本地修改节点。

## 与题库更新的冲突

本稿改过、题库也有新版本时，题目块同时显示“本稿已修改”和“题库有更新”。点击“同步此题”打开对比框：

1. 用题库版本覆盖：`question-nodes/sync`，清除本地修改。
2. 保留本稿修改，忽略这次更新：`question-nodes/acknowledge`（`composition.acknowledge_question_updates`），只把 `question_revision` 推进到题库当前版本；题库再更新时重新提示。
3. 基于题库最新版重新编辑：打开编辑框并预填题库最新内容，保存为本地副本后再确认题库版本。

只改过本稿、题库没有更新时，菜单提供“撤销本稿修改”。“同步全部”跳过本地修改过的题。第一期不做逐字段自动合并。

材料题：

- 小题可单独编辑、撤销，或单独同步（仅限仍属于该材料的小题）；材料正文暂不支持编辑。
- 整组同步时，`local_edits: keep` 保留本地修改过的小题、只确认题库版本，`overwrite` 用题库内容覆盖。界面在含本地修改时让用户选择。

## 时间线事件

- `question_node_edited`：只改本稿。
- `question_updates_ignored`：忽略题库更新，payload 记录每个节点的版本变化。
- `question_nodes_synced`：payload 中的 `discarded_local_node_ids` 记录被覆盖的本地修改。
