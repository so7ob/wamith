import { useState } from 'react'
import { Field, Grid, useApp } from './ui'
import { lines } from './data'

export function download(label: string, value: string) {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(
    new Blob([value], { type: 'text/plain;charset=utf-8' }),
  )
  a.download = 'sample-' + label
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}
export function csv(rows: string[][]) {
  return (
    '\ufeff' +
    rows
      .map((row) =>
        row
          .map(
            (cell) =>
              '"' +
              (/^[\s]*[+=@-]/.test(cell) ? "'" : '') +
              cell.replaceAll('"', '""') +
              '"',
          )
          .join(','),
      )
      .join('\r\n')
  )
}

const formats = [
  'TXT',
  'DOCX',
  'PDF',
  'EPUB',
  'HTML',
  'MD',
  'JSONL',
  'ALTO',
  'hOCR',
  'JSON',
  'CSV',
]
const kinds = [
  'متن',
  'عنوان',
  'حاشية',
  'ترويسة',
  'تذييل',
  'شرح',
  'شعر',
  'جدول',
  'صورة',
  'عمود أيمن',
  'عمود أيسر',
]
const zone = () => ({
  kind: kinds[0],
  left: 10,
  top: 10,
  width: 76,
  height: 25,
})
const empty = {
  table: [
    ['الشمالي', '2024', '12', '5 سنوات'],
    ['الجنوبي', '2025', '8', 'سنتان'],
  ],
  order: [] as number[],
  zones: [zone(), { ...zone(), top: 50 }],
  categories: {} as Record<string, string>,
  paragraph: 'متن',
  direction: 'من اليمين',
  marks: 'الحفاظ عليه',
  digits: 'حسب الأصل',
  footnote: '',
  link: false,
  bodyLine: 0,
  body: '',
}
const defaults = {
  font: 'نسخ',
  size: 20,
  padding: 28,
  breaks: true,
  images: true,
  format: 'TXT',
  version: 'المسودة الحالية',
  scope: 'الصفحة الحالية',
  range: '1-2',
}
export type Workbook = {
  pages: Record<number, typeof empty>
  options: typeof defaults
}
export function useWorkbook() {
  const {
    a: { book },
    set,
  } = useApp()
  const state = book.workbook || { pages: {}, options: defaults }
  const sheet = state.pages[book.page] || empty
  const options = state.options
  const update = (patch: Partial<typeof empty>) =>
    set({
      book: {
        ...book,
        workbook: {
          ...state,
          pages: { ...state.pages, [book.page]: { ...sheet, ...patch } },
        },
      },
    })
  const configure = (patch: Partial<typeof defaults>) =>
    set({
      book: {
        ...book,
        workbook: { ...state, options: { ...options, ...patch } },
      },
    })
  return { sheet, options, update, configure }
}
export function Choice({
  label,
  items,
  value,
  select,
}: {
  label: string
  items: string[]
  value: string
  select: (s: string) => void
}) {
  return (
    <Field label={label}>
      <select
        aria-label={label}
        value={value}
        onChange={(e) => select(e.target.value)}
      >
        {items.map((s) => (
          <option key={s}>{s}</option>
        ))}
      </select>
    </Field>
  )
}
export function CropForm({
  value,
  apply,
  step,
}: {
  value: string
  apply: (text: string) => void
  step: (n: number) => void
}) {
  const {
    a: { book: b },
  } = useApp()
  const { sheet, update } = useWorkbook()
  const [draft, change] = useState(value)
  const id = lines(b.page)[b.index].id
  return (
    <>
      <div className="between">
        <button disabled={!b.index} onClick={() => step(-1)}>
          السابق
        </button>
        السطر {b.index + 1}
        <button
          disabled={b.index === lines(b.page).length - 1}
          onClick={() => step(1)}
        >
          التالي
        </button>
      </div>
      <Field label="النص الحالي">
        <textarea value={draft} onChange={(e) => change(e.target.value)} />
      </Field>
      <Choice
        label="تصنيف المنطقة"
        value={sheet.categories[id] || kinds[0]}
        items={kinds}
        select={(v) => update({ categories: { ...sheet.categories, [id]: v } })}
      />
      <button className="primary" onClick={() => apply(draft)}>
        تطبيق على النص
      </button>
    </>
  )
}
export function TableEditor() {
  const { sheet, update } = useWorkbook(),
    { notify } = useApp()
  const [table, change] = useState(sheet.table)
  const columns = table[0].map(
    (_, i) =>
      ['الميناء', 'السنة', 'عدد الملفات', 'مدة الحفظ'][i] || 'عمود ' + (i + 1),
  )
  return (
    <>
      <div className="row wrap">
        <button onClick={() => change([...table, columns.map(() => '')])}>
          صف جديد
        </button>
        <button onClick={() => change(table.map((row) => [...row, '']))}>
          عمود جديد
        </button>
      </div>
      <Grid
        cols={columns}
        rows={table.map((row, i) =>
          row.map((cell, j) => (
            <input
              style={{ minWidth: 100 }}
              aria-label={columns[j] + ' ' + i}
              value={cell}
              onChange={(e) =>
                change(
                  table.map((r, y) =>
                    i !== y
                      ? r
                      : r.map((c, x) => (j === x ? e.target.value : c)),
                  ),
                )
              }
            />
          )),
        )}
      />
      <div className="row wrap">
        <button
          className="primary"
          onClick={() => {
            update({ table })
            notify('حُفظ جدول العينة لهذه الصفحة')
          }}
        >
          حفظ الجدول
        </button>
        <button onClick={() => download('table.csv', csv([columns, ...table]))}>
          تصدير CSV
        </button>
      </div>
    </>
  )
}

