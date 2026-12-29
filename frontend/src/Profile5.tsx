import { useEffect, useState } from 'react'
import { request, User, message } from './gateway'

export const defaults = {
  dark: false,
  font: 20,
  leading: '1.9',
  layout: 'both',
  batch: 6,
  boxes: true,
  sync: true,
  rail: 235,
}
export type Display = typeof defaults
export function Profile({
  user,
  dark,
  apply,
}: {
  user: User
  dark: boolean
  apply: (x: Display) => void
}) {
  const [d, set] = useState(user.display || defaults)
  const [status, report] = useState('')
  const [busy, wait] = useState(false)
  useEffect(() => set((x) => ({ ...x, dark })), [dark])
  const role = {
    reader: 'مستخدم عادي',
    premium: 'مستخدم مميز',
    admin: 'مسؤول النظام',
  }[user.role]
  async function save(value: Display) {
    wait(true)
    try {
      const saved = await request<Display>('display', value)
      set(saved)
      apply(saved)
      report('حُفظت التفضيلات')
    } catch (e) {
      report(message(e))
    } finally {
      wait(false)
    }
  }
  return (
    <>
      <section className="surface profile5">
        <h1>الملف الشخصي</h1>
        <h2>{user.label}</h2>
        <div className="tools4">
          <bdi>{user.employee}</bdi>
          <b>{role}</b>
          <span className="tag5">نشط</span>
        </div>
        <dl className="settings4">
          {Object.entries({
            الجهة: user.organization,
            الفرع: user.branch || 'غير مسند',
            'حساب الجهة': user.login,
            البريد: user.email,
            الدخول: user.provider,
          }).map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd>
                <bdi>{v}</bdi>
              </dd>
            </div>
          ))}
        </dl>
        <details>
          <summary>معرّف وميض</summary>
          <bdi>{user.id}</bdi>{' '}
          <button
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(user.id)
                report('نُسخ المعرّف')
              } catch {
                report('انسخ المعرّف يدويًا')
              }
            }}
          >
            نسخ المعرّف
          </button>
        </details>
      </section>
      <form
        className="surface"
        onSubmit={(e) => {
          e.preventDefault()
          save(d)
        }}
      >
        <h2>تفضيلات الواجهة</h2>
        <div className="tools4">
          <label>
            المظهر
            <select
              value={Number(d.dark)}
              onChange={(e) => set({ ...d, dark: e.target.value === '1' })}
            >
              <option value="0">نهاري</option>
              <option value="1">ليلي</option>
            </select>
          </label>
          <label>
            عرض القائمة · {d.rail}
            <input
              type="range"
              min="190"
              max="310"
              value={d.rail}
              onChange={(e) => set({ ...d, rail: +e.target.value })}
            />
          </label>
          <button
            type="button"
            onClick={() => set({ ...d, rail: defaults.rail })}
          >
            استعادة عرض القائمة
          </button>
        </div>
        <h3>القراءة في المحرر</h3>
        <div className="tools4">
          <label>
            حجم الخط بالبكسل
            <select
              name="font"
              value={d.font}
              onChange={(e) => set({ ...d, font: +e.target.value })}
            >
              {Array.from({ length: 13 }, (_, i) => (
                <option key={i}>{16 + i}</option>
              ))}
            </select>
          </label>
          <label>
            ارتفاع السطر
            <select
              value={d.leading}
              onChange={(e) => set({ ...d, leading: e.target.value })}
            >
              {['1.4', '1.65', '1.9', '2.2'].map((n) => (
                <option key={n}>{n}</option>
              ))}
            </select>
          </label>
          <label>
            أسطر كل دفعة
            <select
              value={d.batch}
              onChange={(e) => set({ ...d, batch: +e.target.value })}
            >
              {[4, 6, 8].map((n) => (
                <option key={n}>{n}</option>
              ))}
            </select>
          </label>
          <label>
            تخطيط المراجعة
            <select
              value={d.layout}
              onChange={(e) => set({ ...d, layout: e.target.value })}
            >
              <option value="both">مزدوج</option>
              <option value="original">الأصل</option>
              <option value="text">النص</option>
            </select>
          </label>
        </div>
        <div className="tools4">
          <label>
            <input
              type="checkbox"
              checked={d.sync}
              onChange={(e) => set({ ...d, sync: e.target.checked })}
            />{' '}
            محاذاة السطور ومزامنة التمرير
          </label>
          <label>
            <input
              type="checkbox"
              checked={d.boxes}
              onChange={(e) => set({ ...d, boxes: e.target.checked })}
            />{' '}
            تحديد مناطق النص في الأصل
          </label>
        </div>
        <small>
          تُحفظ الدفعات والتخطيط والمزامنة والتحديد للمحرر المتقدم. حجم الخط
          وارتفاع السطر متاحان في المكتبة.
        </small>
        <p style={{ font: d.font + 'px/' + d.leading + ' Naskh,serif' }}>
          تُقارن النسخة الرقمية بالأصل، وتُسجّل الملاحظات قبل اعتماد النص النهائي.
        </p>
        <div className="tools4">
          <button className="primary4" disabled={busy}>
            حفظ التفضيلات
          </button>
          <button disabled={busy} type="button" onClick={() => save(defaults)}>
            استعادة الافتراضيات
          </button>
        </div>
      </form>
      {status && <p role="status">{status}</p>}
    </>
  )
}

export function useEdges(page: string) {
  useEffect(() => {
    const menus = Array.from(
      document.querySelectorAll<HTMLElement>('.workspace4 nav'),
    )
    function update() {
      for (const el of menus) {
        const max = el.scrollWidth - el.clientWidth
        const x = Math.abs(el.scrollLeft)
        el.dataset.edge = (x > 1 ? 'r' : '') + (x < max - 1 ? 'l' : '')
      }
    }
    const observer = new ResizeObserver(update)
    for (const el of menus) {
      observer.observe(el)
      el.addEventListener('scroll', update)
    }
    update()
    return () => {
      observer.disconnect()
      for (const el of menus) el.removeEventListener('scroll', update)
    }
  }, [page])
}
