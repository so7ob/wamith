import { useState, useEffect, useLayoutEffect, useRef } from 'react'
import { createPortal } from 'react-dom'
import {
  MapPin,
  NotebookPen,
  User,
  Layers,
  LayoutGrid,
  ArrowLeft,
  LibraryBig,
  ListChecks,
  SquarePen,
  LayoutDashboard,
  Printer,
  Upload,
} from 'lucide-react'
import { routes, route, allowed } from './routes'
import { roles, read, write } from './data'
import {
  Brand as Mark,
  Modal,
  Entry,
  Brand,
  useApp,
  Field,
  Grid,
  Progress,
  Empty,
  Icon,
} from './ui'
import { Paper } from './pages'
import { importNotes, reviewKey, serialize, type Note } from './notes'
import './review.css'
function Gallery() {
  const [open, show] = useState(''),
    [value, change] = useState(''),
    [state, status] = useState('تحميل')
  return (
    <div className="stack">
      <section className="card row wrap">
        <Mark />
        <div className="grow">
          <h2>وميض · Wamith</h2>
          <p>نموذج التشكيل · جَمَالُ الحَرْفِ · Noto 123</p>
          <small>
            بدّل المظهر ثم استخدم Tab و Escape لاختبار التركيز والإغلاق.
          </small>
        </div>
        {['--blue', '--ink', '--green', '--amber', '--red'].map((v) => (
          <span
            className="swatch"
            key={v}
            title={v}
            style={{ background: 'var(' + v + ')' }}
          />
        ))}
      </section>
      <div className="card row wrap">
        <button className="primary" onClick={() => show('حوار')}>
          فتح حوار
        </button>
        <button onClick={() => show('درج')}>فتح درج</button>
        <button disabled>معطّل</button>
        <Icon
          label="تلميح الطباعة"
          icon={Printer}
          onClick={() => window.print()}
        />
        <kbd>Ctrl K</kbd>
        <span className="badge">جاهز</span>
        <span className="warning">يحتاج مراجعة</span>
      </div>
      <div className="card stack">
        <Field label="العنوان">
          <input
            value={value}
            aria-invalid={value.length > 20}
            onChange={(e) => change(e.target.value)}
          />
        </Field>
        {value.length > 20 && (
          <p role="alert">العنوان طويل. اختصره إلى 20 حرفًا.</p>
        )}
        <Field label="حالة المكوّن">
          <select value={state} onChange={(e) => status(e.target.value)}>
            {['تحميل', 'فراغ', 'فشل', 'رفض', 'نجاح'].map((x) => (
              <option key={x}>{x}</option>
            ))}
          </select>
        </Field>
        {state === 'تحميل' ? (
          <>
            <p>جارٍ التحميل</p>
            <Progress n={45} />
          </>
        ) : state === 'فراغ' ? (
          <Empty message="لا توجد نتائج" />
        ) : state === 'نجاح' ? (
          <div className="badge" role="status">
            نجحت التجربة
          </div>
        ) : (
          <p role="alert">
            {state === 'رفض'
              ? 'رُفض الوصول. راجع صلاحية الحساب.'
              : 'فشل التحميل. اختر عينة محلية أخرى.'}
          </p>
        )}
      </div>
      <Grid
        cols={['الوثيقة', 'النوع', 'الحالة']}
        rows={[['الخطّ العربي · ABC ٢٠٢٦', 'PDF', state]]}
      />
      {open && (
        <Modal title={open} side={open === 'درج'} close={() => show('')}>
          <p>اختبر التركيز ومفتاح Escape.</p>
        </Modal>
      )}
    </div>
  )
}
function selector(el: Element) {
  const path: string[] = []
  while (el !== document.body && el.parentElement) {
    path.unshift(
      el.localName +
        ':nth-of-type(' +
        ([...el.parentElement.children]
          .filter((e) => e.localName === el.localName)
          .indexOf(el) +
          1) +
        ')',
    )
    if (el.id && /^[a-z][\w-]*$/i.test(el.id)) {
      path[0] = '#' + el.id
      break
    }
    el = el.parentElement
  }
  return path.join('>')
}
function elementName(el: Element) {
  return (
    el.getAttribute('aria-label') ||
    el.getAttribute('title') ||
    el.textContent ||
    ''
  )
    .trim()
    .slice(0, 110)
}
function locate(n: Note) {
  const a = n.reassigned || n.location
  const shell = document.getElementById('shell')
  if (!shell) return null
  // A document from a different sample needs explicit confirmation by the reviewer.
  if (!n.reassigned && !a.selector && n.context?.documentId != null) return null
  if (a.selector) {
    try {
      const target = document.querySelector(a.selector)
      if (
        target &&
        shell.contains(target) &&
        !target.closest('details:not([open])') &&
        (!a.tag || target.localName === a.tag) &&
        (!a.label || elementName(target) === a.label)
      )
        return target
    } catch {
      return null
    }
    return null
  }
  const action = a.action?.replace(/^(jump|tab|main):/, '')
  const scope =
    a.region === 'top'
      ? shell.querySelector('.top')
      : shell.querySelector('main,.editor')
  if (!scope) return null
  const matches = [
    ...scope.querySelectorAll('button,input,select,textarea,h1,h2,h3,a,[id]'),
  ].filter((el) => {
    if (
      !el.getClientRects().length ||
      el.closest('dialog,details:not([open])') ||
      (a.tag && el.localName !== a.tag)
    )
      return false
    if (action)
      return ['data-command', 'data-tab', 'data-nav', 'data-control'].some(
        (k) => el.getAttribute(k) === action,
      )
    if (a.elementId)
      return el.id === a.elementId && (!a.label || elementName(el) === a.label)
    return !!a.label && !!a.tag && elementName(el) === a.label
  })
  return matches.length === 1 ? matches[0] : null
}
function Pin({ n, edit }: { n: Note; edit: () => void }) {
  const ref = useRef<HTMLButtonElement>(null)
  useLayoutEffect(() => {
    const place = () => {
      const pos = n.reassigned || n.location,
        el = locate(n)
      if (!ref.current) return
      if (!el) {
        ref.current.style.visibility = 'hidden'
        return
      }
      const rect = el.getBoundingClientRect(),
        x = rect.left + pos.elementX * rect.width,
        y = rect.top + pos.elementY * rect.height
      const scroll = el.closest('main,.scroll,nav')?.getBoundingClientRect()
      Object.assign(ref.current.style, {
        left: x + 'px',
        top: y + 'px',
        visibility:
          rect.width && (!scroll || (y >= scroll.top && y <= scroll.bottom))
            ? 'visible'
            : 'hidden',
      })
    }
    const observer = new ResizeObserver(place)
    const anchor = locate(n)
    if (anchor) observer.observe(anchor)
    observer.observe(document.body)
    observer.observe(document.getElementById('shell')!)
    if (document.querySelector('main'))
      observer.observe(document.querySelector('main')!)
    window.addEventListener('resize', place)
    window.addEventListener('scroll', place, true)
    place()
    return () => {
      observer.disconnect()
      window.removeEventListener('resize', place)
      window.removeEventListener('scroll', place, true)
    }
  })
  return (
    <button
      className="pin"
      ref={ref}
      title={n.comment}
      aria-label="تحرير الملاحظة"
      onClick={edit}
    >
      <MapPin />
    </button>
  )
}
function Workspace() {
  const {
    a: { role, prefs },
    go,
    r,
    switchTo,
    notify,
  } = useApp()
  const key = reviewKey(role)
  const [moving, move] = useState<Note | null>(null)
  const [view, show] = useState(location.hash ? '' : 'guide'),
    [q, query] = useState(''),
    [filter, by] = useState(''),
    [tour, walk] = useState(false)
  const [db, update] = useState(() =>
    read(key, {
      notes: [] as Note[],
      originals: [] as string[],
      draft: null as Note | null,
    }),
  )
  const [err, fail] = useState('')
  const save = (data: Partial<typeof db>) => {
    const next = { ...db, ...data }
    if (!write(key, next)) {
      fail('تعذر الحفظ. صدّر ملاحظاتك ثم تحقق من السعة.')
      return false
    }
    update(next)
    return true
  }
  const { notes, draft } = db
  const pool = allowed(role, true),
    index = pool.indexOf(r)
  const list = pool.filter(
    (x) =>
      (!filter || x.role_in_v41 === +filter) &&
      (x.id + x.key + x.title + x.group_title).includes(q),
  )
  function open(v: string) {
    fail('')
    if (v !== 'pick') move(null)
    show(v)
  }
  function edit(n: Note) {
    if (
      draft?.comment &&
      draft.id !== n.id &&
      !confirm('استبدال المسودة الحالية؟')
    )
      return
    if (save({ draft: n })) open('edit')
  }
  function jump(k: string) {
    go(k)
    open('')
  }
  function exportNotes() {
    const a = document.createElement('a')
    a.href = URL.createObjectURL(
      new Blob([serialize(notes)], { type: 'application/json' }),
    )
    a.download = 'wamith-notes.json'
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 500)
  }
  async function ingest(file?: File) {
    if (!file) return
    try {
      if (file.size > 1500000) throw Error()
      const raw = await file.text()
      const own = importNotes(raw, localStorage).find(
        (change) => change.id === role,
      )
      if (own) update(own.next)
      fail(
        'أضيفت لهذا الحساب ' +
          (own?.added || 0) +
          ' ملاحظة. لكل دور قائمته وتصديره.',
      )
    } catch {
      fail('تعذر الاستيراد. تحقق من الصيغة ودور الحساب. بقيت المسودة محفوظة.')
    }
  }
  useEffect(() => {
    if (view !== 'pick') return
    function position(e: MouseEvent) {
      e.preventDefault()
      e.stopPropagation()
      const el =
        (e.target as Element).closest(
          'button,a,input,select,textarea,summary',
        ) || (e.target as HTMLElement)
      if (el.closest('.pick,.pin,.tour')) {
        open('')
        return
      }
      const box = el.getBoundingClientRect()
      if (
        !box.width ||
        !box.height ||
        !document.getElementById('shell')?.contains(el)
      )
        return
      const anchor = {
        selector: selector(el),
        tag: el.localName,
        label: elementName(el),
        region: el.closest('header') ? 'top' : 'content',
        elementX: Math.min(1, Math.max(0, (e.clientX - box.left) / box.width)),
        elementY: Math.min(1, Math.max(0, (e.clientY - box.top) / box.height)),
      }
      if (moving) {
        if (moving.screen.key !== r.key) return open('')
        if (
          save({
            notes: notes.map((x) =>
              x.id === moving.id ? { ...x, reassigned: anchor } : x,
            ),
            draft:
              draft?.id === moving.id
                ? { ...draft, reassigned: anchor }
                : draft,
          })
        )
          open('')
        return
      }
      edit({
        id: crypto.randomUUID(),
        comment: '',
        category: 'سهولة الاستخدام',
        priority: 'عادية',
        screen: { key: r.key, number: r.id, title: r.title },
        role: { id: role, name: roles[role] },
        theme: prefs.dark ? 'dark' : 'light',
        createdAt: new Date().toISOString(),
        context: { tab: r.selected_tab },
        location: anchor,
      })
    }
    window.addEventListener('click', position, true)
    return () => window.removeEventListener('click', position, true)
  }, [view, r, db, moving])
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && ['guide', 'pick'].includes(view)) open('')
      if (!view && e.altKey && ['KeyN', 'KeyM'].includes(e.code)) {
        e.preventDefault()
        open(e.code === 'KeyN' ? 'pick' : 'notes')
      }
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [view])
  const start = view === 'guide'
  useLayoutEffect(() => {
    document.getElementById('shell')!.inert = start
    return () => {
      document.getElementById('shell')!.inert = false
    }
  }, [start])
  const file = (
    <label className="import">
      <Upload /> استيراد الملاحظات
      <input
        aria-label="استيراد الملاحظات"
        type="file"
        accept=".json"
        onChange={(e) => {
          void ingest(e.target.files?.[0])
          e.target.value = ''
        }}
      />
    </label>
  )
  const titles: Record<string, string> = {
    roles: 'اختيار حساب تجريبي',
    atlas: 'دليل الشاشات',
    notes: 'ملاحظاتي',
    edit: 'تحرير الملاحظة',
  }
  return (
    <>
      <button
        className="link atlas"
        aria-label="دليل الشاشات"
        onClick={() => open('atlas')}
      >
        <LayoutGrid />
        <span>دليل الشاشات</span>
      </button>
      <button
        className="soft role"
        aria-label="اختيار حساب تجريبي"
        onClick={() => open('roles')}
      >
        <User />
        <span>{roles[role]}</span>
      </button>
      <div className="dock">
        <button
          className="primary"
          aria-label="أضف ملاحظة"
          onClick={() => open('pick')}
        >
          <MapPin />
          <span>أضف ملاحظة</span>
        </button>
        <button aria-label="ملاحظاتي" onClick={() => open('notes')}>
          <NotebookPen />
          <span>ملاحظاتي</span>
          {notes.length}
        </button>
      </div>
      {createPortal(
        <>
          {start && (
            <div className="guide">
              <div className="invitation stack">
                <div className="between">
                  <Brand />
                  <span className="chip">
                    <Layers /> استوديو الواجهات <bdi>V4.1</bdi>
                  </span>
                </div>
                <section className="hero intro">
                  <div className="stack">
                    <b>● دعوة لمراجعة تجربة الاستخدام</b>
                    <h1>وميض، من الصورة إلى النصّ</h1>
                    <p>
                      راجع تصميم الواجهات من منظور المستخدم العادي والمميّز
                      ومسؤول النظام. اختر الحساب من أعلى مساحة العمل لاستعراض
                      شاشاته.
                    </p>
                    <div className="row wrap">
                      <button onClick={() => jump('home')}>
                        بدء التجربة <ArrowLeft />
                      </button>
                      <button onClick={() => open('atlas')}>
                        <LibraryBig /> دليل الشاشات
                      </button>
                    </div>
                    <p>
                      نموذج تفاعلي ببيانات تجريبية. لا تُرسل الملفات أو الملاحظات
                      تلقائيًا.
                    </p>
                  </div>
                  <Paper />
                </section>
                <div className="between">
                  <h2>ابدأ من مساحة العمل</h2>
                  <button className="link" onClick={() => open('roles')}>
                    142 شاشة · اختر حسابًا
                  </button>
                </div>
                <div className="metrics">
                  {['library', 'jobs', 'editor', 'admin'].map((k, i) => (
                    <div className="card" key={k}>
                      <Entry
                        name={route(k)!.group_title}
                        hint={
                          [
                            'جرّب التبويبات الستة',
                            'تابع حالة كل مهمة',
                            'قارن الأصل بالنص',
                            'بحساب المسؤول',
                          ][i]
                        }
                        icon={
                          [LibraryBig, ListChecks, SquarePen, LayoutDashboard][
                            i
                          ]
                        }
                        action={() =>
                          i === 3 && role !== 2 ? open('roles') : jump(k)
                        }
                      />
                    </div>
                  ))}
                </div>
                <section className="card stack">
                  <h2>كيف تشارك ملاحظاتك؟</h2>
                  <div className="three">
                    <p>١ اختر «أضف ملاحظة» ثم انقر الموضع.</p>
                    <p>٢ اكتب اقتراحك ثم اختر «حفظ الملاحظة».</p>
                    <p>٣ من «ملاحظاتي» صدّر جميع الملاحظات إلى ملف JSON.</p>
                  </div>
                </section>
                <div className="between">
                  <small>
                    تُحفظ الملاحظات في المتصفح لكل حساب. صدّرها قبل نقل الملف.
                  </small>
                  {file}
                </div>
                {err}
              </div>
            </div>
          )}
          {tour && (
            <div className="tour">
              <button disabled={!index} onClick={() => go(pool[index - 1].key)}>
                السابق
              </button>
              {r.id}
              <button
                disabled={index === pool.length - 1}
                onClick={() => go(pool[index + 1].key)}
              >
                التالي
              </button>
              <Icon
                icon={Printer}
                label="طباعة الشاشة"
                onClick={() => window.print()}
              />
              <button onClick={() => walk(false)}>إنهاء التجول</button>
            </div>
          )}
          {view === 'pick' && (
            <button className="pick">اختر موضع الملاحظة · إلغاء</button>
          )}
          {notes
            .filter((n) => n.screen.key === r.key)
            .map((n) => (
              <Pin key={n.id} n={n} edit={() => edit(n)} />
            ))}
          {titles[view] && (
            <Modal title={titles[view]} close={() => open('')}>
              {view === 'roles' &&
                roles.map((name, i) => (
                  <button
                    key={i}
                    data-role={i}
                    onClick={() => {
                      switchTo(i)
                      open('')
                    }}
                  >
                    {name}
                  </button>
                ))}
              {view === 'atlas' && (
                <>
                  <div className="row wrap">
                    <input
                      aria-label="بحث الدليل"
                      placeholder="اسم الشاشة أو رقمها"
                      value={q}
                      onChange={(e) => query(e.target.value)}
                    />
                    <select
                      aria-label="الدور"
                      value={filter}
                      onChange={(e) => by(e.target.value)}
                    >
                      <option value="">المتاح لحسابي</option>
                      {roles.slice(0, role + 1).map((name, i) => (
                        <option key={i} value={i}>
                          {name}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="row wrap">
                    <button
                      onClick={() => {
                        walk(true)
                        jump(list[0].key)
                      }}
                      disabled={!list.length}
                    >
                      تجول
                    </button>
                    <button onClick={() => window.print()}>طباعة</button>
                    <button onClick={() => open('guide')}>الإرشاد</button>
                    <button onClick={() => open('roles')}>الحساب</button>
                    {list.length} / {routes.length}
                  </div>
                  {list.map((x) => (
                    <Entry
                      key={x.id}
                      name={x.id + ' · ' + x.title}
                      hint={x.group_title + ' · ' + x.delivery_stage}
                      action={() => jump(x.key)}
                    />
                  ))}
                </>
              )}
              {view === 'edit' && draft && (
                <>
                  <span>
                    {draft.screen.number} · {draft.screen.title}
                  </span>
                  <Field label="الملاحظة">
                    <textarea
                      rows={4}
                      value={draft.comment}
                      onChange={(e) =>
                        save({ draft: { ...draft, comment: e.target.value } })
                      }
                    />
                  </Field>
                  <button
                    disabled={!draft.comment.trim()}
                    className="primary"
                    onClick={() => {
                      if (
                        save({
                          notes: [
                            ...notes.filter((n) => n.id !== draft.id),
                            draft,
                          ],
                          draft: null,
                        })
                      )
                        open('')
                    }}
                  >
                    حفظ الملاحظة
                  </button>
                  <button
                    className="danger"
                    onClick={() => {
                      if (
                        confirm('حذف هذه الملاحظة؟') &&
                        save({
                          notes: notes.filter((n) => n.id !== draft.id),
                          draft: null,
                        })
                      )
                        open('notes')
                    }}
                  >
                    حذف
                  </button>
                </>
              )}
              {view === 'notes' && (
                <>
                  {draft && (
                    <button onClick={() => open('edit')}>
                      استعادة المسودة
                    </button>
                  )}
                  <button onClick={exportNotes}>تصدير جميع الملاحظات</button>
                  {file}
                  {notes.map((n) => (
                    <div className="card stack" key={n.id}>
                      <b>
                        {n.screen.number} · {n.screen.title}
                      </b>
                      <span>{n.comment}</span>
                      {n.screen.key === r.key && (
                        <small>
                          {locate(n)?.getClientRects().length
                            ? 'مرتبط بالعنصر'
                            : 'يحتاج إعادة تعيين الموضع'}
                        </small>
                      )}
                      <div className="row wrap">
                        <button onClick={() => edit(n)}>تحرير</button>
                        <button onClick={() => jump(n.screen.key)}>
                          الموضع
                        </button>
                        <button
                          onClick={() => {
                            go(n.screen.key)
                            move(n)
                            open('pick')
                          }}
                        >
                          إعادة تعيين الموضع
                        </button>
                        <button
                          disabled={!!n.task}
                          onClick={() => {
                            if (
                              save({
                                notes: notes.map((x) =>
                                  x === n
                                    ? {
                                        ...n,
                                        task: 'مهمة محلية · ' + n.screen.number,
                                      }
                                    : x,
                                ),
                              })
                            )
                              notify('أضيفت مهمة محلية')
                          }}
                        >
                          {n.task || 'تحويل إلى مهمة'}
                        </button>
                      </div>
                    </div>
                  ))}
                </>
              )}
              {err && <p role="status">{err}</p>}
            </Modal>
          )}
        </>,
        document.body,
      )}
    </>
  )
}
export function Review() {
  return <Workspace key={useApp().a.role} />
}
export { Gallery }
