import { route } from './routes'
export interface Note {
  id: string
  comment: string
  category: string
  priority: string
  screen: { number: string; key: string; title: string }
  role: { id: number; name: string }
  location: {
    region: string
    elementX: number
    elementY: number
    selector?: string
  }
  context: { tab?: string }
  theme: string
  createdAt: string
  task?: string
}
export function mergeNotes(raw: string, old: Note[], role: number) {
  const doc = JSON.parse(raw)
  if (
    !['wameed.review/1', 'wamith.review/1'].includes(doc?.format) ||
    !Array.isArray(doc.notes) ||
    doc.notes.length > 2000
  )
    throw Error()
  const next = old.slice()
  for (const n of doc.notes as Note[]) {
    const r = route(n?.screen?.key)
    if (
      n?.location?.selector !== undefined &&
      (typeof n.location.selector !== 'string' ||
        n.location.selector.length > 750 ||
        !/^#[\w-]+(>[a-z0-9-]+:nth-of-type\(\d+\))*$/i.test(
          n.location.selector,
        ))
    )
      throw Error()
    if (
      !r ||
      String(n.screen.number).padStart(3, '0') !== r.id ||
      n.role?.id !== role ||
      r.role_in_v41 > role ||
      typeof n.id !== 'string' ||
      !n.id ||
      typeof n.comment !== 'string' ||
      !n.comment.trim() ||
      !n.location ||
      ![n.location.elementX, n.location.elementY].every(
        (v) => Number.isFinite(v) && v >= 0 && v <= 1,
      )
    )
      throw Error()
    if (!next.some((x) => x.id === n.id))
      next.push({
        ...n,
        screen: { key: r.key, number: r.id, title: r.title },
        context: { tab: r.selected_tab },
        task: typeof n.task === 'string' ? n.task : undefined,
      })
  }
  return next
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
      notes: notes.map((n, i) => ({ ...n, number: i + 1 })),
    },
    null,
    2,
  )
}