type Zone = ReturnType<typeof zone>
const coords = ['left', 'top', 'width', 'height'] as const
function Zones({ close }: { close: () => void }) {
  const { sheet, update } = useWorkbook()
  const [regions, set] = useState(sheet.zones),
    [index, select] = useState(0)
  const active = regions[index]
  const patch = (change: Partial<Zone>) => {
    const z = { ...active, ...change }
    z.width = Math.max(4, Math.min(100, z.width))
    z.height = Math.max(4, Math.min(100, z.height))
    z.left = Math.max(0, Math.min(100 - z.width, z.left))
    z.top = Math.max(0, Math.min(100 - z.height, z.top))
    set(regions.map((r, i) => (index === i ? z : r)))
  }
  const drag = (e: React.PointerEvent<HTMLButtonElement>, i: number) => {
    select(i)
    const button = e.currentTarget,
      box = button.parentElement!.getBoundingClientRect()
    const sizing = (e.target as Element).localName === 'i'
    button.setPointerCapture(e.pointerId)
    const start = regions[i]
    button.onpointermove = (event) => {
      if (!button.hasPointerCapture(event.pointerId)) return
      const dx = Math.round(((event.clientX - e.clientX) * 100) / box.width),
        dy = Math.round(((event.clientY - e.clientY) * 100) / box.height)
      const clamp = (v: number, max: number, min = 0) =>
        Math.min(max, Math.max(min, v))
      const z = sizing
        ? {
            ...start,
            width: clamp(start.width + dx, 100 - start.left, 4),
            height: clamp(start.height + dy, 100 - start.top, 4),
          }
        : {
            ...start,
            left: clamp(start.left + dx, 100 - start.width),
            top: clamp(start.top + dy, 100 - start.height),
          }
      set(regions.map((r, j) => (i === j ? z : r)))
    }
  }
  return (
    <div className="two wide">
      <div className="zoneMap" dir="ltr">
        {regions.map((z, i) => (
          <button
            key={i}
            aria-pressed={i === index}
            style={{
              left: z.left + '%',
              top: z.top + '%',
              width: z.width + '%',
              height: z.height + '%',
            }}
            onPointerDown={(e) => drag(e, i)}
            onClick={() => select(i)}
          >
            {i + 1} · {z.kind}
            <i>◢</i>
          </button>
        ))}
      </div>
      <section className="stack">
        <Choice
          label="المنطقة"
          items={regions.map((_, i) => String(i + 1))}
          value={String(index + 1)}
          select={(s) => select(+s - 1)}
        />
        <Choice
          label="نوع المحتوى"
          items={kinds}
          value={active.kind}
          select={(kind) => patch({ kind })}
        />
        {coords.map((k, i) => (
          <Field
            key={k}
            label={['من اليسار %', 'من الأعلى %', 'العرض %', 'الارتفاع %'][i]}
          >
            <input
              type="number"
              value={active[k]}
              onChange={(e) => patch({ [k]: +e.target.value })}
            />
          </Field>
        ))}
        <div className="row wrap">
          {[-1, 1].map((n) => (
            <button
              key={n}
              disabled={!regions[index + n]}
              onClick={() => {
                const next = regions.slice()
                next[index] = regions[index + n]
                next[index + n] = active
                set(next)
                select(index + n)
              }}
            >
              {n < 0 ? 'تقديم المنطقة' : 'تأخير المنطقة'}
            </button>
          ))}
          <button
            onClick={() => {
              set([...regions, zone()])
              select(regions.length)
            }}
          >
            منطقة جديدة
          </button>
          <button
            disabled={regions.length === 1}
            onClick={() => {
              set(regions.filter((_, i) => i !== index))
              select(0)
            }}
          >
            حذف المنطقة
          </button>
          <button
            onClick={() => {
              set(empty.zones)
              select(0)
            }}
          >
            استعادة الحدود
          </button>
          <button onClick={close}>إلغاء</button>
          <button
            className="primary"
            onClick={() => {
              update({ zones: regions })
              close()
            }}
          >
            حفظ المناطق
          </button>
        </div>
      </section>
    </div>
  )
}
export function Layout({ open }: { open: (i: number) => void }) {
  const {
      a: { book: b },
      go,
      notify,
    } = useApp(),
    { sheet, update } = useWorkbook()
  const rows = lines(b.page)
  const [order, set] = useState(
    sheet.order.length ? sheet.order : rows.map((_, i) => i),
  )
  const [zones, show] = useState(false)
  const swap = (i: number, j: number) => {
    const next = order.slice()
    next[i] = order[j]
    next[j] = order[i]
    set(next)
  }
  return (
    <>
      <div className="row wrap">
        <button onClick={() => show(false)}>ترتيب الأسطر</button>
        <button onClick={() => show(true)}>تحرير المناطق</button>
        <button onClick={() => go('typography')}>أنماط النص</button>
      </div>
      {zones ? (
        <Zones close={() => show(false)} />
      ) : (
        <>
          {order.map((i, pos) => (
            <div className="between" key={i}>
              <button onClick={() => open(i)}>
                {pos + 1} · {rows[i].original}
              </button>
              <div className="row wrap">
                <button disabled={!pos} onClick={() => swap(pos, pos - 1)}>
                  نقل لأعلى
                </button>
                <button
                  disabled={pos === rows.length - 1}
                  onClick={() => swap(pos, pos + 1)}
                >
                  نقل لأسفل
                </button>
              </div>
            </div>
          ))}
          <button
            className="primary"
            onClick={() => {
              update({ order })
              notify('اعتمد ترتيب العينة في معاينة الكتاب')
            }}
          >
            اعتماد الترتيب
          </button>
        </>
      )}
    </>
  )
}

