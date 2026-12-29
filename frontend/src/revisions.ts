import { lines, type Account } from './data'
type Book = Account['book']
export type Revision = {
  id: string
  parent: string
  source: string
  page: number | null
  kind: 'نسخة' | 'مسودة' | 'استعادة'
}

// Legacy snapshots contain edits only. An absent layout never inherits draft fields.
export function finish(b: Book): Partial<Book> {
  if (b.done.includes(b.page))
    return { done: b.done.filter((n) => n !== b.page) }
  const sheet = b.workbook?.pages[b.page]
  return {
    approved: { ...b.approved, [b.page]: { ...b.edits } },
    approvedLayouts: {
      ...b.approvedLayouts,
      [b.page]: sheet ? { [b.page]: structuredClone(sheet) } : {},
    },
    done: [...b.done, b.page],
  }
}

export function restoreDraft(b: Book, choice: number) {
  const edits = { ...b.edits }
  for (const row of lines(b.page))
    edits[row.id] = b.versions[choice - 1]?.[row.id] ?? row.read
  const pages = { ...b.workbook?.pages }
  const layout = b.layouts?.[choice - 1]?.[b.page]
  if (layout) pages[b.page] = structuredClone(layout)
  else delete pages[b.page]
  return { edits, workbook: b.workbook ? { ...b.workbook, pages } : undefined }
}

export function revise(b: Book, choice?: number): Book | null {
  const versions = b.versions.slice()
  const layouts = versions.map((_, i) => b.layouts?.[i] ?? null)
  let workbook = b.workbook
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
    layouts.push(structuredClone(workbook?.pages ?? {}))
  }
  const dirty =
    JSON.stringify(versions.at(-1)) !== JSON.stringify(b.edits) ||
    JSON.stringify(layouts.at(-1)) !== JSON.stringify(workbook?.pages ?? {})
  const edits = { ...b.edits }
  if (choice === undefined) {
    if (!dirty) return null
    append(edits, 'نسخة')
  } else {
    if (!Number.isInteger(choice) || choice < 0 || choice > versions.length)
      return null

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
    const restored = restoreDraft(b, choice)
    Object.assign(edits, restored.edits)
    workbook = restored.workbook
    append(edits, 'استعادة', source)
  }
  return {
    ...b,
    versions,
    revisions,
    layouts,
    workbook,
    edits,
    saved: choice === undefined ? 'نسخة محلية' : 'مراجعة محلية جديدة',
  }
}
