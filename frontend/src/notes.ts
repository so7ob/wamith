import { route } from './routes'
import { roles } from './data'

interface Anchor {
  region: string
  elementX: number
  elementY: number
  selector?: string
  tag?: string
  label?: string
  action?: string
  elementId?: string
}
export interface Note {
  id: string
  number?: number
  comment: string
  category: string
  priority: string
  screen: { number: string; key: string; title: string }
  role: { id: number; name: string }
  location: Anchor
  reassigned?: Anchor
  context: {
    tab?: string
    activeTab?: string
    documentId?: string | number | null
    documentPage?: number | null
  }
  theme: string
  createdAt: string
  task?: string
}

function validateAnchor(a: Anchor) {
  if (
    !a ||
    ![a.elementX, a.elementY].every(
      (v) => Number.isFinite(v) && v >= 0 && v <= 1,
    ) ||
    [a.tag, a.label, a.action, a.elementId, a.region].some(
      (v) => v !== undefined && typeof v !== 'string',
    ) ||
    (a.selector !== undefined &&
      (typeof a.selector !== 'string' ||
        a.selector.length > 750 ||
        !/^#[\w-]+(>[a-z0-9-]+:nth-of-type\(\d+\))*$/i.test(a.selector)))
  )
    throw Error()
}

function parse(raw: string) {
  const doc = JSON.parse(raw)
  if (
    !['wameed.review/1', 'wamith.review/1'].includes(doc?.format) ||
    !Array.isArray(doc.notes) ||
    doc.notes.length > 2000 ||
    (doc.count !== undefined && doc.count !== doc.notes.length)
  )
    throw Error()
  const groups = new Map<number, Note[]>()
  for (const n of doc.notes as Note[]) {
    const r = route(n?.screen?.key),
      id = n?.role?.id
    if (
      !r ||
      n.screen.key !== r.key ||
      String(n.screen.number).padStart(3, '0') !== r.id ||
      !Number.isInteger(id) ||
      !roles[id] ||
      r.role_in_v41 > id ||
      typeof n.id !== 'string' ||
      !n.id.trim() ||
      typeof n.comment !== 'string' ||
      !n.comment.trim() ||
      (n.context !== undefined &&
        (!n.context ||
          typeof n.context !== 'object' ||
          Array.isArray(n.context))) ||
      [n.screen.title, n.role.name, n.task].some(
        (v) => v !== undefined && typeof v !== 'string',
      )
    )
      throw Error()
    validateAnchor(n.location)
    if (n.reassigned !== undefined) validateAnchor(n.reassigned)
    if (!groups.has(id)) groups.set(id, [])
    groups.get(id)!.push(n)
  }
  return { groups, format: doc.format }
}
function combine(old: Note[], incoming: Note[]) {
  const seen = new Set(old.map((n) => n.id))
  return [
    ...old,
    ...incoming.filter((n) => {
      if (seen.has(n.id)) return false
      seen.add(n.id)
      return true
    }),
  ]
}
export function mergeNotes(raw: string, old: Note[], role: number) {
  const { groups } = parse(raw)
  if ([...groups.keys()].some((id) => id !== role)) throw Error()
  return combine(old, groups.get(role) || [])
}

type Store = { notes: Note[]; originals: string[]; draft: Note | null }
export const reviewKey = (role: number) => 'wamith.review.local.' + role
// Parse all roles before the first write. Never retain a mixed file in a role's store.
export function importNotes(raw: string, storage: Storage) {
  const { groups, format } = parse(raw)
  const changes = [...groups].map(([id, rows]) => {
    const key = reviewKey(id),
      old = storage.getItem(key)
    const db: Store =
      old === null ? { notes: [], originals: [], draft: null } : JSON.parse(old)
    if (
      !Array.isArray(db.notes) ||
      !Array.isArray(db.originals) ||
      db.notes.some((n) => n.role.id !== id)
    )
      throw Error()
    const original =
      groups.size === 1
        ? raw
        : JSON.stringify({ format, count: rows.length, notes: rows })
    const notes = combine(db.notes, rows)
    const next = {
      ...db,
      notes,
      originals: db.originals.includes(original)
        ? db.originals
        : [...db.originals, original],
    }
    return { id, key, old, next, added: notes.length - db.notes.length }
  })
  const applied: typeof changes = []
  try {
    for (const change of changes) {
      const value = JSON.stringify(change.next)
      if (value === change.old) continue
      storage.setItem(change.key, value)
      applied.push(change)
    }
  } catch (error) {
    for (const { old, key } of applied.reverse()) {
      if (old === null) storage.removeItem(key)
      else storage.setItem(key, old)
    }
    throw error
  }
  return changes
}

export function serialize(notes: Note[]) {
  return JSON.stringify(
    {
      format: 'wamith.review/1',
      project: 'وميض',
      designVersion: '4.1',
      count: notes.length,
      screenCount: new Set(notes.map((n) => n.screen.key)).size,
      exportedAt: new Date().toISOString(),
      notes: notes.map((n, i) => ({ ...n, number: n.number ?? i + 1 })),
    },
    null,
    2,
  )
}