export function pageRange(raw: string, count: number) {
  const pages = new Set<number>()
  for (const part of raw
    .replace(/[٠-٩]/g, (v) => String('٠١٢٣٤٥٦٧٨٩'.indexOf(v)))
    .split(/[,،]/)) {
    const m = part.trim().match(/^(\d+)(?:\s*[-–]\s*(\d+))?$/)
    if (!m) return []
    const a = +m[1],
      b = m[2] ? +m[2] : a
    if (a < 1 || a > b || b > count) return []
    for (let i = a; i <= b; i++) pages.add(i)
  }
  return [...pages]
}
function renderText(text: string, sheet: typeof empty, preview: boolean) {
  let value = text
  if (preview && sheet.marks === 'إخفاء في المعاينة')
    value = value.replace(/[\u064b-\u065f\u0670]/g, '')
  if (sheet.digits === '١٢٣')
    value = value.replace(/\d/g, (d) => '٠١٢٣٤٥٦٧٨٩'[+d])
  if (sheet.digits === '123')
    value = value.replace(/[٠-٩]/g, (d) => String('٠١٢٣٤٥٦٧٨٩'.indexOf(d)))
  return value
}
type Book = import('./data').Account['book']
const versions = [
  'المسودة الحالية',
  'آخر نسخة محفوظة',
  'النسخة الأولى',
  'الصفحات المعتمدة',
]
const scopes = ['الصفحة الحالية', 'الكتاب كاملًا', 'تحديد نطاق']
export function publication(
  b: Book,
  total: number,
  original = false,
  preview = false,
  onlyPage = false,
  choice?: number,
) {
  const o = b.workbook?.options ?? defaults
  const pages = Array.from({ length: total }, (_, i) => i + 1)
  const range = original
    ? pages
    : onlyPage
      ? [b.page]
      : o.scope === scopes[2]
        ? pageRange(o.range, total)
        : o.scope === scopes[1]
          ? pages
          : [b.page]
  const source =
    choice === undefined
      ? o.version
      : choice === 0
        ? versions[2]
        : choice < 0
          ? versions[0]
          : versions[1]
  const first = original || source === versions[2]
  const approved = !original && source === versions[3]
  const saved = !original && source === versions[1]
  const index = choice === undefined ? b.versions.length - 1 : choice - 1
  const missing = saved && !b.versions[index]
  const selected = range.filter(
    (p) =>
      p > 0 &&
      p <= total &&
      !missing &&
      (!approved || (b.done.includes(p) && !!b.approved?.[p])),
  )
  const legacy = selected.some((p) =>
    approved ? !b.approvedLayouts?.[p] : saved && !b.layouts?.[index],
  )
  const message = missing
    ? 'لا توجد نسخة محفوظة لهذا المستند'
    : !selected.length
      ? approved
        ? 'لا توجد صفحات معتمدة في النطاق'
        : 'راجع نطاق الصفحات'
      : legacy
        ? 'نسخة قديمة محفوظة بالنص فقط، ترتيبها وحواشيها التاريخية غير متاحين'
        : approved && selected.length < range.length
          ? 'اقتصر الإخراج على الصفحات المعتمدة'
          : ''
  const chunks = selected.map((page) => {
    const rows = lines(page)
    const pages = approved
      ? b.approvedLayouts?.[page]
      : saved
        ? b.layouts?.[index]
        : b.workbook?.pages
    const sheet = first ? empty : (pages?.[page] ?? empty)
    const edits = first
      ? {}
      : approved
        ? b.approved[page]
        : saved
          ? b.versions[index]
          : b.edits
    const indices = sheet.order.length ? sheet.order : rows.map((_, i) => i)
    const values = indices.map((i) => edits[rows[i].id] ?? rows[i].read)
    if (sheet.body) {
      const target = sheet.bodyLine ?? 0
      values[indices.indexOf(target)] = sheet.body
    }
    if (sheet.footnote) values.push((sheet.link ? '[1] ' : '') + sheet.footnote)
    return values.map((text, line) => ({
      page,
      line: line + 1,
      text: renderText(text, sheet, preview),
    }))
  })
  const text = chunks
    .map((chunk) => chunk.map((r) => r.text).join('\n'))
    .join(original || o.breaks ? '\n\f\n' : '\n')
  return { selected, rows: chunks.flat(), text, message }
}
function SourceOptions() {
  const { options: o, configure } = useWorkbook()
  return (
    <>
      <Choice
        label="نسخة النص"
        items={versions}
        value={o.version}
        select={(version) => configure({ version })}
      />
      <Choice
        label="نطاق الصفحات"
        items={scopes}
        value={o.scope}
        select={(scope) => configure({ scope })}
      />
      <Field label="النطاق المخصص">
        <input
          value={o.range}
          onChange={(e) => configure({ range: e.target.value })}
        />
      </Field>
    </>
  )
}
export function BookView({
  kind,
  total,
  change,
}: {
  kind: string
  total: number
  change: (p: number) => void
}) {
  const {
      a: { book: b },
      go,
    } = useApp(),
    { sheet, options: o, configure, update } = useWorkbook()
  const active = lines(b.page)[b.index]
  const value = b.edits[active.id] ?? active.read
  const { text: preview, message } = publication(b, total, false, true)
  const pages = (
    <div className="between">
      <button disabled={b.page === 1} onClick={() => change(b.page - 1)}>
        السابق
      </button>
      صفحة {b.page} من {total}
      <button disabled={b.page === total} onClick={() => change(b.page + 1)}>
        التالي
      </button>
    </div>
  )
  const paper = (
    <article
      className="samplePage"
      dir={
        sheet.direction === 'تلقائي'
          ? 'auto'
          : sheet.direction === 'من اليمين'
            ? 'rtl'
            : 'ltr'
      }
      style={{
        fontFamily:
          o.font === 'نسخ' ? 'Naskh' : o.font === 'كوفي' ? 'Kufi' : 'inherit',
        fontSize: o.size,
        padding: o.padding,
        borderBottom: o.breaks ? '2px dashed currentColor' : '',
        fontWeight: sheet.paragraph.includes('عنوان') ? 'bold' : 'normal',
      }}
    >
      <small>
        {sheet.paragraph} · {b.page}
      </small>
      <p>{preview}</p>
      {message && <small role="status">{message}</small>}
      {o.images && <small>◈ شكل توضيحي</small>}
    </article>
  )
  if (kind === 'typography')
    return (
      <>
        <div className="cards">
          {(
            [
              [
                'paragraph',
                'نوع الفقرة',
                ['متن', 'عنوان رئيسي', 'عنوان فرعي', 'حاشية', 'شعر', 'اقتباس'],
              ],
              [
                'direction',
                'اتجاه القراءة',
                ['من اليمين', 'من اليسار', 'تلقائي'],
              ],
              ['marks', 'التشكيل', ['الحفاظ عليه', 'إخفاء في المعاينة']],
              ['digits', 'الأرقام', ['حسب الأصل', '١٢٣', '123']],
            ] as const
          ).map(([k, label, items]) => (
            <Choice
              key={k}
              label={label}
              items={[...items]}
              value={sheet[k]}
              select={(v) => update({ [k]: v })}
            />
          ))}
        </div>
        <Field label="نص الفقرة">
          <textarea
            rows={4}
            value={sheet.body || value}
            onChange={(e) =>
              update({ body: e.target.value, bodyLine: b.index })
            }
          />
        </Field>
        <Field label="نص الحاشية">
          <textarea
            value={sheet.footnote}
            onChange={(e) => update({ footnote: e.target.value })}
          />
        </Field>
        <label>
          <input
            type="checkbox"
            checked={sheet.link}
            onChange={(e) => update({ link: e.target.checked })}
          />
          ربط رقم الحاشية بنصها
        </label>
        {paper}
        <div className="row wrap">
          <button onClick={() => go('whole')}>معاينة الكتاب</button>
          <button onClick={() => go('order')}>مناطق الصفحة</button>
        </div>
      </>
    )
  if (kind === 'preview')
    return (
      <>
        {pages}
        <div className="cards">
          <SourceOptions />
        </div>
        <Choice
          label="الخط"
          items={['نسخ', 'كوفي', 'واجهة وميض']}
          value={o.font}
          select={(font) => configure({ font })}
        />
        <div className="row wrap">
          {(['size', 'padding'] as const).map((k, i) => (
            <Field key={k} label={i ? 'الهوامش' : 'الحجم'}>
              <input
                type="number"
                min={i ? 0 : 10}
                max={60}
                value={o[k]}
                onChange={(e) =>
                  configure({
                    [k]: Math.min(60, Math.max(i ? 0 : 10, +e.target.value)),
                  })
                }
              />
            </Field>
          ))}
        </div>
        <Toggles />
        {paper}
        <button onClick={() => go('export')}>خيارات التصدير</button>
        <button onClick={() => go('original')}>المخرجات الأصلية</button>
        <button onClick={() => go('downloadsHub')}>التنزيلات الخاصة</button>
      </>
    )
  return (
    <>
      {pages}
      <div className="cards">
        <SourceOptions />
      </div>
      <div className="row wrap">
        <button onClick={() => go('typography')}>تحرير البنية العربية</button>
        <button
          data-command="preview"
          data-place="content"
          onClick={() => go('preview')}
        >
          معاينة التنسيق
        </button>
      </div>
      <div className="two wide">
        {paper}
        <div className="stack">
          <h3>فهرس الكتاب</h3>
          {Array.from({ length: total }, (_, i) => (
            <button
              key={i}
              aria-pressed={b.page === i + 1}
              onClick={() => change(i + 1)}
            >
              صفحة {i + 1}
            </button>
          ))}
        </div>
      </div>
    </>
  )
}
function Toggles() {
  const { options: o, configure } = useWorkbook()
  return (
    <div className="row wrap">
      {(['breaks', 'images'] as const).map((k, i) => (
        <label key={k}>
          <input
            type="checkbox"
            checked={o[k]}
            onChange={(e) => configure({ [k]: e.target.checked })}
          />
          {i ? 'تضمين الصور والأشكال' : 'فواصل الصفحات'}
        </label>
      ))}
    </div>
  )
}

