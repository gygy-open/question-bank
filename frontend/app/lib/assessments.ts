// 名册纯函数:URL 路径、空间参数与名单解析,不依赖 Nuxt 运行时。

import type { SpaceKey } from '@/types/assessment'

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
