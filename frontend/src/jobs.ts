import type { Account } from './data'

type Document = Account['files'][number]
export const units = (d: Document) => (d.kind === 'DOCX' ? 1 : d.pages)
export const extent = (d: Document) =>
  d.kind === 'DOCX' ? 'مستند مكتبي بلا ترقيم موثوق' : d.pages + ' صفحة'

const definitions = [
  [
    '301',
    'running',
    'قيد المعالجة',
    'processing',
    '0',
    24,
    [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16],
  ],
  ['302', 'waiting', 'في الانتظار', 'task', '1', 4, []],
  ['303', 'completed', 'مكتملة', 'pages', '2', 1, [1]],
  ['304', 'failure', 'متعثرة', 'failDetail', '3', 6, [1, 3]],
  [
    '305',
    'partial',
    'جزئية',
    'partDetail',
    '0',
    24,
    [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18],
  ],
  ['306', 'cancelled', 'ملغاة', 'task', '5', 8, [1]],
] as const

export const jobs = definitions.map(
  ([number, key, status, detail, file, count, done]) => ({
    id: 'WMD-' + number,
    key,
    status,
    detail,
    file,
    scope: Array.from({ length: count }, (_, i) => i + 1),
    done: new Set<number>(done),
  }),
)
export function progress(a: Account, job: (typeof jobs)[number]) {
  const documentId = 'demo-' + a.role + '-' + job.file
  const matches = a.files.filter((f) => f.id === documentId)
  const doc = matches.length === 1 ? matches[0] : undefined
  const scope = Array.from(new Set(job.scope))
  const valid =
    doc && scope.every((i) => Number.isInteger(i) && i > 0 && i <= units(doc))
  const pages = valid ? scope : []
  const left = pages.filter((i) => !job.done.has(i))
  const total = pages.length,
    completed = total - left.length
  const percent = total ? Math.round((completed * 100) / total) : 0
  return {
    ...job,
    documentId,
    title: doc?.title ?? 'مرجع المستند غير متاح',
    doc,
    pages,
    total,
    left,
    completed,
    percent,
    unit: doc?.kind === 'DOCX' ? 'وحدة مستند' : 'صفحة',
    retry: job.key === 'failure' && !!left.length,
    resume: job.key === 'partial' && !!left.length,
  }
}
export function rangeLabel(values: number[]) {
  const parts: string[] = []
  for (let i = 0; i < values.length; i++) {
    const start = values[i]
    while (values[i + 1] === values[i] + 1) i++
    parts.push(start === values[i] ? String(start) : start + '–' + values[i])
  }
  return parts.join('، ')
}
