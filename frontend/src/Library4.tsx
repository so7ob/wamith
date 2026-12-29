import { useEffect, useState } from 'react'
import { FileText, ArrowRight, BookOpen, Save, Download } from 'lucide-react'
import { request, User, message } from './gateway'

type Entry = { id: string; title: string; deleted: boolean }
type Detail = Entry & {
  editable: boolean
  jobs: { id: string; state: string }[]
  pages: { id: string; number: number }[]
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
  versions: { id: string; body: { text?: string }; provenance: string }[]
  corrections: { line: string; replacement: string }[]
}
type Compare = {
  reading: (string | null)[]
  models: { id: string; name: string }[]
}

function Reader({
  user,
  entry,
  back,
}: {
  user: User
  entry: Entry
  back: () => void
}) {
  const [doc, set] = useState<Detail>()
  const [sheet, open] = useState<Sheet>()
  const [status, report] = useState('')
  const [busy, wait] = useState(false)
  const [compare, view] = useState<Compare>()
  const [body, write] = useState('')
  const [parent, pick] = useState<string>()
  const prefix = 'books/' + entry.id
  async function load(page?: string) {
    wait(true)
    report('')
    view(undefined)
    try {
      if (!page) {
        const d = await request<Detail>(prefix)
        set(d)
        page = d.pages[0]?.id
      }
      if (!page) {
        report('لا تتوفر قراءة لهذه الصفحة')
        return
      }
      const s = await request<Sheet>(prefix + '/pages/' + page)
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
  async function save() {
    if (!sheet || busy) return
    wait(true)
    try {
      await request(prefix + '/pages/' + sheet.page + '/versions', {
        text: body,
        operation: crypto.randomUUID(),
        parent,
      })
      await load(sheet.page)
      report('حُفظت نسخة مستقلة')
    } catch (e) {
      report(message(e))
    } finally {
      wait(false)
    }
  }
  return (
    <>
      <div className="surface">
        <button onClick={back}>
          <ArrowRight size={16} />
          عودة إلى المكتبة
        </button>
        <h1>{entry.title}</h1>
        <div className="tools4">
          {doc?.pages.map((p) => (
            <button
              key={p.id}
              disabled={busy}
              aria-pressed={p.id === sheet?.page}
              onClick={() => load(p.id)}
            >
              صفحة {p.number}
            </button>
          ))}
          {doc && (
            <a href={'/api/v1/' + prefix + '/original'} download>
              <Download size={16} /> تنزيل الأصل
            </a>
          )}
        </div>
        {status && <p role="status">{status}</p>}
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
              <button
                onClick={() =>
                  request<Compare>(prefix + '/pages/' + sheet.page + '/compare')
                    .then(view)
                    .catch((e) => report(message(e)))
                }
              >
                مقارنة صفحة
              </button>
            )}
            {compare && (
              <div className="line4">
                <h3>القراءة والنسخة المحددة</h3>
                <p>{compare.reading.join(' ')}</p>
                <p>{body}</p>
                <small>
                  النماذج المخوّلة ·{' '}
                  {compare.models.map((m) => m.name).join('، ')}
                </small>
              </div>
            )}
          </section>
          <section className="surface">
            <h2>النسخ المحفوظة ({sheet.versions.length})</h2>
            {sheet.versions.map((v) => (
              <button
                className="version4"
                key={v.id}
                aria-pressed={v.id === parent}
                onClick={() => {
                  pick(v.id)
                  write(v.body.text ?? '')
                }}
              >
                <FileText size={16} />
                {v.body.text ?? 'نسخة محفوظة'}
              </button>
            ))}
            {doc.editable && (
              <>
                <label>
                  نص النسخة الجديدة
                  <textarea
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
export function Library({ user }: { user: User }) {
  const [search, edit] = useState('')
  const [item, select] = useState<Entry>()
  const [list, show] = useState<{ items: Entry[]; total: number }>()
  const [error, report] = useState('')
  async function load() {
    report('')
    try {
      show(await request('books?q=' + encodeURIComponent(search)))
    } catch (e) {
      report(message(e))
    }
  }
  useEffect(() => {
    load()
  }, [])
  if (item)
    return <Reader user={user} entry={item} back={() => select(undefined)} />
  return (
    <section className="surface">
      <h1>مكتبتي</h1>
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
            <button key={x.id} className="version4" onClick={() => select(x)}>
              <BookOpen size={19} />
              {x.title}
            </button>
          ))}
          {!list.total && <p>لا توجد مستندات مطابقة.</p>}
        </>
      ) : (
        <p>جارٍ تحميل المكتبة…</p>
      )}
    </section>
  )
}
