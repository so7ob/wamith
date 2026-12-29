import { lines, type Account } from './data'
type Book = Account['book']
export type Revision = {
  id: string
  parent: string
  source: string
  page: number | null
  kind: 'نسخة' | 'مسودة' | 'استعادة'
}

export function revise(b: Book, choice?: number): Book | null {
  const versions = b.versions.slice()
  const revisions = versions.map(
    (_, i): Revision =>
      b.revisions?.[i] ?? {
        id: 'r' + (i + 1),
        parent: i ? 'r' + i : 'first',
        source: 'draft',
        page: null,
        kind: 'نسخة',
      },
  )
  const append = (
    edits: Book['edits'],
    kind: Revision['kind'],
    source = 'draft',
  ) => {
    revisions.push({
      id: 'r' + (versions.length + 1),
      parent: revisions.at(-1)?.id ?? 'first',
      source,
      kind,
      page: kind === 'استعادة' ? b.page : null,
    })
    versions.push({ ...edits })
  }
  const dirty = JSON.stringify(versions.at(-1)) !== JSON.stringify(b.edits)
  const edits = { ...b.edits }
  if (choice === undefined) {
    if (!dirty) return null
    append(edits, 'نسخة')
  } else {
    if (!Number.isInteger(choice) || choice < 0 || choice > versions.length)
      return null
    const snapshot = versions[choice - 1]
    const source = revisions[choice - 1]?.id ?? 'first'
    const last = revisions.at(-1)
    if (
      !dirty &&
      last?.kind === 'استعادة' &&
      last.page === b.page &&
      (source === last.source || source === last.id)
    )
      return null
    if (dirty) append(edits, 'مسودة')
    for (const row of lines(b.page))
      edits[row.id] = snapshot?.[row.id] ?? row.read
    append(edits, 'استعادة', source)
  }
  return {
    ...b,
    versions,
    revisions,
    edits,
    saved: choice === undefined ? 'نسخة محلية' : 'مراجعة محلية جديدة',
  }
}
