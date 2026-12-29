import {
  useEffect,
  useLayoutEffect,
  useRef,
  type MutableRefObject,
  useState,
} from 'react'
import { FileText, ArrowRight, BookOpen, Save, Download } from 'lucide-react'
import { request, User, message } from './gateway'

type Entry = { id: string; title: string; deleted: boolean }
type Detail = Entry & {
  editable: boolean
  jobs: { id: string; state: string }[]
  pages: { id: string; number: number }[]
}
type Version = {
  saved_at?: string | null
  id: string
  body: unknown
  provenance: string
}
// Preserve the server payload for export. A null result denotes unreadable data.
export function versionText({
  body,
  provenance,
}: Omit<Version, 'id'>): string | null {
  if (!body || typeof body !== 'object') return null
  if (provenance !== 'legacy-selected')
    return 'text' in body && typeof body.text === 'string' ? body.text : null
  if (!('lines' in body && 'order' in body)) return null
  const { lines, order } = body
  if (
    !Array.isArray(lines) ||
    !Array.isArray(order) ||
    order.length !== lines.length ||
    new Set(order).size !== lines.length ||
    !order.every(
      (i) =>
        Number.isInteger(i) &&
        i >= 0 &&
        i < lines.length &&
        typeof lines[i] === 'string',
    )
  )
    return null
  return order.map((i) => lines[i]).join('\n')
}
function versionLabel(version: Version) {
  const text = versionText(version)
  return text === null
    ? 'تعذر قراءة بيانات النسخة'
    : text === ''
      ? 'نسخة فارغة'
      : text
}
type Sheet = {
  page: string
  number: number
  lines: {
    id: string
    text: string | null
    confidence: number | null
    bounds: number[]
  }[]
  versions: Version[]
  corrections: { line: string; replacement: string }[]
}
type Compare = {
  reading: (string | null)[]
  models: { id: string; name: string }[]
}

type Transition = () => void
export type Guard = MutableRefObject<((next: Transition) => void) | undefined>

