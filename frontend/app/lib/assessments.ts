// 教学闭环(名册 / 任务 / 成绩 / 学情)纯函数:URL 路径与空间参数构建。
// 不依赖 Nuxt 运行时,便于聚焦单测。
//
// 资源归属个人或团队空间,与题库(subject)无关:
// - 空间级集合(学生、班级、评测、投放列表 / 新建)用查询参数 `owner=me|team:{id}` 指定空间;
// - 实体级资源直接按 id 访问,由后端按实体归属判权。

import type { AssessmentPurpose, SpaceKey } from '@/types/assessment'

// region 空间

/** 个人空间键。 */
export const PERSONAL_SPACE: SpaceKey = 'me'

/** 团队空间键 `team:{id}`。 */
export function teamSpace(teamId: number): SpaceKey {
  return `team:${teamId}`
}

/** 把任意字符串收敛为合法空间键;非法值回落个人空间(用于解析 URL query)。 */
export function normalizeSpace(raw: unknown): SpaceKey {
  if (typeof raw === 'string' && /^team:\d+$/.test(raw)) return raw as SpaceKey
  return PERSONAL_SPACE
}

/** 团队空间键 → 团队 id;个人空间返回 null。 */
export function spaceTeamId(space: SpaceKey): number | null {
  return space.startsWith('team:') ? Number(space.slice(5)) : null
}

/** 实体(owner_type + owner_id)所在空间键。 */
export function spaceOf(entity: { owner_type: string; owner_id: number }): SpaceKey {
  return entity.owner_type === 'team' ? teamSpace(entity.owner_id) : PERSONAL_SPACE
}

// endregion

// region 名册

/** 学生集合路径(创建 / 分页搜索,配合 owner 查询参数)。 */
export function studentsPath(): string {
  return '/students'
}

/** 单个学生路径(修改 / 删除)。 */
export function studentPath(studentId: number): string {
  return `/students/${studentId}`
}

/** 批量导入学生路径。 */
export function studentsBatchPath(): string {
  return '/students/batch'
}

/** 班级集合路径(创建 / 列表,配合 owner 查询参数)。 */
export function classroomsPath(): string {
  return '/classrooms'
}

/** 单个班级路径(改名 / 删除)。 */
export function classroomPath(classroomId: number): string {
  return `/classrooms/${classroomId}`
}

/** 班级成员路径(读取 / 加入;移出为其下的 `/{studentId}`)。 */
export function classroomStudentsPath(classroomId: number): string {
  return `/classrooms/${classroomId}/students`
}

/** 学生个人错题本列表路径。 */
export function studentMistakesPath(studentId: number): string {
  return `/students/${studentId}/mistakes`
}

/** 单条学生错题路径。 */
export function studentMistakeItemPath(studentId: number, mistakeId: number): string {
  return `${studentMistakesPath(studentId)}/${mistakeId}`
}

/** 学生个人学情路径。 */
export function studentLearningProfilePath(studentId: number): string {
  return `/students/${studentId}/learning-profile`
}

/** 学生个人巩固卷生成路径。 */
export function studentRemedialCompositionPath(studentId: number): string {
  return `/students/${studentId}/remedial-composition`
}

// endregion

// region 评测(布置 / 再布置)

/** 评测集合路径(一键布置 / 列表)。 */
export function assessmentsPath(): string {
  return '/assessments'
}

/** 布置预览路径(逐题“计入错题本”默认值)。 */
export function assignmentPreviewPath(): string {
  return '/assessments/assignment-preview'
}

/** 单个评测路径(详情)。 */
export function assessmentItemPath(assessmentId: number): string {
  return `/assessments/${assessmentId}`
}

/** 复用同一份定稿再布置的路径。 */
export function assessmentSessionsCreatePath(assessmentId: number): string {
  return `${assessmentItemPath(assessmentId)}/sessions`
}

// endregion

// region 投放 session

/** 投放集合路径(列表,配合 owner 查询参数)。 */
export function assessmentSessionsPath(): string {
  return '/assessment-sessions'
}

/** 单场投放路径(详情)。 */
export function assessmentSessionItemPath(sessionId: number): string {
  return `/assessment-sessions/${sessionId}`
}

/** 投放 settings 修改路径。 */
export function sessionSettingsPath(sessionId: number): string {
  return `${assessmentSessionItemPath(sessionId)}/settings`
}

/** not_started → in_progress 评分流转路径。 */
export function gradingStartPath(sessionId: number): string {
  return `${assessmentSessionItemPath(sessionId)}/grading/start`
}

/** in_progress → finalized 评分流转路径。 */
export function gradingFinalizePath(sessionId: number): string {
  return `${assessmentSessionItemPath(sessionId)}/grading/finalize`
}

/** finalized → in_progress 重新打开批改路径。 */
export function gradingReopenPath(sessionId: number): string {
  return `${assessmentSessionItemPath(sessionId)}/grading/reopen`
}

