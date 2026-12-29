import {
  createContext,
  useContext,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
  type ComponentProps,
} from 'react'
import { X, FileText, ChevronLeft, type LucideIcon } from 'lucide-react'
import type { Account, Prefs } from './data'
import type { Route } from './routes'
export type Session = {
  a: Account
  r: Route
  persist: (data: Partial<Account>) => boolean
  set: (data: Partial<Account>) => void
  pref: (data: Partial<Prefs>) => void
  go: (key: string) => void
  reset: () => void
  notify: (s: string) => void
  switchTo: (role: number, target?: string) => void
}
export const Context = createContext<Session>(null!)
export const useApp = () => useContext(Context)
export function Icon({
  icon: I,
  label,
  ...props
}: { icon: LucideIcon; label: string } & ComponentProps<'button'>) {
  return (
    <button
      type="button"
      title={label}
      aria-label={label}
      {...props}
      className={'icon ' + (props.className || '')}
    >
      <I size={18} />
    </button>
  )
}
export function Brand({ small = false }: { small?: boolean }) {
  return (
    <span
      role="img"
      aria-label="وميض، الذكاء البصري للحرف العربي"
      className={small ? 'symbol' : 'brand'}
    >
      {small ? 'و' : 'وميض'}
    </span>
  )
}
export function Modal({
  title,
  close,
  children,
  side = false,
}: {
  title: string
  close: () => void
  children: ReactNode
  side?: boolean
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useLayoutEffect(() => {
    const prev = document.activeElement as HTMLElement,
      d = ref.current!
    d.showModal()
    return () => {
      d.close()
      prev?.focus({ preventScroll: true })
    }
  }, [])
  return (
    <dialog
      onKeyDown={(e) => {
        if (e.key !== 'Tab') return
        const els = Array.from(
          e.currentTarget.querySelectorAll<HTMLElement>(
            'button:enabled,input:enabled,textarea,select,[tabindex="0"]',
          ),
        ).filter((el) => el.offsetWidth)
        if (document.activeElement === (e.shiftKey ? els[0] : els.at(-1))) {
          e.preventDefault()
          ;(e.shiftKey ? els.at(-1) : els[0])?.focus()
        }
      }}
      aria-label={title}
      className={side ? 'drawer' : ''}
      ref={ref}
      onCancel={(e) => {
        e.preventDefault()
        close()
      }}
      onClick={(e) => {
        if (e.target === ref.current) close()
      }}
    >
      <div>
        <header className="between">
          <h2>{title}</h2>
          <Icon label="إغلاق" icon={X} onClick={close} />
        </header>
        <section className="stack">{children}</section>
      </div>
    </dialog>
  )
}
export function Field({
  label,
  children,
}: {
  label: string
  children: ReactNode
}) {
  return (
    <label className="field">
      {label}
      {children}
    </label>
  )
}
export function Entry({
  name,
  hint,
  action,
  icon: I = FileText,
  children,
}: {
  name: string
  hint?: string
  action: () => void
  icon?: LucideIcon
  children?: ReactNode
}) {
  return (
    <button className="entry" onClick={action}>
      <span className="tile">
        <I />
      </span>
      <span className="grow">
        {name}
        <small>{hint}</small>
      </span>
      {children}
      <ChevronLeft size={16} />
    </button>
  )
}
export function Progress({ n }: { n: number }) {
  return <progress value={n} max={100} aria-label={n + '%'} />
}
export function Empty({
  message,
  children,
}: {
  message: string
  children?: ReactNode
}) {
  return (
    <div className="card empty" role="status">
      <FileText />
      <h2>{message}</h2>
      {children}
    </div>
  )
}
export function useWidth() {
  const [width, update] = useState(window.innerWidth)
  useEffect(() => {
    const fn = () => update(window.innerWidth)
    window.addEventListener('resize', fn)
    return () => window.removeEventListener('resize', fn)
  }, [])
  return width
}
export function Grid({ cols, rows }: { cols: string[]; rows: ReactNode[][] }) {
  return (
    <div className="tableWrap" tabIndex={0}>
      <table>
        <thead>
          <tr>
            {cols.map((c) => (
              <th key={c}>{c}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>
              {row.map((v, j) => (
                <td key={j}>{v}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
export function Settings({ editor = false }: { editor?: boolean }) {
  const {
    a: { prefs: p },
    pref,
    reset,
  } = useApp()
  return (
    <div className={editor ? 'stack' : 'two preferences'}>
      {!editor && (
        <section className="card stack">
          <h2>تخصيص العرض</h2>
          <Brand />
          <label>
            <input
              type="checkbox"
              checked={p.dark}
              onChange={() => pref({ dark: !p.dark })}
            />{' '}
            المظهر الداكن
          </label>
          <label>
            <input
              type="checkbox"
              checked={p.dense}
              onChange={() => pref({ dense: !p.dense })}
            />{' '}
            قائمة مكثفة
          </label>
          <label>
            <input
              type="checkbox"
              checked={p.columns}
              onChange={() => pref({ columns: !p.columns })}
            />{' '}
            أعمدة الصفحات والتاريخ
          </label>
          <Field label={'عرض القائمة · ' + p.width}>
            <input
              type="range"
              min={220}
              max={310}
              value={p.width}
              onChange={(e) => pref({ width: +e.target.value })}
            />
          </Field>
        </section>
      )}
      <section className="card stack">
        <h2>القراءة في المحرر</h2>
        <div className="row wrap">
          {(
            [
              [
                'font',
                'حجم الخط',
                Array.from({ length: 13 }, (_, i) => i + 16),
              ],
              ['leading', 'ارتفاع السطر', [1.4, 1.65, 1.9, 2.2]],
              ['batch', 'أسطر كل دفعة', [4, 6, 8]],
            ] as const
          ).map(([key, label, values]) => (
            <Field key={key} label={label}>
              <select
                value={p[key]}
                onChange={(e) => pref({ [key]: +e.target.value })}
              >
                {values.map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </select>
            </Field>
          ))}
        </div>
        <Field label="تخطيط المراجعة">
          <select
            value={p.mode}
            onChange={(e) => pref({ mode: e.target.value as Prefs['mode'] })}
          >
            <option value="both">مزدوج</option>
            <option value="orig">الأصل فقط</option>
            <option value="text">النص فقط</option>
          </select>
        </Field>
        <label>
          <input
            type="checkbox"
            checked={p.sync}
            onChange={() => pref({ sync: !p.sync })}
          />{' '}
          مزامنة التمرير
        </label>
        <label>
          <input
            type="checkbox"
            checked={p.boxes}
            onChange={() => pref({ boxes: !p.boxes })}
          />{' '}
          تحديد مناطق النص
        </label>
        <small>
          يتغير عدد الأسطر المعروضة فقط. تُحفظ التفضيلات تلقائيًا في هذا المتصفح.
        </small>
      </section>
      {!editor && (
        <button
          className="danger"
          onClick={() => {
            if (confirm('إعادة ضبط بيانات هذا الحساب التجريبي فقط؟')) reset()
          }}
        >
          إعادة ضبط الحساب التجريبي
        </button>
      )}
    </div>
  )
}