function Reader({
  guard,
  user,
  entry,
  reason,
  back,
}: {
  user: User
  reason: string
  entry: Entry
  guard: Guard
  back: () => void
}) {
  const [doc, set] = useState<Detail>()
  const [sheet, open] = useState<Sheet>()
  const [status, report] = useState('')
  const [busy, wait] = useState(false)
  const [compare, view] = useState<Compare>()
  const [compareDraft, draftMode] = useState(false)
  const [body, write] = useState('')
  const [parent, pick] = useState<string>()
  const sending = useRef(false)
  const attempts = useRef(new Map<string, string>())
  const [pending, confirm] = useState<Transition>()
  const dialog = useRef<HTMLDialogElement>(null)
  const selected = sheet?.versions.find((v) => v.id === parent)
  const baseline = selected
    ? (versionText(selected) ?? '')
    : (sheet?.lines.map((l) => l.text ?? '').join('\n') ?? '')
  const dirty = body !== baseline
  function navigate(next: Transition) {
    if (busy || sending.current) return
    if (dirty) {
      report('')
      confirm(() => next)
    } else next()
  }
  useLayoutEffect(() => {
    guard.current = navigate
    return () => {
      guard.current = undefined
    }
  })
  useEffect(() => {
    if (pending) dialog.current?.showModal()
    else dialog.current?.close()
  }, [pending])
  useEffect(() => {
    if (!dirty) return
    function prevent(e: BeforeUnloadEvent) {
      if (!document.getElementById('root')?.childElementCount) return
      e.preventDefault()
      e.returnValue = true
    }
    window.addEventListener('beforeunload', prevent)
    return () => window.removeEventListener('beforeunload', prevent)
  }, [dirty])
  function proceed() {
    confirm(undefined)
    attempts.current.clear()
    pending?.()
  }
  async function comparePage(draft: boolean) {
    if (!sheet || busy) return
    wait(true)
    try {
      const result = await request<Compare>(
        prefix + '/pages/' + sheet.page + '/compare' + suffix,
      )
      draftMode(draft)
      view(result)
    } catch (e) {
      report(message(e))
    } finally {
      wait(false)
    }
  }
  const suffix = reason ? '?reason=' + reason : ''
  const [files, related] = useState<{
    attachments: { id: string; format: string }[]
    drafts: { body: { text?: string } }[]
  }>()
  const [result, details] = useState<Record<string, string>>()
  const prefix = 'books/' + entry.id
  async function load(page?: string) {
    wait(true)
    report('')
    view(undefined)
    try {
      if (!page) {
        const d = await request<Detail>(prefix + suffix)
        set(d)
        related(await request(prefix + '/related' + suffix))
        page = d.pages[0]?.id
      }
      if (!page) {
        report('لا تتوفر قراءة لهذه الصفحة')
        return
      }
      const s = await request<Sheet>(prefix + '/pages/' + page + suffix)
      attempts.current.clear()
      open(s)
      pick(undefined)
      write(s.lines.map((l) => l.text ?? '').join('\n'))
    } catch (e) {
      report(message(e))
    } finally {
      wait(false)
    }
  }
  useEffect(() => {
    load()
  }, [])
  async function save(): Promise<boolean> {
    if (!sheet || busy || sending.current || !body.trim()) return false
    sending.current = true
    wait(true)
    report('')
    const url = prefix + '/pages/' + sheet.page
    const intent = JSON.stringify([user.id, url, parent, body])
    try {
      // Retain the exact request identity while its commit is uncertain.
      const operation = attempts.current.get(intent) ?? crypto.randomUUID()
      attempts.current.set(intent, operation)
      const { id } = await request<{ id: string }>(url + '/versions', {
        text: body,
        operation,
        parent,
      })
      attempts.current.clear()
      pick(id)
      view(undefined)
      const saved = { id, provenance: 'connected', body: { text: body } }
      open({
        ...sheet,
        versions: [...sheet.versions.filter((v) => v.id !== id), saved],
      })
      try {
        const current = await request<Sheet>(url)
        if (
          !current.versions.some((v) => v.id === id && versionText(v) === body)
        )
          throw Error()
        open(current)
        report('حُفظت نسخة مستقلة')
      } catch {
        report('حُفظت نسخة مستقلة · تعذر تحديث العرض')
      }
      return true
    } catch (e) {
      report(message(e))
      return false
    } finally {
      sending.current = false
      wait(false)
    }
  }
  return (
    <>
      <div className="surface">
        <dialog
          ref={dialog}
          className="surface"
          aria-label="تعديلات غير محفوظة"
          onCancel={(e) => {
            e.preventDefault()
            if (!busy) confirm(undefined)
          }}
        >
          <h2>تعديلات غير محفوظة</h2>
          <p>احفظ النص في نسخة جديدة أو تجاهل التعديلات قبل الانتقال.</p>
          {pending && status && <p role="status">{status}</p>}
          <div className="tools4">
            <button disabled={busy} onClick={() => confirm(undefined)}>
              إلغاء
            </button>
            <button
              disabled={busy || !body.trim()}
              onClick={async () => {
                if (await save()) proceed()
              }}
            >
              حفظ ومتابعة
            </button>
            <button disabled={busy} onClick={proceed}>
              تجاهل التعديلات
            </button>
          </div>
        </dialog>
        <button disabled={busy} onClick={() => navigate(back)}>
          <ArrowRight size={16} />
          عودة إلى المكتبة
        </button>
        <h1>{doc?.title ?? entry.title}</h1>
        <div className="tools4">
          {doc?.pages.map((p) => (
            <button
              key={p.id}
              disabled={busy}
              aria-pressed={p.id === sheet?.page}
              onClick={() => navigate(() => load(p.id))}
            >
              صفحة {p.number}
            </button>
          ))}
          {doc && (
            <a href={'/api/v1/' + prefix + '/original' + suffix} download>
              <Download size={16} /> تنزيل الأصل
            </a>
          )}
        </div>
        {sheet && doc && (
          <details>
            <summary>المرفقات والمهام والمسودات</summary>
            <div className="tools4">
              {['image', 'thumbnail'].map((k) => (
                <a
                  key={k}
                  download
                  href={
                    '/api/v1/' +
                    prefix +
                    '/media/' +
                    k +
                    '/' +
                    sheet.page +
                    suffix
                  }
                >
                  {k === 'image' ? 'صورة الصفحة' : 'المصغّرة'}
                </a>
              ))}
              {files?.attachments.map((f) => (
                <a
                  key={f.id}
                  download
                  href={
                    '/api/v1/' + prefix + '/media/attachment/' + f.id + suffix
                  }
                >
                  مرفق {f.format}
                </a>
              ))}
              {doc.jobs.map((j) => (
                <button
                  key={j.id}
                  onClick={() =>
                    request<Record<string, string>>(
                      prefix + '/jobs/' + j.id + suffix,
                    )
                      .then(details)
                      .catch((e) => report(message(e)))
                  }
                >
                  نتيجة المهمة
                </button>
              ))}
            </div>
            {result &&
              Object.entries(result).map(([k, v]) => (
                <p key={k}>
                  صفحة {k} · {v}
                </p>
              ))}
            {files?.drafts.map((d, i) => (
              <p key={i}>{d.body.text || 'مسودة محفوظة'}</p>
            ))}
          </details>
        )}
        {!pending && status && <p role="status">{status}</p>}
        {!doc && status && (
          <details>
            <summary>مساعدة الوصول</summary>
            <p>تحقق من الحساب أو زوّد مسؤول الجهة برقم التتبع.</p>
          </details>
        )}
        {busy && <p>جارٍ التحميل…</p>}
      </div>
      {sheet && doc && (
        <div className="spread4">
          <section className="surface">
            <h2>نتيجة القراءة</h2>
            {sheet.lines.map((l) => (
              <div key={l.id} className="line4">
                <p>{l.text ?? 'القراءة مفقودة'}</p>
                <small>
                  {l.confidence === null
                    ? 'الثقة غير مقاسة'
                    : Math.round(l.confidence * 100) + '٪'}{' '}
                  · <bdi>{l.bounds.join(' · ')}</bdi>
                </small>
              </div>
            ))}
            {sheet.corrections.map((c, i) => (
              <p key={i}>تصحيح محفوظ · {c.replacement}</p>
            ))}
            {user.role !== 'reader' && (
              <div className="tools4">
                <button disabled={busy} onClick={() => comparePage(false)}>
                  مقارنة صفحة
                </button>
                {doc.editable && !reason && (
                  <button disabled={busy} onClick={() => comparePage(true)}>
                    مقارنة المسودة
                  </button>
                )}
              </div>
            )}
            {compare && (
              <div className="line4">
                <h3>
                  {compareDraft
                    ? 'القراءة والمسودة'
                    : 'القراءة والنسخة المحددة'}
                </h3>
                <p>
                  {compare.reading.map((l) => l ?? 'القراءة مفقودة').join('\n')}
                </p>
                <p>
                  {compareDraft
                    ? body
                    : selected
                      ? versionLabel(selected)
                      : 'اختر نسخة محفوظة للمقارنة'}
                </p>
                {selected && !compareDraft && (
                  <small>
                    معرّف النسخة · <bdi>{selected.id}</bdi>
                  </small>
                )}
                <div>مقارنة نصية دون تشغيل النماذج</div>
                <small>
                  النماذج المخوّلة ·{' '}
                  {compare.models.map((m) => m.name).join('، ')}
                </small>
              </div>
            )}
          </section>
          <section className="surface">
            <h2>النسخ المحفوظة ({sheet.versions.length})</h2>
            {sheet.versions.map((v, i) => (
              <div key={v.id}>
                <small>
                  نسخة {i + 1} ·{' '}
                  {v.saved_at
                    ? new Date(v.saved_at).toLocaleString('ar')
                    : 'وقت الحفظ غير متاح'}
                </small>
                <button
                  className="version4"
                  disabled={busy}
                  key={v.id}
                  aria-pressed={v.id === parent}
                  onClick={() =>
                    navigate(() => {
                      pick(v.id)
                      write(versionText(v) ?? '')
                      draftMode(false)
                    })
                  }
                >
                  <FileText size={16} />
                  {versionLabel(v)}
                </button>
              </div>
            ))}
            {parent && (
              <a
                download
                href={'/api/v1/' + prefix + '/export/' + parent + suffix}
              >
                تصدير النسخة المحددة JSON
              </a>
            )}
            {doc.editable && !reason && (
              <>
                <label>
                  نص النسخة الجديدة
                  <textarea
                    disabled={busy}
                    rows={4}
                    value={body}
                    onChange={(e) => write(e.target.value)}
                  />
                </label>
                <button
                  className="primary4"
                  onClick={save}
                  disabled={busy || !body.trim()}
                >
                  <Save size={16} />
                  حفظ نسخة
                </button>
              </>
            )}
          </section>
        </div>
      )}
    </>
  )
}
export function Library({
  guard,
  user,
  inspect = false,
}: {
  user: User
  guard: Guard
  inspect?: boolean
}) {
  const [reason, justify] = useState('')
  const [deleted, toggle] = useState(false)
  const [chosen, check] = useState<string[]>([])
  async function change() {
    try {
      await request('trash', { keys: chosen, deleted: !deleted })
      check([])
      await load()
    } catch (e) {
      report(message(e))
    }
  }
  const [search, edit] = useState('')
  const [item, select] = useState<Entry | undefined>(() => {
    const match = /^#book\/([a-zA-Z0-9-]{1,80})$/.exec(location.hash)
    return !inspect && match
      ? { id: match[1], title: '', deleted: false }
      : undefined
  })
  const [list, show] = useState<{ items: Entry[]; total: number }>()
  const [error, report] = useState('')
  async function load() {
    report('')
    try {
      show(undefined)
      check([])
      if (inspect && !reason) return
      show(
        await request(
          (inspect ? 'inspection?reason=' + reason + '&' : 'books?') +
            'deleted=' +
            deleted +
            '&q=' +
            encodeURIComponent(search),
        ),
      )
    } catch (e) {
      report(message(e))
    }
  }
  useEffect(() => {
    load()
  }, [reason, deleted])
  if (item)
    return (
      <Reader
        guard={guard}
        reason={reason}
        user={user}
        entry={item}
        back={() => {
          history.replaceState(null, '', '/')
          select(undefined)
        }}
      />
    )
  return (
    <section className="surface">
      <h1>{inspect ? 'اطلاع الإدارة' : 'مكتبتي'}</h1>
      {inspect && (
        <label>
          سبب الاطلاع المسجّل
          <select
            value={reason}
            onChange={(e) => {
              show(undefined)
              justify(e.target.value)
            }}
          >
            <option value="">حدّد السبب</option>
            <option value="support">دعم المستخدم</option>
            <option value="quality">فحص الجودة</option>
            <option value="incident">متابعة بلاغ</option>
          </select>
        </label>
      )}
      <div className="tools4">
        <button aria-pressed={deleted} onClick={() => toggle(!deleted)}>
          {deleted ? 'المستندات الحالية' : 'المحذوفات'}
        </button>
        {!inspect && chosen.length > 0 && (
          <button onClick={change}>
            {deleted ? 'استعادة المحدد' : 'نقل المحدد إلى المحذوفات'}
          </button>
        )}
      </div>
      <form
        className="tools4"
        onSubmit={(e) => {
          e.preventDefault()
          load()
        }}
      >
        <input
          type="search"
          placeholder="ابحث في مستنداتي"
          aria-label="بحث في المكتبة"
          value={search}
          onChange={(e) => edit(e.target.value)}
        />
        <button>بحث</button>
      </form>
      {error ? (
        <p role="alert">{error}</p>
      ) : list ? (
        <>
          <p>عدد المستندات · {list.total}</p>
          {list.items.map((x) => (
            <div key={x.id} className="book4">
              {!inspect && (
                <input
                  type="checkbox"
                  aria-label={'تحديد ' + x.title}
                  checked={chosen.includes(x.id)}
                  onChange={(e) =>
                    check(
                      e.target.checked
                        ? [...chosen, x.id]
                        : chosen.filter((k) => k !== x.id),
                    )
                  }
                />
              )}
              <button
                disabled={deleted}
                className="version4"
                onClick={() => select(x)}
              >
                <BookOpen size={19} />
                {x.title}
              </button>
            </div>
          ))}
          {!list.total && <p>لا توجد مستندات مطابقة.</p>}
        </>
      ) : (
        <p>
          {inspect && !reason
            ? 'اختر سببًا لفتح سجلات الجهة.'
            : 'جارٍ تحميل المكتبة…'}
        </p>
      )}
    </section>
  )
}
