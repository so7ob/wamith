import { jobs, progress, units, extent, rangeLabel } from './jobs'
import { useState, useLayoutEffect } from 'react'
import {
  Plus,
  Star,
  Files,
  Ellipsis,
  List,
  LayoutGrid,
  BookOpen,
  ListChecks,
  Award,
  ArrowLeft,
  ChevronLeft,
  SlidersHorizontal,
  FileText,
  UploadCloud,
  SquarePen,
  ScanText,
  Image,
  File,
} from 'lucide-react'
import {
  roles,
  sampleLines,
  models,
  comparePage,
  selectDoc,
  initialList,
} from './data'
import {
  useApp,
  Modal,
  Icon,
  Brand,
  Grid,
  Settings,
  Progress,
  Entry,
  Empty,
  Field,
} from './ui'
import { Representation } from './representations'
export function Paper() {
  return (
    <div className="art" aria-hidden>
      <div className="sheet">
        فنون الخط العربي
        <hr />
        <hr />
        <hr />
        <hr />
        <em>جَمَالُ الحَرْفِ</em>
        <hr />
        <hr />
        <hr />
      </div>
    </div>
  )
}
export function Metrics({ items }: { items: (string | number)[][] }) {
  return (
    <div className="metrics">
      {items.map(([title, n], i) => {
        const I = [Files, BookOpen, ListChecks, Award][i % 4]
        return (
          <section className="card row" key={title}>
            <span className="tile">
              <I />
            </span>
            <div>
              <small>{title}</small>
              <strong>{n}</strong>
            </div>
          </section>
        )
      })}
    </div>
  )
}
function Home() {
  const { a, go, set } = useApp(),
    f = a.files.find((x) => x.id === a.book.id) || a.files[0]
  return (
    <div className="stack">
      <section className="hero">
        <div className="stack">
          <span>
            <BookOpen /> استكمال المراجعة
          </span>
          <h1>{f.title}</h1>
          <span>
            {f.kind === 'DOCX'
              ? extent(f)
              : 'توقفت عند الصفحة ' + a.book.page + ' من ' + f.pages}{' '}
            · {f.folder}
          </span>
          <Progress n={(100 * a.book.page) / units(f)} />
          <div className="row wrap">
            <button
              onClick={() => {
                set({ origin: 'home' })
                go(f.kind === 'DOCX' ? 'result' : 'editor')
              }}
            >
              <ArrowLeft />
              متابعة المراجعة
            </button>
            <button onClick={() => go('upload')}>
              <Plus />
              تحويل جديد
            </button>
            <button onClick={() => go('library')}>
              <Files />
              تحويلاتي
            </button>
          </div>
        </div>
        <Paper />
      </section>
      <Metrics
        items={[
          ['المستندات', a.files.length],
          [
            'صفحة في المكتبة',
            a.files.reduce((s, d) => s + (d.kind === 'DOCX' ? 0 : d.pages), 0),
          ],
          ['مهام نشطة', 4],
          ['نقاط مكتسبة', 40],
        ]}
      />
      <div className="two wide">
        <section className="card">
          <div className="between">
            <h2>أحدث المستندات</h2>
            <button className="link" onClick={() => go('library')}>
              عرض الكل <ChevronLeft />
            </button>
          </div>
          {a.files.slice(0, 5).map((d) => (
            <Entry
              key={d.id}
              name={d.title}
              hint={d.folder + ' · ' + d.kind}
              action={() => {
                set({ ...selectDoc(a, d.id), origin: 'home' })
                go(d.kind === 'DOCX' ? 'result' : 'editor')
              }}
            >
              <span className={d.state === 'جاهز' ? 'badge' : 'warning'}>
                {d.state}
              </span>
            </Entry>
          ))}
        </section>
        <div className="stack">
          <section className="card stack">
            <div className="between">
              <h2>المهام النشطة</h2>
              <button className="link" onClick={() => go('jobs')}>
                متابعة
              </button>
            </div>
            {jobs
              .slice(0, 2)
              .map((job) => progress(a, job))
              .map(({ key: k, status: s, percent: n, title }) => (
                <div key={k}>
                  <div className="between">
                    {title}
                    <small>{n ? n + '%' : s}</small>
                  </div>
                  <Progress n={n} />
                </div>
              ))}
          </section>
          <section className="card">
            <div className="between">
              <h2>مساهماتي هذا الأسبوع</h2>
              <button className="link" onClick={() => go('ledger')}>
                حركات الرصيد
              </button>
            </div>
            <div className="bars">
              {[4, 7, 11, 6, 10, 8, 5].map((h, i) => (
                <small key={i}>
                  <i style={{ height: h * 6 }} />
                  {'سبت أحد إثنين ثلاثاء أربعاء خميس جمعة'.split(' ')[i]}
                </small>
              ))}
            </div>
            <small>7 كلمات قيد المراجعة</small>
          </section>
        </div>
      </div>
    </div>
  )
}
export function LibraryActions() {
  const {
      a: { list: l },
      set,
      go,
      r,
    } = useApp(),
    [open, show] = useState(false)
  const filter = (patch: Partial<typeof l>) => {
    set({ list: { ...l, ...patch, page: 1, y: 0 } })
    document.querySelector('main')?.scrollTo(0, 0)
  }
  if (!r.is_tab && r.key !== 'tiles')
    return <button onClick={() => go('library')}>عودة إلى تحويلاتي</button>
  return (
    <div className="row libraryActions">
      <input
        type="search"
        aria-label="بحث في تحويلاتي"
        placeholder="بحث في تحويلاتي"
        value={l.query}
        onChange={(e) => filter({ query: e.target.value })}
      />
      <Icon
        icon={SlidersHorizontal}
        label="تصفية وفرز"
        onClick={() => show(true)}
      />
      <Icon
        icon={List}
        label="عرض القائمة"
        aria-pressed={!l.cards}
        onClick={() => {
          filter({ cards: false })
          if (r.key === 'tiles') go('library')
        }}
      />
      <Icon
        icon={LayoutGrid}
        label="عرض البطاقات"
        aria-pressed={l.cards || r.key === 'tiles'}
        onClick={() => filter({ cards: true })}
      />
      <Icon
        className="primary"
        icon={Plus}
        label="رفع ملف"
        onClick={() => go('upload')}
      />
      {open && (
        <Modal title="تصفية وفرز" close={() => show(false)}>
          <Field label="الحالة">
            <select
              value={l.filter}
              onChange={(e) => filter({ filter: e.target.value })}
            >
              <option value="">الكل</option>
              <option>جاهز</option>
              <option>تحتاج مراجعة</option>
            </select>
          </Field>
          <Field label="الفرز">
            <select
              value={l.sort}
              onChange={(e) => filter({ sort: e.target.value })}
            >
              <option value="recent">آخر تحديث</option>
              <option value="title">الاسم</option>
              <option value="pages">الصفحات</option>
            </select>
          </Field>
          <button className="primary" onClick={() => show(false)}>
            تطبيق
          </button>
        </Modal>
      )}
    </div>
  )
}
function Library() {
  const { a, set, go, r, notify } = useApp(),
    l = a.list,
    k = r.key
  const [id, pick] = useState(''),
    d = a.files.find((x) => x.id === (id || a.book.id)) || a.files[0]
  const patch = (change: Partial<typeof d>) => {
    set({
      files: a.files.map((x) => (x.id === d.id ? { ...d, ...change } : x)),
    })
    pick('')
  }
  const items = a.files
    .filter((f) =>
      k === 'bin'
        ? f.bin
        : k === 'archive'
          ? f.archive
          : k === 'favorites'
            ? f.fav && !f.bin
            : k === 'empty'
              ? false
              : !f.bin && !f.archive,
    )
    .filter(
      (f) =>
        (f.title + ' ' + f.folder).includes(l.query) &&
        (!l.filter || f.state === l.filter),
    )
  if (l.sort === 'title')
    items.sort((x, y) => x.title.localeCompare(y.title, 'ar'))
  if (l.sort === 'pages') items.sort((x, y) => units(y) - units(x))
  const size = 18,
    page = Math.min(l.page, Math.max(1, Math.ceil(items.length / size))),
    cards = l.cards || k === 'tiles'
  useLayoutEffect(() => {
    const m = document.querySelector('main')!
    m.scrollTop = l.y
    m.querySelector<HTMLElement>('[data-selected=true] button')?.focus({
      preventScroll: true,
    })
  }, [])
  function open(f: typeof d, target: string) {
    set({
      ...selectDoc(a, f.id),
      origin: k,
      list: {
        ...l,
        selected: f.id,
        y: document.querySelector('main')!.scrollTop,
      },
    })
    go(target)
  }
  if (k === 'result')
    return (
      <section className="card stack">
        <h2>النص المستخرج · مستند مكتبي</h2>
        <p>معاينة نصية تمثيلية دون قراءة ضوئية.</p>
        <textarea
          aria-label="النص المستخرج"
          rows={10}
          defaultValue={sampleLines.join('\n')}
        />
        <button onClick={() => go('library')}>تحويلاتي</button>
      </section>
    )
  if (k === 'details' || k === 'reread')
    return (
      <div className="card stack">
        <h2>{r.title}</h2>
        <p>
          {d.title} · {extent(d)}
        </p>
        {k === 'details' ? (
          <Field label="العنوان">
            <input
              value={d.title}
              onChange={(e) => patch({ title: e.target.value })}
            />
          </Field>
        ) : (
          <Field label="نطاق الصفحات">
            <input defaultValue="1-3" />
          </Field>
        )}
        <button onClick={() => go('editor')}>العودة إلى المحرر التجريبي</button>
      </div>
    )
  if (k === 'folders')
    return (
      <div className="metrics">
        {['رحلات', 'مراجع', 'دراسات'].map((folder) => (
          <button
            className="card"
            key={folder}
            onClick={() => {
              set({ list: { ...initialList, query: folder } })
              go('library')
            }}
          >
            {folder} · {a.files.filter((f) => f.folder === folder).length}
          </button>
        ))}
      </div>
    )
  if (k === 'downloadsHub')
    return (
      <div className="card">
        <Entry
          name="نص العينة · TXT"
          hint="يتضمن نصًا مصطنعًا فقط"
          action={() => {
            const link = document.createElement('a')
            link.download = 'sample.txt'
            link.href =
              'data:text/plain;charset=utf-8,' +
              encodeURIComponent(sampleLines.join('\n'))
            link.click()
          }}
        />
      </div>
    )
  if (!items.length)
    return (
      <Empty
        message={k === 'empty' ? 'ابدأ أول تحويل' : 'لا توجد نتائج مطابقة'}
      >
        <button
          onClick={() => {
            set({ list: initialList })
            go(k === 'empty' ? 'upload' : 'library')
          }}
        >
          {k === 'empty' ? 'تحويل جديد' : 'مسح المرشحات'}
        </button>
      </Empty>
    )
  return (
    <div className="stack">
      <div className="between">
        <span>{items.length} مستند</span>
        <small>الصفحة {page}</small>
      </div>
      <div className={cards ? 'cards' : 'catalog'}>
        {!cards && (
          <div className="fileRow headings">
            <span className="grow">المستند</span>
            <span>الحالة</span>
            {a.prefs.columns && (
              <>
                <span className="optional">الصفحات</span>
                <span className="optional">آخر تحديث</span>
              </>
            )}
            <span>الإجراءات</span>
          </div>
        )}
        {items.slice((page - 1) * size, page * size).map((f, i) => (
          <div
            key={f.id}
            className="fileRow"
            data-selected={f.id === l.selected}
          >
            <button
              className="file grow"
              onClick={() => open(f, f.kind === 'DOCX' ? 'result' : 'editor')}
            >
              <span className="tile">
                <FileText />
                {f.kind}
              </span>
              <span>
                {f.title}
                <small>{f.folder}</small>
              </span>
            </button>
            <span>
              <b className={f.state === 'جاهز' ? 'badge' : 'warning'}>
                {f.state}
              </b>
            </span>
            {a.prefs.columns && (
              <>
                <span className="optional">
                  {f.kind === 'DOCX' ? '—' : f.pages}
                </span>
                <span className="optional">منذ {i + 1} ساعة</span>
              </>
            )}
            <div className="row">
              <Icon
                label="تبديل المفضلة"
                icon={Star}
                aria-pressed={f.fav}
                onClick={() =>
                  set({
                    files: a.files.map((x) =>
                      x === f ? { ...f, fav: !f.fav } : x,
                    ),
                  })
                }
              />
              <Icon
                className="optional"
                label="تحرير"
                icon={SquarePen}
                onClick={() => open(f, f.kind === 'DOCX' ? 'result' : 'editor')}
              />
              <Icon
                label="خيارات الملف"
                icon={Ellipsis}
                onClick={() => pick(f.id)}
              />
            </div>
          </div>
        ))}
      </div>
      <div className="row">
        {Array.from({ length: Math.ceil(items.length / size) }, (_, i) => (
          <button
            key={i}
            aria-pressed={page === i + 1}
            onClick={() => {
              set({ list: { ...l, page: i + 1, y: 0 } })
              document.querySelector('main')?.scrollTo(0, 0)
            }}
          >
            {i + 1}
          </button>
        ))}
      </div>
      {id && (
        <Modal title={d.title} close={() => pick('')}>
          <button onClick={() => open(d, 'details')}>بيانات المستند</button>
          <button onClick={() => open(d, 'reread')}>إعادة قراءة نطاق</button>
          <button onClick={() => patch({ archive: !d.archive, bin: false })}>
            {d.archive ? 'إلغاء الأرشفة' : 'أرشفة'}
          </button>
          <button
            onClick={() => {
              patch({ bin: !d.bin, archive: false })
              notify('تحدّثت قائمة العينة')
            }}
          >
            {d.bin ? 'استعادة' : 'نقل إلى السلة'}
          </button>
        </Modal>
      )}
    </div>
  )
}
function Upload() {
  const { a, set, go, r } = useApp(),
    k = r.key
  const [error, warn] = useState('')
  const types = [
    ['pdf', 'ملف PDF', File],
    ['photo', 'صورة', Image],
    ['office', 'مستند مكتبي', FileText],
  ] as const
  const choose = (name: string) => {
    const ext = name.split('.').pop()?.toLowerCase() || ''
    const target = /^(jpg|png|jpeg|webp|tiff?)$/.test(ext)
      ? 'photo'
      : ext === 'pdf'
        ? 'pdf'
        : /^(docx?|pptx?|xlsx?|txt|odt)$/.test(ext)
          ? 'office'
          : ''
    if (!target)
      return warn('نوع غير مدعوم. اختر ملف PDF أو صورة أو مستندًا مكتبيًا.')
    set({ upload: target })
    go(target)
  }
  if (k === 'blocked')
    return (
      <Empty message="تعذّر النموذج الافتراضي">
        <p>القراءة متوقفة. لا يُستخدم بديل تلقائي.</p>
        <button
          onClick={() => {
            set({ available: true })
            go(a.upload || 'pdf')
          }}
        >
          محاكاة عودة النموذج
        </button>
      </Empty>
    )
  if (k === 'preflight')
    return (
      <div className="stack">
        <Metrics
          items={[
            ['ملفات العينة', 3],
            ['جاهز', 2],
            ['يحتاج مراجعة', 1],
            ['إجمالي الصفحات', 30],
          ]}
        />
        <Grid
          cols={['الملف', 'النوع', 'حالة الفحص', 'المتابعة']}
          rows={types.map(([key, label], i) => [
            a.files[[0, 4, 2][i]].title,
            label,
            i ? 'جاهز' : 'صفحات مختلطة',
            <button onClick={() => go(i ? key : 'mixed')}>معاينة</button>,
          ])}
        />
        <small>فحص تمثيلي لملفات العينة فقط</small>
      </div>
    )
  if (k === 'batch')
    return (
      <Empty message="التحويل الجماعي">
        <p>مقترح ينتظر قرار المالك. سيبقى أصل كل ملف مستقلًا.</p>
        <button onClick={() => go('upload')}>اختيار ملف واحد</button>
      </Empty>
    )
  if (k === 'upload')
    return (
      <div className="stack">
        <div className="between">
          <p>اختر نوع المستند وراجع إعدادات القراءة قبل البدء.</p>
          <button onClick={() => go('preflight')}>فحص الملفات</button>
        </div>
        <div className="row steps">
          <b>١ اختيار الملف</b>
          <span>٢ إعداد القراءة</span>
          <span>٣ مراجعة النتيجة</span>
        </div>
        <div className="two wide">
          <div
            className="card empty drop"
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault()
              choose(e.dataTransfer.files[0]?.name || '')
            }}
          >
            <UploadCloud size={56} />
            <h2>اسحب ملفًا أو اختر من جهازك</h2>
            <p>
              نستخدم الامتداد فقط لعرض عينة محلية. لن نقرأ محتوى الملف أو نرسله.
            </p>
            <input
              type="file"
              aria-label="اختر ملفًا"
              onChange={(e) => choose(e.target.files?.[0]?.name || '')}
            />
            {error && <p role="alert">{error}</p>}
          </div>
          <section className="card stack">
            <h2>الملفات المتاحة</h2>
            <p>صورة أو PDF</p>
            <small>تُفتح العينة في المحرر المزدوج للمقارنة والتصحيح.</small>
            <p>مستندات المكتب</p>
            <small>استخراج النص دون قراءة ضوئية</small>
            <Progress n={32} />
            <small>3.2 من 10 غيغابايت · مساحة تجريبية</small>
          </section>
        </div>
        <h2>أو ابدأ بعينة</h2>
        <div className="three">
          {types.map(([key, title, I]) => (
            <button
              className="card"
              key={key}
              onClick={() => {
                set({ upload: key })
                go(key)
              }}
            >
              <I />
              {title}
            </button>
          ))}
        </div>
      </div>
    )
  const office = k === 'office',
    photo = k === 'photo' || k === 'area',
    file = a.files[office ? 2 : photo ? 4 : 0]
  return (
    <div className="two">
      <section className="card stack">
        <h2>{r.title}</h2>
        <h3>
          {file.title} · {file.kind}
        </h3>
        <p>{extent(file)} · عينة محلية</p>
        {k === 'mixed' && <p>الصفحة 1 نصية والصفحة 2 مصوّرة</p>}
        {k === 'area' && (
          <Field label="عرض منطقة القراءة">
            <input type="range" />
          </Field>
        )}
        {office ? (
          <p>استخراج طبقة النص دون OCR</p>
        ) : (
          <>
            <Field label="نموذج القراءة">
              <select
                value={a.selectedModel || models[0]}
                onChange={(e) => set({ selectedModel: e.target.value })}
              >
                {models.slice(0, a.role ? 2 : 1).map((m) => (
                  <option key={m}>{m}</option>
                ))}
              </select>
            </Field>
            <label>
              <input
                type="checkbox"
                checked={!a.available}
                onChange={() => set({ available: !a.available })}
              />{' '}
              محاكاة غياب النموذج الافتراضي
            </label>
            <button onClick={() => go(photo ? 'area' : 'mixed')}>
              {photo ? 'تحديد منطقة القراءة' : 'فحص الصفحات المختلطة'}
            </button>
            {a.role > 0 && (
              <button onClick={() => go('compare')}>مقارنة النماذج</button>
            )}
          </>
        )}
        <button
          className="primary"
          onClick={() => {
            if (!office && !a.available) {
              set({ upload: k })
              return go('blocked')
            }
            set({ ...selectDoc(a, file.id), origin: 'library' })
            go(office ? 'result' : 'editor')
          }}
        >
          {office ? 'عرض النص المستخرج' : 'فتح المحرر'}
        </button>
      </section>
      <section className="card specimen">
        <ScanText />
        {sampleLines.slice(0, 7).map((s) => (
          <p key={s}>{s}</p>
        ))}
      </section>
    </div>
  )
}
function Compare() {
  const { a, set, go, r } = useApp(),
    c = a.compare,
    selected = a.selectedModel
  return (
    <div className="stack">
      <section className="card between">
        <h2>عينة من 24 صفحة</h2>
        <Field label="صفحة المقارنة">
          <select
            value={c.rows[0].page}
            onChange={(e) =>
              set({
                compare: comparePage(a.role, +e.target.value),
                selectedModel: '',
              })
            }
          >
            {Array.from({ length: 24 }, (_, i) => (
              <option key={i}>{i + 1}</option>
            ))}
          </select>
        </Field>
      </section>
      <div className="two">
        {c.rows.map((x) => (
          <section className="card stack" key={x.model}>
            <h2>{x.model}</h2>
            <p className="specimen">{x.text}</p>
            <p>
              ثقة السطر {x.confidence}% · {x.time} ثانية
            </p>
            <button
              aria-pressed={x.model === selected}
              onClick={() => {
                set({
                  selectedModel: x.model,
                  compare: comparePage(a.role, x.page),
                })
                go('chooser')
              }}
            >
              اختيار {x.model}
            </button>
          </section>
        ))}
      </div>
      <div className="card stack">
        <p>
          المقارنة لصفحة واحدة. الصفحات الأخرى المعالجة في المحاكاة{' '}
          <b>{c.remaining}</b> · الرصيد المضاف {c.credit}
        </p>
        {r.key === 'chooser' && (
          <button
            disabled={!selected || !!c.remaining}
            className="primary"
            onClick={() =>
              set({
                compare: comparePage(a.role, c.rows[0].page, selected, true),
              })
            }
          >
            {selected
              ? 'تأكيد ' + selected + ' لبقية الملف'
              : 'اختر نموذجًا أولًا'}
          </button>
        )}
      </div>
    </div>
  )
}
function Jobs() {
  const { r, a, set, go } = useApp()

  const [message, show] = useState('')
  const [number, pick] = useState(1)
  const id = new URLSearchParams(location.hash.split('?')[1]).get('job')
  const selection = jobs.find((j) =>
    id
      ? j.id === id && (r.key === 'pages' || j.detail === r.key)
      : j.detail === r.key,
  )
  if (!r.is_tab) {
    if (!selection)
      return (
        <p role="alert">
          تعذر تحديد المهمة{' '}
          <button onClick={() => go('jobs')}>العودة إلى المهام</button>
        </p>
      )
    const job = progress(a, selection)
    const plan = (retry: boolean, requested = job.left) => {
      const chosen = requested.filter((i) => job.left.includes(i))
      if (!chosen.length) return show('لا وحدات متبقية لهذا الاختيار')
      const before = a.queue?.[job.id] || []
      const queued = [...new Set([...before, ...chosen])].filter((i) =>
        job.left.includes(i),
      )
      set({ queue: { ...a.queue, [job.id]: queued } })
      show(
        'معاينة ' +
          (retry ? 'إعادة محاولة' : 'استئناف') +
          ' ' +
          rangeLabel(queued) +
          ' من أصل ' +
          job.total +
          ' · دون تكرار',
      )
    }
    return (
      <div
        className="two wide"
        data-job={job.id}
        data-document={job.documentId}
      >
        <div className="card stack">
          <h2>{r.title}</h2>
          <p>
            {job.id} · {job.status} · {job.percent}%
          </p>
          <Progress n={job.percent} />
          {job.retry && <p>تعذرت قراءة الصورة. راجع جودة المصدر.</p>}
          <p>
            {job.total
              ? 'اكتملت ' +
                job.completed +
                ' من ' +
                job.total +
                ' ' +
                job.unit +
                ' · المتبقي ' +
                job.left.length
              : 'لا وحدات قابلة للمعالجة. راجع المرجع والنطاق.'}
          </p>
          <div className="pagesMap">
            {job.pages.map((i) => (
              <span
                key={i}
                data-unit={job.documentId + '-' + i}
                className={job.done.has(i) ? 'badge' : 'warning'}
              >
                {i} {job.done.has(i) ? '✓' : '·'}
              </span>
            ))}
          </div>
          {job.resume && (
            <button onClick={() => plan(false)}>استئناف المتبقي</button>
          )}
          {job.retry && (
            <button onClick={() => plan(true)}>إعادة محاولة المتعثر</button>
          )}
          {r.key === 'pages' && job.total > 0 && (
            <>
              <Field label="الصفحة">
                <select value={number} onChange={(e) => pick(+e.target.value)}>
                  {job.pages.map((i) => (
                    <option key={i}>{i}</option>
                  ))}
                </select>
              </Field>
              <button
                onClick={() =>
                  show(
                    job.unit +
                      ' ' +
                      number +
                      ' · ' +
                      (job.done.has(number) ? 'مكتملة' : job.status),
                  )
                }
              >
                تفاصيل الصفحة
              </button>
              <button
                disabled={!job.retry || job.done.has(number)}
                onClick={() => plan(true, [number])}
              >
                إعادة محاولة الصفحة
              </button>
            </>
          )}
          {message && <output role="status">{message}</output>}
          <button
            onClick={() =>
              go(
                a.job === jobs.indexOf(selection) && a.jobOrigin
                  ? a.jobOrigin
                  : job.key,
              )
            }
          >
            العودة إلى المهام
          </button>
        </div>
        <section className="card stack">
          <h2>ملخص المهمة</h2>
          <p>{job.title}</p>
          {job.doc && (
            <p>
              {job.doc.kind} · {extent(job.doc)}
            </p>
          )}
          <p>
            {job.status} · عينة من {job.total} {job.unit} ·{' '}
            {rangeLabel(job.pages)}
          </p>
          {r.key !== 'pages' && (
            <button onClick={() => go('pages?job=' + job.id)}>
              تقدّم كل صفحة
            </button>
          )}
          <button onClick={() => go('library')}>عرض التحويلات</button>
          <button onClick={() => go('support')}>طلباتي</button>
        </section>
      </div>
    )
  }
  return (
    <div className="stack">
      <div className="between">
        <input
          type="search"
          aria-label="بحث المهام"
          placeholder="بحث المهام"
          value={a.jobQuery}
          onChange={(e) => set({ jobQuery: e.target.value })}
        />
        <button className="primary" onClick={() => go('upload')}>
          تحويل جديد
        </button>
      </div>
      <Grid
        cols={['المستند', 'الحالة', 'التقدم', 'الإجراءات']}
        rows={jobs
          .map((job) => progress(a, job))
          .flatMap(
            ({ key, status, detail, percent: n, title, id, total, unit }, i) =>
              (r.key !== 'jobs' && key !== r.key) ||
              !(title + ' ' + id).includes(a.jobQuery)
                ? []
                : [
                    [
                      <span>
                        {title} · {id} · {total} {unit}
                      </span>,
                      <span className="badge">{status}</span>,
                      <Progress n={n} />,
                      <button
                        onClick={() => {
                          set({ job: i, jobOrigin: r.key })
                          go(detail + '?job=' + id)
                        }}
                      >
                        التفاصيل
                      </button>,
                    ],
                  ],
          )}
      />
    </div>
  )
}
function Help() {
  const { r, a, set, go } = useApp(),
    [title, change] = useState(''),
    [body, describe] = useState(''),
    [attachment, attach] = useState(''),
    [job, choose] = useState(() => {
      const id = new URLSearchParams(location.hash.split('?')[1]).get('job')
      const idx = jobs.findIndex((j) => j.id === id)
      return idx < 0 ? '' : String(idx)
    })
  const [topic, search] = useState('')
  const info = a.ticketInfo?.[a.ticket] || {
    job: '0',
    closed: false,
    body: 'عينة من استفسار عن القراءة',
  }
  if (r.key === 'help')
    return (
      <div className="card stack">
        <h2>كيف يمكننا مساعدتك؟</h2>
        <Field label="البحث عن مشكلة">
          <input
            type="search"
            value={topic}
            onChange={(e) => search(e.target.value)}
          />
        </Field>
        {[
          [
            'توقّف التحويل قبل اكتمال الصفحات',
            'راجع تقدم المهمة ثم استأنف ما تبقى.',
            'jobs',
            'مهامي',
          ],
          [
            'الملف لا يُفتح أو فشل رفعه',
            'تحقق من نوع الملف ثم أعد اختياره.',
            'upload',
            'رفع ملف',
          ],
          [
            'ترتيب الأعمدة أو الحواشي',
            'حرّك الأسطر ثم اعتمد الترتيب.',
            'order',
            'ترتيب الأسطر',
          ],
          [
            'اختفت تعديلات بعد انقطاع الجلسة',
            'قارن المسودة بالنسخة المحفوظة.',
            'recovery',
            'استعادة المسودة',
          ],
          [
            'النقاط لم تظهر بعد التصحيح',
            'راجع حالة التصحيح.',
            'mine',
            'تصحيحاتي',
          ],
          [
            'المبلغ أو حالة الصرف غير صحيحين',
            'راجع الكشف ثم افتح طلب مساعدة.',
            'payslip',
            'المستحقات',
          ],
        ]
          .filter((row) => row.join(' ').includes(topic))
          .map(([label, body, key, action]) => (
            <details key={key} data-topic={key}>
              <summary>{label}</summary>
              <p>{body}</p>
              <button onClick={() => go(key)}>{action}</button>
            </details>
          ))}
        {[jobs[3], jobs[4]].map((job) => (
          <div className="row wrap" key={job.id}>
            <button onClick={() => go(job.detail + '?job=' + job.id)}>
              {job.id} · {progress(a, job).title}
            </button>
            <button onClick={() => go('newTicket?job=' + job.id)}>
              الإبلاغ عن المشكلة
            </button>
          </div>
        ))}
        <details>
          <summary>توقفت المعالجة</summary>افتح مهام المعالجة ثم تفاصيل المهمة
          المتعثرة.
        </details>
        <details>
          <summary>أين أجد مسودتي؟</summary>افتح المستند من تحويلاتي ثم
          الإصدارات.
        </details>
        <button onClick={() => go('support')}>عرض طلباتي</button>
      </div>
    )
  if (r.key === 'newTicket')
    return (
      <form
        className="card stack"
        onSubmit={(e) => {
          e.preventDefault()
          set({
            ticketInfo: {
              ...a.ticketInfo,
              [a.tickets.length]: { body, job, attachment, closed: false },
            },
            tickets: [...a.tickets, title.trim()],
            ticket: a.tickets.length,
          })
          go('ticket')
        }}
      >
        <h2>طلب مساعدة تجريبي</h2>
        <Field label="المهمة المرتبطة">
          <select
            aria-label="المهمة المرتبطة"
            value={job}
            onChange={(e) => choose(e.target.value)}
          >
            <option value="">طلب عام</option>
            {jobs.map((j, i) => (
              <option value={i} key={i}>
                {j.id} · {j.status}
              </option>
            ))}
          </select>
        </Field>
        <Field label="ماذا حدث؟">
          <textarea
            value={body}
            maxLength={800}
            onChange={(e) => describe(e.target.value)}
          />
        </Field>
        <Field label="الموضوع">
          <input
            maxLength={120}
            required
            value={title}
            onChange={(e) => change(e.target.value)}
          />
        </Field>
        <Field label="مرفق تجريبي">
          <select value={attachment} onChange={(e) => attach(e.target.value)}>
            <option value="">بلا مرفق</option>
            <option>sample.png</option>
            <option>sample.pdf</option>
          </select>
        </Field>
        <small>استخدم بيانات مصطنعة فقط</small>
        <div className="row">
          <button disabled={!title.trim()} className="primary">
            تسجيل الطلب
          </button>
          <button type="button" onClick={() => go('support')}>
            إلغاء
          </button>
        </div>
      </form>
    )
  if (r.key === 'ticket')
    return (
      <div className="card stack">
        <h2>{a.tickets[a.ticket]}</h2>
        <p>
          HD-{24 + a.ticket} · {info.closed ? 'مغلق' : 'قيد المراجعة'}
        </p>
        <p>{info.body}</p>
        {info.attachment && <p>{info.attachment}</p>}
        {info.job && (
          <button
            onClick={() => {
              set({ job: +info.job, jobOrigin: 'jobs' })
              const linked = jobs[+info.job]
              go(linked.detail + '?job=' + linked.id)
            }}
          >
            فتح المهمة
          </button>
        )}
        <button
          disabled={info.closed}
          onClick={() =>
            set({
              ticketInfo: {
                ...a.ticketInfo,
                [a.ticket]: { ...info, closed: true },
              },
            })
          }
        >
          إغلاق الطلب
        </button>
        <button onClick={() => go('support')}>العودة إلى طلباتي</button>
      </div>
    )
  return (
    <div className="stack">
      <div className="between">
        <p>تابع حالة الطلب والمهمة المرتبطة به.</p>
        <button className="primary" onClick={() => go('newTicket')}>
          <Plus />
          طلب مساعدة
        </button>
      </div>
      <Grid
        cols={['الرقم', 'الموضوع', 'الحالة', 'التفاصيل']}
        rows={a.tickets.map((t, i) => [
          'HD-' + (24 + i),
          t,
          a.ticketInfo?.[i]?.closed ? 'مغلق' : 'قيد المراجعة',
          <button
            onClick={() => {
              set({ ticket: i })
              go('ticket')
            }}
          >
            عرض
          </button>,
        ])}
      />
    </div>
  )
}
function Profile() {
  const { r, a, set, go } = useApp()
  const events = [
    ['اكتمل تحويل المستند', 'pages?job=WMD-303'],
    ['مادة جديدة مسندة إليك', 'assigned'],
    ['تعذر إتمام كل الصفحات', 'partDetail?job=WMD-305'],
  ]
  if (r.key === 'alerts')
    return (
      <div className="two wide">
        <section className="card stack">
          <div className="between">
            <h2>آخر التحديثات</h2>
            <button disabled={a.seen} onClick={() => set({ seen: true })}>
              {a.seen ? 'مقروءة' : 'تحديد الكل كمقروء'}
            </button>
          </div>
          {events.map(([name, key], i) => (
            <Entry
              key={key}
              name={name}
              hint={
                i === 1
                  ? 'عينة إسناد'
                  : progress(a, jobs[i === 0 ? 2 : 4]).title
              }
              action={() => go(key)}
            />
          ))}
        </section>
        <section className="card stack">
          <h2>تفضيلات الإشعارات</h2>
          {['المهام', 'المساهمات', 'المستحقات'].map((n, i) => (
            <label key={n}>
              <input
                type="checkbox"
                checked={a.alerts[i]}
                onChange={() =>
                  set({ alerts: a.alerts.map((v, j) => (i === j ? !v : v)) })
                }
              />{' '}
              {n}
            </label>
          ))}
          <small>للعرض المحلي فقط</small>
        </section>
      </div>
    )
  return (
    <div className="two wide">
      <section className="card stack">
        <div className="between">
          <h2>بياناتي</h2>
          <button onClick={() => go('login')}>تسجيل الخروج</button>
        </div>
        <Grid
          cols={['حقل الحساب', 'القيمة التجريبية']}
          rows={[
            ['الحساب', 'عينة ' + (a.role + 1)],
            ['الدخول', 'محاكاة الدليل المؤسسي'],
            ['الدور المحلي', roles[a.role]],
            ['الحالة', 'نشط'],
          ]}
        />
      </section>
      <section className="card stack">
        <Entry
          name="تفضيلات العرض"
          hint="المظهر والخط وتجربة المحرر"
          action={() => go('preferences')}
        />
        <Entry
          name="مستحقاتي"
          hint="النقاط وحالة الصرف"
          action={() => go('points')}
        />
        <Entry name="مركز المساعدة" action={() => go('help')} />
      </section>
    </div>
  )
}
export function Pages() {
  const { r, a, go } = useApp()
  switch (r.group) {
    case 'login':
      return (
        <div className="two card login">
          <div className="stack">
            <Brand />
            <h1>{r.title}</h1>
            {r.key === 'denied' ? (
              <p role="alert">لا يملك هذا الحساب صلاحية العرض.</p>
            ) : (
              <>
                <p>استخدم حساب الجهة للوصول إلى مساحة عملك.</p>
                <small>محاكاة محلية دون كلمة مرور أو اتصال بالدليل</small>
                {r.key === 'login' ? (
                  <>
                    <Field label="اسم المستخدم">
                      <input readOnly value="demo" />
                    </Field>
                    <Field label="كلمة المرور">
                      <input readOnly value="••••••" autoComplete="off" />
                    </Field>
                  </>
                ) : (
                  <p>الدخول الموحّد · Keycloak</p>
                )}
                <Field label="الحساب">
                  <input value={roles[a.role]} readOnly />
                </Field>
              </>
            )}
            <button className="primary" onClick={() => go('home')}>
              {r.key === 'denied' ? 'العودة للرئيسية' : 'تسجيل الدخول التجريبي'}
            </button>
          </div>
          <div className="hero">
            <Paper />
          </div>
        </div>
      )
    case 'home':
      return <Home />
    case 'profile':
      return r.key === 'preferences' ? <Settings /> : <Profile />
    case 'help':
      return <Help />
    case 'library':
      return <Library />
    case 'jobs':
      return <Jobs />
    case 'upload':
      return <Upload />
    case 'compare':
      return <Compare />
    default:
      return <Representation />
  }
}