export function ExportOptions({
  total,
  original,
  copy,
}: {
  total: number
  original?: boolean
  copy?: () => void
}) {
  const {
      a: { book: b },
      go,
    } = useApp(),
    { options: o, configure } = useWorkbook()
  const { selected, rows, text, message } = publication(b, total, original)
  const page = publication(b, total, original, false, true)
  const save = (format: string) => {
    if (!selected.length) return
    const file: Record<string, string> = {
      TXT: text,
      MD: text,
      JSONL: rows.map((r) => JSON.stringify(r)).join('\n'),
      JSON: JSON.stringify(rows),
      CSV: csv(rows.map((r) => [String(r.page), String(r.line), r.text])),
      HTML:
        '<!doctype html><meta charset="utf-8"><pre dir="rtl">' +
        text.replaceAll('&', '&amp;').replaceAll('<', '&lt;') +
        '</pre>',
    }
    if (file[format] !== undefined)
      download('pages.' + format.toLowerCase(), file[format])
    else
      download(
        format + '-preview.json',
        JSON.stringify(
          { sample: true, format, options: original ? undefined : o, rows },
          null,
          2,
        ),
      )
  }
  return (
    <>
      <small>
        عينة نصية محلية. صيغ PDF وDOCX وEPUB وALTO وhOCR تنزّل وصف المعاينة بصيغة
        JSON. الخط والهوامش والأشكال وإخفاء التشكيل للعرض فقط. ينتقل ترتيب
        الأسطر والأرقام والحواشي إلى النص، والفواصل إلى TXT وMD وHTML. تحفظ صيغ
        السجلات رقم الصفحة والسطر.
      </small>
      {original ? (
        <div className="row wrap">
          {formats.slice(0, 7).map((x) => (
            <button key={x} onClick={() => save(x)}>
              {x}
            </button>
          ))}
        </div>
      ) : (
        <>
          <div className="row wrap">
            <button
              disabled={
                !publication(b, total, false, false, true).selected.length
              }
              onClick={() =>
                download(
                  'page.txt',
                  publication(b, total, false, false, true).text,
                )
              }
            >
              نص الصفحة
            </button>
            <button
              data-command="copy"
              data-place="content"
              disabled={!page.selected.length}
              onClick={copy}
            >
              نسخ نص الصفحة
            </button>
            <button
              data-command="preview"
              data-place="content"
              onClick={() => go('preview')}
            >
              معاينة التنسيق
            </button>
            <button
              data-command="original"
              data-place="content"
              onClick={() => go('original')}
            >
              المخرجات الأصلية
            </button>
            <button onClick={() => go('downloadsHub')}>التنزيلات الخاصة</button>
          </div>
          <div className="cards">
            <Choice
              label="صيغة الملف"
              items={formats}
              value={o.format}
              select={(format) => configure({ format })}
            />
            <SourceOptions />
          </div>
          <Toggles />
          <details>
            <summary>معاينة نص الصفحة</summary>
            <p className="samplePage">{text}</p>
          </details>
          <p role="status">
            {message && <span>{message} </span>}
            {selected.length
              ? 'الصفحات المختارة · ' + selected.join('، ')
              : 'راجع النطاق أو حالة الاعتماد'}
          </p>
          <button
            className="primary"
            disabled={!selected.length}
            onClick={() => save(o.format)}
          >
            تجهيز {o.format}
          </button>
        </>
      )}
    </>
  )
}