/** gradebook 矩阵读取路径(分页)。 */
export function gradebookPath(sessionId: number): string {
  return `${assessmentSessionItemPath(sessionId)}/gradebook`
}

/** item 统计读取路径。 */
export function itemStatisticsPath(sessionId: number): string {
  return `${assessmentSessionItemPath(sessionId)}/item-statistics`
}

/** 题目的知识点标注。 */
export function itemKnowledgePointsPath(sessionId: number): string {
  return `/assessment-sessions/${sessionId}/knowledge-points`
}

/** 知识点学情诊断统计路径。 */
export function knowledgePointStatisticsPath(sessionId: number): string {
  return `${assessmentSessionItemPath(sessionId)}/knowledge-point-statistics`
}

/** 场次(或某班)巩固卷生成路径。 */
export function sessionRemedialCompositionPath(sessionId: number): string {
  return `${assessmentSessionItemPath(sessionId)}/remedial-composition`
}

/** 带隐藏并发元数据的 Excel 成绩表导出。 */
export function gradebookExcelPath(sessionId: number): string {
  return `${assessmentSessionItemPath(sessionId)}/gradebook.xlsx`
}

/** Excel 成绩导入预检或应用路径。 */
export function gradeImportPath(sessionId: number, action: 'preview' | 'apply'): string {
  return `${assessmentSessionItemPath(sessionId)}/grade-imports/${action}`
}

/** 对某个 attempt 追加式录分路径。 */
export function attemptGradesPath(attemptId: number): string {
  return `/assessment-attempts/${attemptId}/grades`
}

/** 设置出席 / 缺席 / 请假。 */
export function participationAttendancePath(participationId: number): string {
  return `/assessment-participations/${participationId}/attendance`
}

/** 批改用的完整题目(含答案),需要录分权限。 */
export function gradingItemsPath(sessionId: number): string {
  return `/assessment-sessions/${sessionId}/grading-items`
}

// endregion

// region 分组筛选

/**
 * 分组筛选值:ALL_GROUPS_FILTER(或空)= 全部;UNGROUPED_FILTER = 未分班;其他为班级名(group_label)。
 * 用哨兵值而非空串,因为 Select 组件不允许空串作为选项值。
 */
export const ALL_GROUPS_FILTER = '__all__'
export const UNGROUPED_FILTER = '__ungrouped__'

/** 把分组筛选值转换为接口查询参数(group_label / ungrouped)。 */
export function groupFilterQuery(filter: string | null | undefined): Record<string, string> {
  if (!filter || filter === ALL_GROUPS_FILTER) return {}
  if (filter === UNGROUPED_FILTER) return { ungrouped: 'true' }
  return { group_label: filter }
}

// endregion

// region 布置辅助

/**
 * 布置时自动预填的名称:`稿件名 · 班级名`、`稿件名 · 班级名 等 N 个班`,
 * 仅选学生时为 `稿件名 · N 名学生`。文案模板由调用方传入(已本地化)。
 */
export function defaultSessionName(
  title: string,
  classNames: string[],
  studentCount: number,
  templates: { manyClasses: (first: string, count: number) => string; students: (count: number) => string },
): string {
  const base = title.trim()
  if (classNames.length === 1) return `${base} · ${classNames[0]}`
  if (classNames.length > 1) return `${base} · ${templates.manyClasses(classNames[0]!, classNames.length)}`
  if (studentCount > 0) return `${base} · ${templates.students(studentCount)}`
  return base
}

/** 合法的任务类型列表(与后端 purpose 取值一致)。 */
export const ASSESSMENT_PURPOSES: readonly AssessmentPurpose[] = ['exam', 'homework']

// endregion

// region 名单粘贴解析

/**
 * 解析粘贴的名单文本:每行“学号 姓名”,分隔符可为空格、Tab、逗号(中英文)或顿号。
 * - 空行忽略;从表格复制时带上的“学号 姓名”表头行也忽略;
 * - 只有一个字段或学号 / 姓名为空的行记为无效(返回 1 起始行号);
 * - 姓名中可含空格(取第一个字段为学号,其余拼回为姓名)。
 */
export function parseStudentLines(text: string): {
  rows: Array<{ student_no: string; name: string }>
  invalidLines: number[]
} {
  const rows: Array<{ student_no: string; name: string }> = []
  const invalidLines: number[] = []
  text.split(/\r?\n/).forEach((raw, index) => {
    const line = raw.trim()
    if (!line) return
    const parts = line.split(/[\s,，、]+/).filter(Boolean)
    if (parts.length < 2) {
      invalidLines.push(index + 1)
      return
    }
    const [studentNo, ...nameParts] = parts
    if (rows.length === 0 && studentNo === '学号') return
    rows.push({ student_no: studentNo!, name: nameParts.join(' ') })
  })
  return { rows, invalidLines }
}

// endregion
