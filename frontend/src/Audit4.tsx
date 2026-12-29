import { useEffect, useState, useRef } from 'react'
import { request, message } from './gateway'
type Event = {
  id: number
  at: string
  actor: string | null
  action: string
  reference: string
  result: string
  reason: string
  trace: string
}
export function Audit() {
  const [items, set] = useState<Event[]>([])
  const [filter, search] = useState('')
  const [status, report] = useState('')
  const generation = useRef(0)
  const [busy, wait] = useState(false)
  const [more, show] = useState(false)
  const path = '?q=' + encodeURIComponent(filter.trim())
  async function load(append = false) {
    const ticket = ++generation.current
    wait(true)
    report('')
    const cursor =
      append && items.length ? '&before=' + items[items.length - 1].id : ''
    try {
      const rows = await request<Event[]>('audit' + path + cursor)
      if (ticket !== generation.current) return
      set((previous) => (append ? [...previous, ...rows] : rows))
      show(rows.length === 300)
    } catch (e) {
      if (ticket === generation.current) report(message(e))
    } finally {
      if (ticket === generation.current) wait(false)
    }
  }
  useEffect(() => {
    const timer = setTimeout(() => load(), 200)
    return () => clearTimeout(timer)
  }, [filter])
  return (
    <section className="surface">
      <h1>سجل التدقيق</h1>
      <p>البحث في كل أحداث الجهة · ٣٠٠ حدث في الدفعة · بتوقيت المتصفح</p>
      <div className="tools4">
        <input
          type="search"
          placeholder="رقم التتبع أو الإجراء"
          aria-label="بحث في التدقيق"
          value={filter}
          maxLength={160}
          onChange={(e) => {
            generation.current++
            set([])
            show(false)
            search(e.target.value)
          }}
        />
        <button onClick={() => load()}>تحديث السجل</button>
        <a download href={'/api/v1/audit/export' + path}>
          تصدير السجل
        </a>
      </div>
      <p>
        يشمل التصدير كل النتائج المطابقة مع إخفاء الأسماء والمراجع والأسباب.
      </p>
      {busy && <p role="status">جارٍ البحث…</p>}
      {!busy && !status && !items.length && <p>لا توجد أحداث مطابقة.</p>}
      {status && <p role="alert">{status}</p>}
      {items.map((row) => (
        <details className="event4" key={row.id}>
          <summary>
            <b>{row.result === 'ok' ? 'نجاح' : 'رفض'}</b> ·{' '}
            <bdi>{row.action}</bdi> · {new Date(row.at).toLocaleString('ar')}
          </summary>
          <p>
            الفاعل · <bdi>{row.actor || 'دون جلسة'}</bdi>
          </p>
          <p>
            المرجع · <bdi>{row.reference}</bdi>
          </p>
          <p>
            السبب · <bdi>{row.reason || '—'}</bdi>
          </p>
          <p>
            التتبع · <bdi>{row.trace}</bdi>
          </p>
        </details>
      ))}
      {more && (
        <button disabled={busy} onClick={() => load(true)}>
          الأحداث الأقدم
        </button>
      )}
    </section>
  )
}
