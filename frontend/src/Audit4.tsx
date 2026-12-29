import { useEffect, useState } from 'react'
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
  async function load() {
    try {
      set(await request<Event[]>('audit'))
      report('')
    } catch (e) {
      report(message(e))
    }
  }
  useEffect(() => {
    load()
  }, [])
  return (
    <section className="surface">
      <h1>سجل التدقيق</h1>
      <p>آخر ٣٠٠ حدث للجهة · بتوقيت المتصفح</p>
      <div className="tools4">
        <input
          type="search"
          placeholder="رقم التتبع أو الإجراء"
          aria-label="بحث في التدقيق"
          value={filter}
          onChange={(e) => search(e.target.value)}
        />
        <button onClick={load}>تحديث السجل</button>
      </div>
      {status && <p role="alert">{status}</p>}
      {items
        .filter((row) => Object.values(row).join(' ').includes(filter))
        .map((row) => (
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
    </section>
  )
}
