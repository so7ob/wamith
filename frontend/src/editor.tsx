import { revise, finish, restoreDraft } from './revisions'
import { units } from './jobs'
import {
  useEffect,
  useLayoutEffect,
  useState,
  useRef,
  type CSSProperties,
  type KeyboardEvent,
} from 'react'
import {
  ChevronLeft,
  ChevronRight,
  SlidersHorizontal,
  Maximize2,
  Ellipsis,
  Save,
  Check,
  Send,
  WandSparkles,
} from 'lucide-react'
import { useApp, Icon, Modal, Settings, Field } from './ui'
import { lines, modes, type Mode } from './data'
import {
  tools,
  distribute,
  shortcut,
  directCommands,
  remaining,
} from './commands'
import { Tabs } from './main'
import {
  BookView,
  publication,
  TableEditor,
  CropForm,
  Layout,
  ExportOptions,
} from './workbook'
import './editor.css'
// Each synthetic source line is a 540 by 40 image. The crop reuses its exact geometry.
function Strip({ id, value }: { id: string; value: string }) {
  return (
    <svg
      role="img"
      aria-label={value}
      data-region={id}
      viewBox="0 0 540 40"
      className="strip"
      xmlns="http://www.w3.org/2000/svg"
    >
      <text
        x="532"
        y="26"
        direction="rtl"
        textAnchor="start"
        fill="currentColor"
        fontSize="20"
        fontFamily="Naskh, serif"
      >
        {value}
      </text>
    </svg>
  )
}
type Edits = Record<string, string>
function useMeasure() {
  const ref = useRef<HTMLDivElement>(null),
    [width, size] = useState(0)
  useLayoutEffect(() => {
    const el = ref.current
    if (!el) {
      size(0)
      return
    }
    const observer = new ResizeObserver(() => size(el.clientWidth))
    observer.observe(el)
    size(el.clientWidth)
    return () => observer.disconnect()
  })
  return [ref, width] as const
}
export function Editor() {
  const { a, persist, pref, set, go, notify, r } = useApp(),
    { book: b, prefs: p } = a
  const doc = a.files.find((f) => f.id === b.id) || a.files[0]
  const save = (patch: Partial<typeof b>) => set({ book: { ...b, ...patch } })
  const [panel, show] = useState(''),
    [focus, expand] = useState(false),
    [ratio, split] = useState(50),
    [zoom, scale] = useState(100),
    [angle, rotate] = useState(0)
  const [phrase, find] = useState(''),
    [replacement, replace] = useState('')
  const [choice, choose] = useState(0)
  const [word, exact] = useState(false)
  const expression = phrase.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const match = new RegExp(
    word
      ? '(?<![\\p{L}\\p{M}\\p{N}])' + expression + '(?![\\p{L}\\p{M}\\p{N}])'
      : expression,
    'gu',
  )
  const draft = { edits: b.edits, workbook: b.workbook }
  const undo = useRef<(typeof draft)[]>([]),
    redo = useRef<(typeof draft)[]>([])
  const container = useRef<HTMLDivElement>(null)
  const [head, w0] = useMeasure(),
    [left, w1] = useMeasure(),
    [right, w2] = useMeasure()
  const { visible } = distribute(p.mode, [w0, w1, w2])
  const rows = lines(b.page),
    cur = rows[b.index],
    start = Math.floor(b.index / p.batch) * p.batch,
    shown = rows.slice(start, start + p.batch)
  const text = (i: number) => b.edits[rows[i].id] ?? rows[i].read
  const pageText = rows.map((_, i) => text(i)).join('\n')
  const matches = phrase ? pageText.match(match)?.length || 0 : 0
  const done = b.done.includes(b.page),
    signature = JSON.stringify([b.page, pageText])
  const select = (index: number, focusLine = false) => {
    index = Math.max(0, Math.min(rows.length - 1, index))
    save({ index })
    if (focusLine)
      requestAnimationFrame(() =>
        document
          .getElementById('line-' + index)
          ?.focus({ preventScroll: true }),
      )
  }
  const changePage = (page: number) => {
    save({ page, index: 0 })
    show('')
  }
  const commit = (edits: Edits) => {
    if (JSON.stringify(edits) === JSON.stringify(b.edits)) return
    undo.current.push(draft)
    redo.current = []
    save({
      edits,
      saved: 'مسودة محفوظة محليًا',
    })
  }
  const edit = (i: number, value: string) =>
    commit({ ...b.edits, [rows[i].id]: value })
  function invoke(key: string) {
    switch (key) {
      case 'up':
      case 'down':
        return select(b.index + (key === 'up' ? -1 : 1), true)
      case 'undo':
      case 'redo': {
        const [s, t] = key === 'undo' ? [undo, redo] : [redo, undo]
        const edits = s.current.pop()
        if (edits) {
          t.current.push(draft)
          save({
            ...edits,
            saved: 'مسودة محفوظة محليًا',
          })
        } else notify('لا تغييرات متاحة')
        break
      }
      case 'prevError':
      case 'nextError': {
        const step = key === 'prevError' ? -1 : 1
        for (let n = 1; n <= rows.length; n++) {
          const i = (b.index + n * step + rows.length) % rows.length
          if (rows[i].confidence < 85 && text(i) !== rows[i].original) {
            select(i, true)
            return
          }
        }
        notify('لا سطور منخفضة الثقة بانتظار المراجعة')
        break
      }
      case 'save':
        if (persist({ book: { ...b, saved: 'مسودة محفوظة محليًا' } }))
          notify('حُفظت مسودة العينة')
        break
      case 'even':
        split(50)
        break
      case 'sync':
        pref({ sync: !p.sync })
        break
      case 'boxes':
        pref({ boxes: !p.boxes })
        break
      case 'rotate':
        rotate((angle + 90) % 360)
        break
      case 'out':
      case 'in':
        scale(Math.min(200, Math.max(50, zoom + (key === 'in' ? 10 : -10))))
        break
      case 'natural':
        scale(100)
        rotate(0)
        break
      case 'less':
      case 'larger':
        pref({
          font: Math.min(
            28,
            Math.max(16, p.font + (key === 'larger' ? 1 : -1)),
          ),
        })
        break
      case 'copy':
        if (!copyText) return notify('لا يتوفر نص للنسخ من المصدر المختار')
        navigator.clipboard
          ?.writeText(copyText)
          .then(() => notify('نُسخ نص الصفحة'))
          .catch(() => show('copy'))
        if (!navigator.clipboard) show('copy')
        return
      case 'details':
      case 'reread':
      case 'typography':
        go(key)
        break
      default:
        show(key)
        return
    }
    show('')
  }
  const command = (key: string, place: string) => {
    const [label, I] = tools[key]
    const props = {
      'data-command': key,
      'data-place': place,
      onClick: () => invoke(key),
    }
    return place === 'more' ? (
      <button key={key} {...props}>
        <I />
        {label}
      </button>
    ) : (
      <Icon
        key={key}
        {...props}
        label={label}
        icon={I}
        aria-pressed={
          key === 'sync' ? p.sync : key === 'boxes' ? p.boxes : undefined
        }
      />
    )
  }
  function onKey(e: KeyboardEvent) {
    const el = e.target as HTMLElement
    if (
      el.closest('dialog') ||
      e.nativeEvent.isComposing ||
      !el.matches('textarea[data-line],.editor')
    )
      return
    const action = shortcut(e)
    if (action) {
      e.preventDefault()
      invoke(action)
    }
  }
  useLayoutEffect(() => {
    const el = container.current!
    const size = () => {
      el.style.setProperty(
        '--vh',
        (window.visualViewport?.height || window.innerHeight) + 'px',
      )
    }
    size()
    window.visualViewport?.addEventListener('resize', size)
    return () => window.visualViewport?.removeEventListener('resize', size)
  }, [])
  useEffect(() => {
    show(r.key === 'find' || r.key === 'crop' ? r.key : '')
  }, [r.key])
  useEffect(() => {
    const root = document.getElementById('shell')!
    root.classList.toggle('focus', focus)
    return () => root.classList.remove('focus')
  }, [focus])
  useLayoutEffect(() => {
    const el = container.current!
    el.querySelectorAll('textarea[data-line]').forEach((t) => {
      const a = t as HTMLTextAreaElement
      a.style.height = '1px'
      a.style.height = a.scrollHeight + 'px'
    })
    const pairs = el.querySelectorAll<HTMLElement>('[data-ref]')
    pairs.forEach((t) => {
      t.style.minHeight = ''
    })
    if (p.sync && p.mode === 'both' && innerWidth > 700 && angle === 0) {
      for (const line of shown) {
        const pair = [...pairs].filter((t) => t.dataset.ref === line.id)
        const h = Math.max(...pair.map((t) => t.offsetHeight))
        pair.forEach((t) => {
          t.style.minHeight = h + 'px'
        })
      }
    }
    el.querySelectorAll<HTMLElement>('[data-active=true]').forEach((t) => {
      if (p.sync || t.contains(document.activeElement))
        t.scrollIntoView({ block: 'nearest', inline: 'nearest' })
    })
  }, [b, p, w1, w2, r, angle, zoom])
  const scrolling = useRef(false)
  function synchronize(source: HTMLElement) {
    if (scrolling.current || !p.sync || p.mode !== 'both' || innerWidth <= 700)
      return
    const offset = source.getBoundingClientRect().top
    const line = [...source.querySelectorAll<HTMLElement>('[data-ref]')].find(
      (el) => el.getBoundingClientRect().bottom > offset + 1,
    )
    if (!line) return
    const other = [
      ...container.current!.querySelectorAll<HTMLElement>(
        '[data-ref="' + line.dataset.ref + '"]',
      ),
    ].find((x) => !source.contains(x))
    if (!other) return
    const pane = other.closest<HTMLElement>('.scroll')!
    const delta =
      other.getBoundingClientRect().top -
      pane.getBoundingClientRect().top -
      line.getBoundingClientRect().top +
      offset
    if (Math.abs(delta) > 1) {
      scrolling.current = true
      pane.scrollTop += delta
      requestAnimationFrame(() => (scrolling.current = false))
    }
  }
  const resize = (x: number) => {
    const rect = container
      .current!.querySelector('.panes')!
      .getBoundingClientRect()
    split(
      Math.min(
        70,
        Math.max(30, Math.round((100 * (rect.right - x)) / rect.width)),
      ),
    )
  }
  const clamp = (n: number) => split(Math.max(30, Math.min(70, n)))
  const review = r.selected_tab === 'editor'
  const modal =
    panel ||
    (['conflict', 'recovery', 'original', 'preview'].includes(r.key)
      ? r.key
      : '')
  const close = () => {
    show('')
    if (!r.is_tab) go(r.selected_tab)
  }
  function version(restore = false) {
    const next = revise(b, restore ? choice : undefined)
    if (!next) return notify('هذه النسخة محفوظة بالفعل')
    if (!persist({ book: next })) return
    if (restore) {
      undo.current.push(draft)
      redo.current = []
    }
    choose(next.versions.length)
    notify(next.saved)
  }
  const selectedVersion = publication(b, units(doc), false, false, true, choice)
  const draftVersion = publication(b, units(doc), false, false, true, -1)
  const copyText =
    r.selected_tab === 'export' ||
    modal === 'preview' ||
    r.key === 'whole' ||
    r.key === 'typography'
      ? publication(b, units(doc), false, false, true).text
      : r.selected_tab === 'versions'
        ? selectedVersion.text
        : draftVersion.text
  const variant = (name: string) =>
    name === 'original'
      ? rows.map((x) => x.read).join('\n')
      : name === 'copy'
        ? copyText
        : pageText
  const recover = (number: number) => {
    if (!b.versions[number - 1]) return notify('لا توجد نسخة محفوظة')
    const next = restoreDraft(b, number)
    if (persist({ book: { ...b, ...next, saved: 'مسودة مستعادة' } })) {
      undo.current.push(draft)
      redo.current = []
    }
  }
  const more = modal === 'more'
  const [menu, setMenu] = useState<string[]>([])
  useLayoutEffect(() => {
    if (!more) return
    const root = container.current!
    const syncMenu = () => {
      const next = remaining(p.mode, review, r.key, directCommands(root))
      setMenu((prev) => (prev.join() === next.join() ? prev : next))
    }
    syncMenu()
    const ro = new ResizeObserver(syncMenu)
    for (const node of root.querySelectorAll('.band, main, .head'))
      ro.observe(node)
    window.addEventListener('resize', syncMenu)
    return () => {
      ro.disconnect()
      window.removeEventListener('resize', syncMenu)
    }
  })
  const crop = (
    <div className="crop" data-crop={cur.id}>
      <Strip id={cur.id} value={cur.original} />
    </div>
  )
  return (
    <div
      className="editor"
      tabIndex={0}
      ref={container}
      onKeyDown={onKey}
      style={
        {
          '--ratio': ratio + '%',
          '--font': p.font + 'px',
          '--leading': p.leading,
        } as CSSProperties
      }
    >
      <div className="head">
        <div className="docTitle row">
          <Icon
            label="عودة إلى القائمة"
            icon={ChevronRight}
            onClick={() => go(a.origin)}
          />
          <div className="docName">
            <h2>{doc.title}</h2>
            <small>
              {b.saved || 'مراجعة النص'} · {b.done.length} من {units(doc)}
            </small>
          </div>
          <div className="row pager">
            <Icon
              icon={ChevronRight}
              label="الصفحة السابقة"
              disabled={b.page === 1}
              onClick={() => changePage(b.page - 1)}
            />
            <select
              aria-label="رقم الصفحة"
              value={b.page}
              onChange={(e) => changePage(+e.target.value)}
            >
              {Array.from({ length: units(doc) }, (_, i) => (
                <option value={i + 1} key={i}>
                  {i + 1} / {units(doc)}
                </option>
              ))}
            </select>
            <Icon
              icon={ChevronLeft}
              label="الصفحة التالية"
              disabled={b.page === units(doc)}
              onClick={() => changePage(b.page + 1)}
            />
          </div>
          <div ref={head} className="band">
            {visible[0].map((k) => command(k, 'doc'))}
          </div>
          <Icon
            label="ضبط المحرر"
            icon={SlidersHorizontal}
            onClick={() => show('settings')}
          />
          <Icon
            label="التركيز"
            icon={Maximize2}
            aria-pressed={focus}
            onClick={() => expand(!focus)}
          />
          <button
            className="more"
            aria-label="المزيد"
            onClick={() => show('more')}
          >
            <Ellipsis />
            <span>المزيد</span>
          </button>
          <Icon
            label="حفظ المسودة"
            className="primary"
            icon={Save}
            onClick={() => invoke('save')}
          />
        </div>
        <Tabs />
      </div>
      {review ? (
        <>
          <div className={'panes ' + p.mode}>
            {p.mode !== 'text' && (
              <section className="original">
                <div className="bar">
                  <b>الأصل</b>
                  <span>{zoom}%</span>
                  <div className="band" ref={left}>
                    {visible[1].map((k) => command(k, 'orig'))}
                  </div>
                </div>
                <div
                  className="scroll"
                  onScroll={(e) => synchronize(e.currentTarget)}
                >
                  <div
                    className="paper"
                    style={{
                      width: zoom + '%',
                      transform: 'rotate(' + angle + 'deg)',
                      margin: angle % 180 ? '25% auto' : 0,
                    }}
                  >
                    {shown.map((line, j) => (
                      <button
                        key={line.id}
                        data-ref={line.id}
                        data-active={cur.id === line.id}
                        aria-label={'الأصل، السطر ' + (start + j + 1)}
                        className={p.boxes ? 'boxed' : ''}
                        onClick={() => select(start + j, true)}
                      >
                        <small>{start + j + 1}</small>
                        <span>
                          <Strip id={line.id} value={line.original} />
                        </span>
                      </button>
                    ))}
                  </div>
                </div>
              </section>
            )}
            {p.mode === 'both' && (
              <div
                role="separator"
                aria-label="تقسيم اللوحتين"
                aria-orientation="vertical"
                aria-valuemin={30}
                aria-valuemax={70}
                aria-valuenow={ratio}
                tabIndex={0}
                onPointerDown={(e) => {
                  e.currentTarget.setPointerCapture(e.pointerId)
                  resize(e.clientX)
                }}
                onPointerMove={(e) => {
                  if (e.currentTarget.hasPointerCapture(e.pointerId))
                    resize(e.clientX)
                }}
                onKeyDown={(e) => {
                  if (e.key === 'ArrowLeft') clamp(ratio + 5)
                  if (e.key === 'ArrowRight') clamp(ratio - 5)
                  if (e.key === 'Home') split(30)
                  if (e.key === 'End') split(70)
                }}
              />
            )}
            {p.mode !== 'orig' && (
              <section className="textPane">
                <div className="bar">
                  <b>النص المستخرج</b>
                  <span>{p.font}</span>
                  <div className="band" ref={right}>
                    {visible[2].map((k) => command(k, 'text'))}
                  </div>
                </div>
                <div className="mobileCrop">{crop}</div>
                <div
                  className="scroll"
                  onScroll={(e) => synchronize(e.currentTarget)}
                >
                  {shown.map((line, j) => {
                    const i = start + j
                    return (
                      <div
                        className="line"
                        key={line.id}
                        data-ref={line.id}
                        data-active={i === b.index}
                      >
                        <small>{i + 1}</small>
                        <textarea
                          rows={1}
                          spellCheck={false}
                          id={'line-' + i}
                          data-line={line.id}
                          aria-label={'السطر ' + (i + 1)}
                          value={text(i)}
                          onFocus={() => select(i)}
                          onChange={(e) => edit(i, e.target.value)}
                        />
                        {line.confidence < 85 && text(i) !== line.original && (
                          <button
                            className="warning"
                            title={line.original}
                            aria-label={'قبول اقتراح السطر ' + (i + 1)}
                            onClick={() => edit(i, line.original)}
                          >
                            <WandSparkles />
                            {i === 2 ? 'القديمة' : 'الرقمية'}
                          </button>
                        )}
                      </div>
                    )
                  })}
                </div>
              </section>
            )}
          </div>
          <footer className="between">
            <div className="row">
              <Icon
                label="الدفعة السابقة"
                icon={ChevronRight}
                disabled={!start}
                onClick={() => select(start - p.batch)}
              />
              <small>
                {start + 1}–{start + shown.length} من {rows.length}
              </small>
              <Icon
                label="الدفعة التالية"
                icon={ChevronLeft}
                disabled={start + p.batch >= rows.length}
                onClick={() => select(start + p.batch)}
              />
              <button onClick={() => show('diff')}>
                الفرق <span>· {cur.confidence}%</span>
              </button>
            </div>
            <div className="row">
              <button
                className="soft"
                onClick={() => persist({ book: { ...b, ...finish(b) } })}
              >
                <Check />
                {done ? 'إعادة فتح' : 'إنهاء الصفحة'}
              </button>
              <button
                className="primary"
                onClick={() => {
                  if (b.sent.includes(signature))
                    return notify('سبق إرسال هذه العينة')
                  save({ sent: [...b.sent, signature] })
                  notify('سُجل إرسال تجريبي محلي دون نقاط')
                }}
              >
                <Send />
                {b.sent.includes(signature)
                  ? 'أُرسلت العينة'
                  : 'إرسال التصحيحات'}
              </button>
            </div>
          </footer>
        </>
      ) : (
        <main className="stack">
          <section className="card stack">
            <h2>{r.title}</h2>
            {r.selected_tab === 'versions' ? (
              <>
                <button onClick={() => version()}>حفظ نسخة</button>
                <Field label="إصدارات الصفحة">
                  <select
                    aria-label="إصدارات الصفحة"
                    value={choice}
                    onChange={(e) => choose(+e.target.value)}
                  >
                    <option value="0">القراءة الأولى</option>
                    {b.versions.map((_, i) => (
                      <option key={i} value={i + 1}>
                        {b.revisions?.[i]?.kind ?? 'نسخة'} {i + 1}{' '}
                        {b.revisions?.[i]?.page
                          ? '· ص ' +
                            b.revisions[i].page +
                            ' ← ' +
                            b.revisions[i].source
                          : ''}
                      </option>
                    ))}
                  </select>
                </Field>
                <div className="two wide">
                  <div>
                    <h3>الإصدار المختار</h3>
                    <p className="samplePage">{selectedVersion.text}</p>
                    <p role="status">{selectedVersion.message}</p>
                  </div>
                  <div>
                    <h3>المسودة الحالية</h3>
                    <p className="samplePage">{draftVersion.text}</p>
                  </div>
                </div>
                <div className="row wrap">
                  <button onClick={() => version(true)}>
                    استعادة كمراجعة جديدة
                  </button>
                  <button onClick={() => go('editor')}>
                    الاحتفاظ بالحالية
                  </button>
                </div>
                {b.versions.map((v, i) => (
                  <button key={i} onClick={() => recover(i + 1)}>
                    استعادة النسخة {i + 1} إلى المسودة
                  </button>
                ))}
                {['recovery', 'conflict', 'original'].map((key) => (
                  <button
                    data-command={key}
                    data-place="content"
                    key={key}
                    onClick={() => go(key)}
                  >
                    {tools[key][0]}
                  </button>
                ))}
              </>
            ) : r.key === 'table' ? (
              <TableEditor key={b.page} />
            ) : r.key === 'order' ? (
              <Layout
                key={b.page}
                open={(i) => {
                  select(i)
                  go('editor')
                }}
              />
            ) : r.selected_tab === 'export' ? (
              <ExportOptions total={units(doc)} copy={() => invoke('copy')} />
            ) : (
              <BookView kind={r.key} total={units(doc)} change={changePage} />
            )}
            <button onClick={() => go('editor')}>العودة للمحرر</button>
            <small>معاينة محلية. لا تتغير النسخة الأصلية.</small>
          </section>
        </main>
      )}
      {modal && (
        <Modal
          title={
            tools[modal]?.[0] ||
            (
              {
                more: 'المزيد من الأدوات',
                diff: 'الفرق والثقة',
                settings: 'ضبط المحرر',
              } as Record<string, string>
            )[modal]
          }
          close={close}
        >
          {more ? (
            <>
              {review && (
                <div className="row modes">
                  {Object.entries(modes).map(([key, label]) => (
                    <button
                      key={key}
                      aria-pressed={p.mode === key}
                      onClick={() => {
                        pref({ mode: key as Mode })
                        close()
                      }}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              )}
              <small>مرّر لعرض بقية الأدوات ↓</small>
              <div className="moreList">
                {menu.map((x) => command(x, 'more'))}
              </div>
            </>
          ) : modal === 'settings' ? (
            <Settings editor />
          ) : modal === 'map' ? (
            <div className="cards">
              {Array.from({ length: units(doc) }, (_, i) => (
                <button
                  className="thumb"
                  key={i}
                  onClick={() => changePage(i + 1)}
                >
                  صفحة {i + 1}
                </button>
              ))}
            </div>
          ) : modal === 'find' ? (
            <>
              <Field label="البحث">
                <input value={phrase} onChange={(e) => find(e.target.value)} />
              </Field>
              <Field label="الاستبدال">
                <input
                  value={replacement}
                  onChange={(e) => replace(e.target.value)}
                />
              </Field>
              <label>
                <input
                  type="checkbox"
                  checked={word}
                  onChange={(e) => exact(e.target.checked)}
                />
                مطابقة الكلمة كاملة
              </label>
              <small>{matches} مطابقة حرفية في الصفحة</small>
              <button
                disabled={!matches}
                onClick={() => {
                  select(
                    rows.findIndex((_, i) => text(i).match(match)),
                    true,
                  )
                  close()
                }}
              >
                اذهب إلى المطابقة
              </button>
              <button
                className="primary"
                disabled={!matches}
                onClick={() => {
                  const next = { ...b.edits }
                  rows.forEach((x, i) => {
                    if (text(i).match(match))
                      next[x.id] = text(i).replace(match, () => replacement)
                  })
                  commit(next)
                  close()
                }}
              >
                استبدال الكل في الصفحة
              </button>
            </>
          ) : modal === 'crop' ? (
            <>
              {crop}
              <CropForm
                key={cur.id}
                value={text(b.index)}
                step={(n) => select(b.index + n)}
                apply={(value) => {
                  edit(b.index, value)
                  close()
                }}
              />
            </>
          ) : modal === 'diff' ? (
            <>
              <p>
                ثقة السطر الأصلي {cur.confidence}% · {cur.id}
              </p>
              <del>{cur.read}</del>
              <ins>{text(b.index)}</ins>
              <button onClick={() => version()}>حفظ نسخة</button>
            </>
          ) : modal === 'conflict' || modal === 'recovery' ? (
            <>
              <p>مسودة المتصفح · {text(b.index)}</p>
              {modal === 'conflict' && <p>مثال لنسخة أخرى · {cur.original}</p>}
              {modal === 'recovery' ? (
                <>
                  <button
                    onClick={() => {
                      show('')
                      go('conflict')
                    }}
                  >
                    مقارنة كاملة
                  </button>
                  <button
                    onClick={() => {
                      show('')
                      go('editor')
                    }}
                  >
                    فتح الإصدار المحفوظ
                  </button>
                </>
              ) : (
                <>
                  <button
                    onClick={() => {
                      show('')
                      go('recovery')
                    }}
                  >
                    استعادة المسودة
                  </button>
                  <button
                    onClick={() => {
                      show('')
                      go('original')
                    }}
                  >
                    المخرجات الأصلية
                  </button>
                </>
              )}
              <button onClick={close}>الاحتفاظ بالمسودة المحلية</button>
              <button
                disabled={modal !== 'conflict' && !b.versions.length}
                onClick={() => {
                  if (modal === 'conflict') edit(b.index, cur.original)
                  else recover(b.versions.length)
                  close()
                }}
              >
                {modal === 'conflict'
                  ? 'استخدام النسخة الأخرى'
                  : 'استعادة آخر نسخة محفوظة'}
              </button>
            </>
          ) : modal === 'preview' ? (
            <BookView
              kind="preview"
              total={units(doc)}
              change={(page) => save({ page, index: 0 })}
            />
          ) : (
            <>
              {modal === 'original' && (
                <>
                  <ExportOptions original total={units(doc)} />
                  <div className="row wrap">
                    {['conflict', 'recovery'].map((k) => (
                      <button
                        key={k}
                        onClick={() => {
                          show('')
                          go(k)
                        }}
                      >
                        {tools[k][0]}
                      </button>
                    ))}
                  </div>
                </>
              )}
              <textarea
                aria-label="المعاينة"
                rows={10}
                value={variant(modal)}
                readOnly
              />
            </>
          )}
        </Modal>
      )}
    </div>
  )
}
