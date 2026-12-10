/** Shape-coded status categories rendered by StatusGlyph. */
export type StatusKind = 'todo' | 'progress' | 'done' | 'attention' | 'failed'

/** Question review status → glyph; archived has no glyph (callers show an archive icon). */
export function questionStatusKind(status: string | null | undefined): StatusKind | null {
  switch (status) {
    case 'draft': return 'todo'
    case 'pending': return 'progress'
    case 'published': return 'done'
    default: return null
  }
}
