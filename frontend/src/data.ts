export const roles = ['مستخدم عادي', 'مستخدم مميز', 'مسؤول النظام']
export const modes = { both: 'مزدوج', orig: 'الأصل فقط', text: 'النص فقط' }
export type Mode = keyof typeof modes
export const defaults = {
  dark: false,
  dense: false,
  width: 240,
  collapsed: false,
  columns: true,
  font: 19,
  batch: 8,
  leading: 1.65,
  sync: true,
  boxes: true,
  mode: 'both' as Mode,
}
export type Prefs = typeof defaults
export const sampleLines = [
  'سِجِلُّ الرِّحْلاتِ',
  'تضمّ المكتبةُ نُسَخًا من مذكّرات المسافرين.',
  'قرأنا وصفًا دقيقًا للمدينة القديمة.',
  'في الصباح أبحرت السفينة إلى جزيرة صغيرة.',
  'مرافئ الساحل',
  'نشرت المطبعة النسخة الرقمية في الربيع.',
  'كانت الخرائط مطويّةً بعناية في دفتر الرحلة.',
  'تاريخ النسخ ١٤٤٦ هـ · Vol. 2 / 2025',
  'نسيم البحر يمرّ بالشرفات عند الغروب.',
  'دَوَّنَ الرَّحَّالَةُ أخبارَ السُّفُنِ.',
  'تُقرأ أسماء المدن من اليمين إلى اليسار.',
  'انتهى الفصل، ويليه فهرس المواضع.',
]
export function lines(page: number) {
  return sampleLines.map((text, i) => {
    const original = i ? text : text + ' · ' + page
    const read = original
      .replace('القديمة', 'القديمه')
      .replace('الرقمية', 'الرقميه')
    return {
      id: page + '-' + i,
      original,
      read,
      confidence: original === read ? 98 : 73,
    }
  })
}
const titles = [
  'سجل الرحلات',
  'فنون الطباعة',
  'محضر جلسة القراءة',
  'معجم المصطلحات',
  'قائمة المراجع',
  'الرسائل',
  'تقرير عن حفظ المخطوطات وترميمها وفهرستها وإعداد نسخ رقمية للباحثين · نسخة 2025 ABC',
  'نماذج الخطوط',
  'أطلس المدن',
]
export function samples(role: number) {
  return Array.from({ length: 45 }, (_, i) => ({
    id: 'demo-' + role + '-' + i,
    title: titles[i % 9] + (i < 9 ? '' : ' · ' + (i + 1)),
    kind: i === 2 ? 'DOCX' : i % 5 === 4 ? 'JPG' : 'PDF',
    pages: i % 5 === 4 ? 1 : i === 0 ? 24 : 3 + i,
    folder: ['رحلات', 'مراجع', 'دراسات'][i % 3],
    state: i % 3 ? 'جاهز' : 'تحتاج مراجعة',
    fav: i % 4 === 0,
    bin: i === 44,
    archive: i === 43,
  }))
}
export const models = ['وميض العام', 'وميض للكتب']
export function comparePage(
  role: number,
  page: number,
  chosen = '',
  confirm = false,
) {
  const options = role > 0 ? models : [models[0]]
  const valid = role > 0 && options.includes(chosen) && confirm
  return {
    rows: options.map((model, i) => ({
      model,
      page,
      text: i ? sampleLines[2] : lines(page)[2].read,
      confidence: i ? 94 : 73,
      time: i ? 2.3 : 1.8,
    })),
    remaining: valid ? 23 : 0,
    credit: 0,
  }
}
export const initialList = {
  query: '',
  sort: 'recent',
  filter: '',
  cards: false,
  page: 1,
  y: 0,
  selected: '',
}
export const initialBook = {
  id: '',
  page: 1,
  index: 2,
  edits: {} as Record<string, string>,
  workbook: undefined as import('./workbook').Workbook | undefined,
  revisions: [] as import('./revisions').Revision[],
  layouts: [] as (import('./workbook').Workbook['pages'] | null)[],
  approvedLayouts: {} as Record<number, import('./workbook').Workbook['pages']>,
  approved: {} as Record<number, Record<string, string>>,
  versions: [] as Record<string, string>[],
  done: [] as number[],
  sent: [] as string[],
  saved: '',
}
export function account(role: number) {
  return {
    role,
    prefs: defaults,
    files: samples(role),
    list: initialList,
    book: { ...initialBook, id: 'demo-' + role + '-0' },
    books: {} as Record<string, typeof initialBook>,
    available: true,
    compare: comparePage(role, 1),
    alerts: [true, true, false],
    seen: false,
    jobOrigin: '',
    job: 0,
    queue: {} as Record<string, number[]>,
    rate: 2,
    statement: undefined as
      undefined | { title: string; rate: number; from: string; to: string },
    payment: undefined as
      undefined | { reference: string; date: string; amount: number },
    jobQuery: '',
    ticket: 0,
    caseClosed: false,
    reply: '',
    training: { state: 'قيد العرض', point: 0 },
    ticketInfo: {} as Record<
      number,
      { body: string; attachment?: string; job: string; closed: boolean }
    >,
    tickets: ['استفسار عن قراءة صفحة'],
    origin: 'library',
    upload: '',
    selectedModel: '',
    draftName: '',
  }
}
export type Account = ReturnType<typeof account>
export function selectDoc(a: Account, id: string) {
  if (a.book.id === id) return {}
  const books = { ...a.books, [a.book.id]: a.book }
  return { books, book: books[id] || { ...initialBook, id } }
}
export function keyFor(role: number, review: boolean) {
  return 'wamith.sample.2.' + (review ? 'preview' : 'local') + '.' + role
}
export function read<T>(key: string, fallback: T): T {
  try {
    return JSON.parse(localStorage.getItem(key) || 'null') ?? fallback
  } catch {
    return fallback
  }
}
export function write(key: string, value: unknown) {
  try {
    localStorage.setItem(key, JSON.stringify(value))
    return true
  } catch {
    return false
  }
}
