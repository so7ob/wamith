import { useEffect, useState, useRef, type MutableRefObject } from 'react'
import {
  Plus,
  ArrowRight,
  Columns3,
  Download,
  RefreshCw,
  Search,
  ChevronLeft,
  ChevronRight,
  ArrowDownUp,
  ListChecks,
  Clock,
  CheckCircle,
  LoaderCircle,
  OctagonX,
  CircleAlert,
  PauseCircle,
  Server,
  SlidersHorizontal,
  Activity,
  History,
} from 'lucide-react'
import { request, message, User, Failure } from './gateway'
import {
  states,
  kinds,
  csv,
  time,
  download,
  Notices,
  Limits,
  Monitor,
} from './Operations5'
import { useEdges } from './Profile5'
import './jobs5.css'
const tabs = [
  ['', 'كل المهام', ListChecks],
  ['waiting', states.waiting, Clock],
  ['running', states.running, LoaderCircle],
  ['partial', states.partial, PauseCircle],
  ['failed', states.failed, CircleAlert],
  ['complete', states.complete, CheckCircle],
  ['cancelled', states.cancelled, OctagonX],
  ['held', states.held, PauseCircle],
] as const
const adminTabs = [
  ['center', 'مركز المهام', ListChecks],
  ['limits', 'الحصص والأولوية', SlidersHorizontal],
  ['servers', 'الخوادم والموارد', Server],
  ['logs', 'سجل التشغيل', Activity],
] as const
export const management = adminTabs.map((t) => t[0]) as string[]
type Job = {
  id: string
  owner: string
  document?: string
  kind: string
  title: string
  label: string
  state: string
  reason: string
  failed: number
  done: number
  total: number
  priority: number
  worker?: string
  attempt: number
  updated: string
  created: string
  journey: string
  settings: {
    text_source?: string
    source_task?: string
    sources?: { number: number; revision?: string; unit?: string }[]
    profile?: string
    replaces?: { task: string; attempt: string; reason: string }
    model_version?: string
    scope?: number[]
  }
}
type Detail = Job & {
  units: {
    id: string
    number: number
    state: string
    worker?: string
    generation: number
    error?: string
    digest?: string
  }[]
  events: { id: number; code: string; trace: string; at: string }[]
  attempts: { id: string; ordinal: number; state: string; reason: string }[]
  executable: boolean
  context: {
    ordinal?: number
    notice?: number
    attempt: string | null
    journey: string
    task: string
  }
}
type Results = { total: number; items: Job[]; counts: Record<string, number> }
type View = {
  term: string
  tab: string
  kind: string
  sort: string
  desc: boolean
  offset: number
  reason: string
  top: number
  hidden: string[]
  keys: string[]
}
export type Memory = MutableRefObject<Record<string, View>>
const initial: View = {
  term: '',
  tab: '',
  kind: '',
  sort: 'updated',
  desc: true,
  offset: 0,
  reason: '',
  top: 0,
  hidden: [],
  keys: [],
}
const reasons: Record<string, string> = {
  pending: 'بقيت وحدات بانتظار الاستئناف',
  single: 'وحدة واحدة',
  queue: 'انتظار دور المعالجة',
  pressure: 'تعليق التدريب بسبب الضغط',
  window: 'خارج نافذة التدريب',
  timeout: 'انتهت مهلة النتيجة',
  processing: 'المعالجة',
  resource: 'المورد غير متاح',
  input: 'مصدر غير صالح',
  done: 'اكتمل العمل',
  owner: 'طلب المالك',
  capacity: 'الحصة غير كافية',
  permissions: 'تلزم مراجعة الصلاحية',
  resume: 'استئناف',
  retry: 'محاولة جديدة',
  recovery: 'استعادة بعد انقطاع',
  published: 'ثُبّتت النتيجة',
  accepted: 'استلام المهمة',
  expired: 'انتهى الحجز',
}
const names: Record<string, string> = {
  title: 'الاسم',
  state: 'الحالة',
  progress: 'التقدم',
  updated: 'آخر تحديث',
  created: 'التاريخ',
  label: 'المالك',
  kind: 'النوع',
  priority: 'الأولوية',
  worker: 'العامل',
}
function progress(row: Job) {
  return (
    <div className="meter5">
      <progress max={row.total} value={row.done} />
      <bdi>
        {row.done} / {row.total}
      </bdi>
    </div>
  )
}
function badge(state: string) {
  return <span className={'badge5 ' + state}>{states[state] || state}</span>
}
type TextSources = {
  tasks: { id: string; pages: number[]; state: string; created: string }[]
  versions: { number: number; id?: string; saved_at?: string }[]
}
const textModes: Record<string, string> = {
  legacy: 'آخر نسخة محفوظة عند الطلب أو القراءة الأولى',
  original: 'القراءة الأولى فقط',
  ocr: 'نتيجة مهمة قراءة محددة',
  revision: 'نسخة محفوظة لكل صفحة',
}
function Create({
  reading,
  failed,
  user,
  open,
  close,
}: {
  user: User
  open: (id: string) => void
  reading?: Detail
  failed?: Detail
  close: () => void
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const [books, set] = useState<
    { title: string; id: string; version?: string; pages?: number }[]
  >([])
  const [models, list] = useState<
    { id: string; name: string; version: string; preferred: boolean }[]
  >([])
  const [kind, pick] = useState(reading ? 'export' : failed?.kind || 'read')
  const [book, chooseBook] = useState(reading?.document || '')
  const [mode, chooseMode] = useState(reading ? 'ocr' : 'legacy')
  const [selectedRead, chooseRead] = useState(reading?.id || '')
  const [sources, setSources] = useState<TextSources>()
  const [scope, typeScope] = useState(
    reading
      ? reading.units
          .filter((v) => v.digest)
          .map((v) => v.number)
          .join(',')
      : failed?.settings.scope?.join(',') || '',
  )
  const textJob = kind === 'export' || kind === 'integration'
  useEffect(() => {
    setSources(undefined)
    if (!textJob || !book || !['ocr', 'revision'].includes(mode)) return
    let active = true
    request<TextSources>('tasks/text-sources/' + encodeURIComponent(book))
      .then((v) => {
        if (active) setSources(v)
      })
      .catch((e) => {
        if (active) say(message(e))
      })
    return () => {
      active = false
    }
  }, [book, textJob, mode])
  const numbers = scope.trim()
    ? Array.from(
        new Set(
          scope
            .trim()
            .split(/[,،\s]+/)
            .map(Number),
        ),
      )
    : Array.from(new Set(sources?.versions.map((v) => v.number)))
  const committed = sources?.tasks.find((t) => t.id === selectedRead)
  const [error, say] = useState('')
  const [busy, wait] = useState(false)
  const intent = useRef({ signature: '', key: '' })
  useEffect(() => {
    const dlg = ref.current!
    dlg.showModal()
    request<{ items: typeof books }>(
      failed ? 'tasks/' + failed.id + '/sources' : 'books',
    )
      .then((x) => {
        set(x.items)
        if (failed && !x.items.length) say('لا توجد مصادر بديلة متاحة')
      })
      .catch((e) => say(message(e)))
    request<{ models: typeof models }>('capabilities')
      .then((x) => list(x.models))
      .catch((e) => say(message(e)))
    return () => dlg.close()
  }, [])
  return (
    <dialog
      ref={ref}
      className="surface composer5"
      aria-label={failed ? 'إعادة اختيار المصدر' : 'تحويل جديد'}
      onCancel={(e) => {
        e.preventDefault()
        if (!busy) close()
      }}
    >
      <form
        onSubmit={async (e) => {
          e.preventDefault()
          if (busy) return
          const f = new FormData(e.currentTarget)
          const input = String(f.get('scope') || '').trim()
          const pages = input ? input.split(/[,،\s]+/).map(Number) : []
          if (
            new Set(pages).size !== pages.length ||
            pages.some((v) => !Number.isInteger(v) || v < 1)
          )
            return say('أدخل أرقام صفحات مختلفة وموجبة')
          const source = books.find((x) => x.id === f.get('document'))
          if (
            failed &&
            (!source?.version || pages.some((n) => n > (source.pages || 0)))
          )
            return say('راجع نطاق الصفحات للمصدر المختار')
          if (
            textJob &&
            mode === 'ocr' &&
            (!committed || numbers.some((n) => !committed.pages.includes(n)))
          )
            return say('حدّد الصفحات المكتملة فقط في المهمة المختارة')
          const payload = {
            ...(textJob
              ? {
                  text_source: mode,
                  ...(mode === 'ocr'
                    ? { source_task: selectedRead }
                    : mode === 'revision'
                      ? {
                          revisions: Object.fromEntries(
                            numbers.map((n) => [n, f.get('version-' + n)]),
                          ),
                        }
                      : {}),
                }
              : {}),
            ...(failed
              ? {
                  replaces: failed.id,
                  failed_attempt: failed.attempts.find(
                    (a) => a.ordinal === failed.attempt,
                  )?.id,
                  source_version: source?.version,
                }
              : {}),
            kind,
            document: f.get('document'),
            pages,
            model: f.get('model') || null,
            profile: f.get('profile') || 'quality',
            priority: Number(f.get('priority') ?? 1),
            steps: Number(f.get('steps') || 1),
          }
          const signature = JSON.stringify(payload)
          if (intent.current.signature !== signature)
            intent.current = { signature, key: crypto.randomUUID() }
          say('')
          wait(true)
          try {
            const v = await request<{ id: string }>('tasks', {
              ...payload,
              operation: intent.current.key,
            })
            open(v.id)
          } catch (e) {
            say(message(e) + ' · راجع النطاق والحصة وإتاحة النموذج')
            wait(false)
          }
        }}
      >
        <h2>{failed ? 'إعادة اختيار المصدر' : 'تحويل جديد'}</h2>
        {failed && (
          <p>
            ستنشأ مهمة مستقلة عن <bdi>{failed.id.slice(0, 8)}</bdi> · المحاولة{' '}
            {failed.attempt} · {reasons[failed.reason] || failed.reason}. لن
            تنتقل النتائج أو التصحيحات.
          </p>
        )}
        <p>اختر مصدرًا مسجلًا في مكتبتك.</p>
        <label>
          نوع المهمة
          <select
            name="kind"
            disabled={!!failed}
            value={kind}
            onChange={(e) => pick(e.target.value)}
          >
            {Object.entries(kinds)
              .filter(([k]) => k !== 'training' || user.role === 'admin')
              .map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
          </select>
        </label>
        {kind !== 'training' ? (
          <>
            <label>
              المستند
              <select
                name="document"
                required
                value={book}
                onChange={(e) => {
                  chooseBook(e.target.value)
                  chooseRead('')
                }}
              >
                <option value="">اختر مستندًا</option>
                {books.map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.title} · {x.id.slice(0, 8)}
                    {x.version &&
                      ' · ' + x.pages + ' صفحة · ' + x.version.slice(0, 8)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              الصفحات بالترتيب
              <input
                dir="ltr"
                name="scope"
                value={scope}
                onChange={(e) => typeScope(e.target.value)}
                placeholder="1, 3, 7"
              />
            </label>
            <small>اتركه فارغًا لكل الصفحات المتاحة.</small>
            {textJob && (
              <>
                <label>
                  مصدر النص
                  <select
                    name="text_source"
                    value={mode}
                    onChange={(e) => chooseMode(e.target.value)}
                  >
                    {Object.entries(textModes).map(([k, v]) => (
                      <option key={k} value={k}>
                        {v}
                      </option>
                    ))}
                  </select>
                </label>
                {mode === 'ocr' && sources && (
                  <>
                    <label>
                      مهمة القراءة
                      <select
                        required
                        name="source_task"
                        value={selectedRead}
                        onChange={(e) => chooseRead(e.target.value)}
                      >
                        <option value="">
                          اختر مهمة مكتملة الصفحات المطلوبة
                        </option>
                        {sources.tasks.map((v) => (
                          <option key={v.id} value={v.id}>
                            {time(v.created)} · {v.id.slice(0, 8)} ·{' '}
                            {states[v.state]} · {v.pages.length} صفحة
                          </option>
                        ))}
                      </select>
                    </label>
                    {committed && (
                      <small>
                        الصفحات المثبّتة ·{' '}
                        <bdi>{committed.pages.join(', ')}</bdi>
                      </small>
                    )}
                    {!sources.tasks.length && (
                      <p>لا توجد نتائج قراءة متاحة لهذا المستند.</p>
                    )}
                  </>
                )}
                {mode === 'revision' &&
                  sources &&
                  numbers.map((n) => (
                    <label key={n}>
                      نسخة الصفحة {n}
                      <select required name={'version-' + n}>
                        <option value="">اختر نسخة محفوظة</option>
                        {sources.versions
                          .filter((v) => v.number === n && v.id)
                          .map((v) => (
                            <option key={v.id} value={v.id}>
                              {v.saved_at ? time(v.saved_at) : 'نسخة سابقة'} ·{' '}
                              {v.id?.slice(0, 8)}
                            </option>
                          ))}
                      </select>
                    </label>
                  ))}
                <small>يُثبّت الاختيار عند الإرسال. المسودات غير مشمولة.</small>
              </>
            )}
          </>
        ) : (
          <>
            <p>معايرة محدودة على أمثلة مصطنعة، دون تعديل أوزان القراءة.</p>
            <label>
              خطوات التدريب
              <input
                name="steps"
                type="number"
                min="1"
                max="100"
                defaultValue={3}
              />
            </label>
          </>
        )}
        {kind === 'read' && (
          <>
            <label>
              نموذج القراءة
              <select name="model">
                <option value="">الافتراضي الحالي</option>
                {models.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name} · {m.version}
                  </option>
                ))}
              </select>
            </label>
            <label>
              ملف المعالجة
              <select name="profile" defaultValue={failed?.settings.profile}>
                <option value="quality">جودة</option>
                <option value="balanced">متوازن</option>
                <option value="fast">سريع</option>
              </select>
            </label>
          </>
        )}
        <label>
          الأولوية
          <select name="priority" defaultValue="1">
            <option value="0">منخفضة</option>
            <option value="1">عادية</option>
            {user.role === 'admin' && <option value="2">مرتفعة</option>}
          </select>
        </label>
        {error && <p role="alert">{error}</p>}
        <div className="tools4">
          <button
            className="primary4"
            disabled={
              busy ||
              (textJob && ['ocr', 'revision'].includes(mode) && !sources) ||
              (!!failed && !books.length)
            }
          >
            {failed ? 'تأكيد المصدر الجديد' : 'إرسال المهمة'}
          </button>
          <button type="button" disabled={busy} onClick={close}>
            إلغاء
          </button>
        </div>
      </form>
    </dialog>
  )
}
function UnitSummary({ row }: { row: Detail }) {
  const remaining = row.total - row.done
  return (
    <section className="jobSummary51" id="summary5" tabIndex={-1}>
      <div className="stage51">
        <b>التقدّم · {Math.floor((row.done * 100) / row.total)}٪</b>
        <span>
          {row.state === 'waiting'
            ? 'بانتظار الإسناد'
            : row.state === 'complete'
              ? 'ثُبّتت النتائج'
              : row.state === 'running'
                ? 'تنفيذ الوحدات'
                : states[row.state]}
        </span>
      </div>
      {progress(row)}
      <div className="numbers51">
        <span>
          المنجز <b>{row.done}</b>
        </span>
        <span>
          المتبقي <b>{remaining}</b>
        </span>
        <span>
          المتعثر <b>{row.failed}</b>
        </span>
      </div>
      <small>
        المتبقي يشمل المتعثر. النطاق الأصلي ·{' '}
        <bdi>
          {row.kind === 'training' ? row.total : row.settings.scope?.join('، ')}
        </bdi>
      </small>
      {row.state === 'cancelled' && (
        <p>
          بقيت النتائج المثبّتة وعددها {row.done} في السجل. لا تُنفّذ الوحدات
          الملغاة تلقائيًا.
        </p>
      )}
    </section>
  )
}
function Task({
  user,
  open,
  id,
  reason,
  back,
  library,
}: {
  id: string
  reason: string
  back: () => void
  user: User
  open: (id: string) => void
  library: (id: string) => void
}) {
  const [reading, composeText] = useState<Detail>()
  const [preview, showPreview] = useState<{ id: string; text: string }>()
  const [replacement, replace] = useState<Detail>()
  const sourceButton = useRef<HTMLButtonElement>(null)
  const [data, set] = useState<Detail>()
  const [error, say] = useState('')
  const [selected, select] = useState('')
  const [rev, refresh] = useState(0)
  const [busy, wait] = useState(false)
  const [task, notice, attempt] = id.split('/')
  const path = 'tasks/' + task
  const suffix = '?reason=' + reason
  const query = reason
    ? suffix
    : notice
      ? '?notice=' +
        notice +
        (attempt === 'unknown' ? '' : '&attempt=' + attempt)
      : '?'
  const first = useRef(true)
  const cursor = useRef(0)
  useEffect(() => {
    let active = true,
      timer: number
    async function load() {
      try {
        const x = await request<Detail>(
          path + query + '&after=' + cursor.current,
        )
        if (!active) return
        if (first.current && x.state === 'complete')
          select(x.units.find((v) => v.digest)?.id || '')
        first.current = false
        cursor.current = x.events.at(-1)?.id ?? cursor.current
        set((prev) => ({
          ...x,
          events: [...(prev?.events || []), ...x.events],
        }))
        say('')
      } catch (e) {
        if (active) {
          if (e instanceof Failure && e.status === 403) {
            set(undefined)
            cursor.current = 0
          }
          say(message(e))
        }
      } finally {
        if (active) timer = window.setTimeout(load, 2500)
      }
    }
    load()
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [path, query, rev])
  async function act(action: string, title: string) {
    if (
      busy ||
      !window.confirm(
        title + ' لهذه المهمة؟ تُحفظ الوحدات المكتملة وسجل المحاولات.',
      )
    )
      return
    wait(true)
    try {
      await request(path + '/' + action, {})
      refresh((v) => v + 1)
    } catch (e) {
      say(message(e))
    } finally {
      wait(false)
    }
  }
  const unit = data?.units.find((v) => v.id === selected)
  const link = unit ? path + '/results/' + unit.id + (reason ? suffix : '') : ''
  return (
    <section className="surface detail5" data-task={task}>
      <div className="tools4">
        <button onClick={back}>
          <ArrowRight size={16} />
          العودة إلى القائمة
        </button>
        <button onClick={() => refresh((v) => v + 1)}>
          <RefreshCw size={16} />
          تحديث التقدم
        </button>
      </div>
      {error && <p role="alert">تعذر تحديث التقدم · {error}</p>}
      {!data && !error && <p role="status">جارٍ تحميل المهمة…</p>}
      {data && (
        <>
          {reading && (
            <Create
              reading={reading}
              user={user}
              open={open}
              close={() => composeText(undefined)}
            />
          )}
          {['integration', 'export'].includes(data.kind) && (
            <p>
              مصدر النص · {textModes[data.settings.text_source || 'legacy']}{' '}
              <bdi>{data.settings.source_task}</bdi> · الصفحات{' '}
              <bdi>{data.settings.scope?.join(', ')}</bdi>
              {data.settings.sources
                ?.filter((x) => x.revision)
                .map((x) => (
                  <small key={x.number}>
                    {' '}
                    · {x.number} / {x.revision}
                  </small>
                ))}
            </p>
          )}
          {replacement && (
            <Create
              failed={replacement}
              user={user}
              open={open}
              close={() => {
                replace(undefined)
                requestAnimationFrame(() => sourceButton.current?.focus())
              }}
            />
          )}
          {data.settings.replaces && (
            <p>
              مصدر بديل للمهمة <bdi>{data.settings.replaces.task}</bdi> ·{' '}
              {reasons[data.settings.replaces.reason] ||
                data.settings.replaces.reason}
            </p>
          )}
          <h2 className="taskName51">{data.title || kinds[data.kind]}</h2>
          <p data-reference={data.context.attempt || 'unknown'}>
            مرجع المتابعة ·{' '}
            {data.context.ordinal
              ? 'المحاولة ' + data.context.ordinal
              : 'محاولة الإشعار غير محددة'}
            {notice ? ' · من الإشعار' : ' · الحالية'}
          </p>
          {!data.executable && (
            <p role="status">
              يتطلب التنفيذ تفويض النموذج المثبّت. السجل محفوظ.
            </p>
          )}
          <div className="tools4">
            {badge(data.state)}
            <b>
              {kinds[data.kind]} · {data.label}
            </b>
            <span>
              {data.state === 'failed' && data.reason === 'processing'
                ? 'تعذّرت معالجة الوحدة. راجع المصدر أو أعد المحاولة.'
                : reasons[data.reason] || data.reason}
            </span>
          </div>
          <UnitSummary row={data} />
          <p>
            {reason ? 'اطلاع إداري للقراءة فقط · ' : 'مكتبتي · '}المحاولة
            الحالية {data.attempt} · العامل {data.worker || 'لم يُسند'} ·{' '}
            {data.settings.model_version}
          </p>
          <details>
            <summary>مرجع الرحلة ومعرّفات المتابعة</summary>
            <p>
              الرحلة · <bdi>{data.journey}</bdi>
            </p>
            <p>
              المهمة · <bdi>{data.id}</bdi>
            </p>
            <button
              onClick={() =>
                navigator.clipboard
                  .writeText(data.journey)
                  .catch(() => say('تعذّر النسخ، حدّد المعرّف يدويًا'))
              }
            >
              نسخ معرّف الرحلة
            </button>
          </details>
          <div className="tools4">
            {!reason && (
              <>
                {['waiting', 'running', 'partial', 'held'].includes(
                  data.state,
                ) && (
                  <button
                    disabled={busy}
                    onClick={() => act('cancel', 'تأكيد الإلغاء')}
                  >
                    إلغاء المهمة
                  </button>
                )}
                {data.executable &&
                  ['partial', 'held'].includes(data.state) && (
                    <button
                      disabled={busy}
                      onClick={() => act('resume', 'استئناف الناقص')}
                    >
                      استئناف الناقص
                    </button>
                  )}
                {data.executable &&
                  ['failed', 'cancelled'].includes(data.state) && (
                    <button
                      disabled={busy}
                      onClick={() => act('retry', 'إعادة المحاولة')}
                    >
                      إعادة المحاولة
                    </button>
                  )}
                {data.document &&
                  ['failed', 'partial'].includes(data.state) && (
                    <button ref={sourceButton} onClick={() => replace(data)}>
                      إعادة اختيار المصدر
                    </button>
                  )}
                {data.kind === 'read' && data.done > 0 && (
                  <button onClick={() => composeText(data)}>
                    تصدير هذه القراءة
                  </button>
                )}
                {data.document && (
                  <button onClick={() => library(data.document!)}>
                    فتح في مكتبتي
                  </button>
                )}
              </>
            )}
            {data.kind === 'read' && (
              <>
                <button
                  onClick={() => document.getElementById('summary5')?.focus()}
                >
                  تقدم الصفحات
                </button>
                <button
                  onClick={() => {
                    document.getElementById('units5')?.focus()
                    document.getElementById('units5')?.scrollIntoView()
                  }}
                >
                  تقدم كل صفحة
                </button>
              </>
            )}
            <button
              onClick={() => {
                select(
                  data.units.find((x) => x.state === 'failed')?.id ||
                    data.units[0]?.id ||
                    '',
                )
                document.getElementById('units5')?.scrollIntoView()
              }}
            >
              عرض الوحدات
            </button>
            <button
              onClick={() =>
                download(
                  'task-context.json',
                  JSON.stringify(data.context),
                  'application/json',
                )
              }
            >
              تنزيل مرجع المتابعة
            </button>
          </div>
          <h3 id="units5" tabIndex={-1}>
            {data.kind === 'read' ? 'تقدّم كل صفحة' : 'وحدات العمل'}
          </h3>
          <div className={'pageMap51' + (unit ? ' picked51' : '')}>
            <div className="units5" tabIndex={0} aria-label="خريطة الوحدات">
              {data.units.map((v) => (
                <button
                  key={v.id}
                  data-unit={v.id}
                  aria-pressed={selected === v.id}
                  onClick={() => select(v.id)}
                >
                  {v.number} {badge(v.state)}
                </button>
              ))}
            </div>
            {unit && (
              <article className="tile5" data-detail={unit.id}>
                <button
                  className="closeTile51"
                  onClick={() => {
                    select('')
                    document
                      .querySelector<HTMLButtonElement>(
                        '[data-unit="' + unit.id + '"]',
                      )
                      ?.focus()
                  }}
                >
                  إغلاق
                </button>
                <h3>الوحدة {unit.number}</h3>
                {badge(unit.state)} · الجيل {unit.generation} ·{' '}
                {unit.worker || '—'}
                <p>{unit.error && reasons[unit.error]}</p>
                {unit.digest && (
                  <>
                    <code>{unit.digest}</code>
                    <div className="tools4">
                      <a
                        download={'result-' + unit.id + '.json'}
                        href={'/api/v1/' + link}
                      >
                        تنزيل النتيجة JSON
                      </a>
                      {data.kind === 'export' && (
                        <button
                          onClick={() =>
                            request<{ text: string }>(link)
                              .then((v) =>
                                showPreview({ id: unit.id, text: v.text }),
                              )
                              .catch((e) => say(message(e)))
                          }
                        >
                          معاينة النص
                        </button>
                      )}
                      {data.kind === 'export' && (
                        <button
                          onClick={() =>
                            request<{ text: string }>(link)
                              .then((v) => download('export.txt', v.text))
                              .catch((e) => say(message(e)))
                          }
                        >
                          تنزيل النص
                        </button>
                      )}
                    </div>
                  </>
                )}
                {preview?.id === unit.id && (
                  <pre
                    style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}
                    data-preview={unit.id}
                  >
                    {preview.text}
                  </pre>
                )}
                {data.executable && !reason && unit.state === 'failed' && (
                  <button
                    onClick={() =>
                      act('retry?number=' + unit.number, 'إعادة المحاولة')
                    }
                  >
                    إعادة الفاشل فقط
                  </button>
                )}
              </article>
            )}
          </div>
          <h3 id="attempts51">المحاولات</h3>
          {data.attempts.map((a) => (
            <p key={a.id}>
              {a.ordinal} · {badge(a.state)} · {reasons[a.reason] || a.reason} ·{' '}
              <bdi>{a.id}</bdi>
            </p>
          ))}
          <details>
            <summary>تسلسل الأحداث وأرقام التتبع</summary>
            {data.events.map((e) => (
              <p key={e.id}>
                {time(e.at)} · {states[e.code] || reasons[e.code] || e.code} ·{' '}
                <bdi>{e.trace}</bdi>
              </p>
            ))}
          </details>
        </>
      )}
    </section>
  )
}
export function Jobs({
  user,
  page,
  employee,
  change,
  memory,
}: {
  user: User
  page: string
  employee: string
  change: (k: string, id?: string) => void
  memory: Memory
}) {
  const admin = management.includes(page)
  const bucket = admin ? 'center' : 'jobs'
  const [view, set] = useState(memory.current[bucket] || initial)
  const [selected, choose] = useState(page === 'jobs' ? employee : '')
  const [data, show] = useState<Results>()
  const [error, say] = useState('')
  const [create, compose] = useState(false)
  const [rev, refresh] = useState(0)
  const [history, archive] =
    useState<{ id: string; raw: string; state: string; source: string }[]>()
  const opener = useRef<HTMLElement>()
  const restore = useRef(true)
  const frame = () => document.querySelector('.content4')
  const { term, sort, tab, kind, reason, keys, hidden, desc, offset } = view
  const size = 20
  function patch(x: Partial<View>) {
    const next = { ...view, ...x }
    memory.current[bucket] = next
    set(next)
  }
  function remember() {
    patch({ top: frame()?.scrollTop || 0 })
    opener.current = document.activeElement as HTMLElement
  }
  function open(id: string) {
    if (!create) remember()
    compose(false)
    choose(id)
    if (!admin) window.history.replaceState(null, '', '/#jobs/' + id)
    frame()?.scrollTo(0, 0)
  }
  function back() {
    choose('')
    if (!admin) window.history.replaceState(null, '', '/#jobs')
    restore.current = true
    refresh((v) => v + 1)
    requestAnimationFrame(() => {
      frame()?.scrollTo(0, view.top)
      document
        .querySelector<HTMLButtonElement>(
          '[data-row="' + CSS.escape(selected) + '"] .jobTitle5',
        )
        ?.focus({ preventScroll: true })
    })
  }
  const path =
    'tasks?' +
    new URLSearchParams({
      q: term,
      sort,
      desc: String(desc),
      offset: String(offset),
      limit: String(size),
      ...(tab ? { state: tab } : {}),
      ...(kind ? { kind } : {}),
      ...(admin && reason ? { reason } : {}),
    })
  const enabled =
    ['jobs', 'center'].includes(page) && (!admin || !!reason) && !selected
  useEdges(page + selected + tab + reason)
  useEffect(() => {
    function centerTabs() {
      for (const el of document.querySelectorAll<HTMLElement>(
        '.jobsNav5 [aria-current]',
      )) {
        const parent = el.parentElement!
        const box = el.getBoundingClientRect(),
          rail = parent.getBoundingClientRect()
        if (box.left < rail.left + 14 || box.right > rail.right - 14)
          parent.scrollBy({
            left: box.left - rail.left + (box.width - rail.width) / 2,
          })
      }
    }
    centerTabs()
    const observer = new ResizeObserver(centerTabs)
    document.querySelectorAll('.jobsNav5').forEach((el) => observer.observe(el))
    return () => observer.disconnect()
  }, [page, selected, tab, reason, !!data])
  useEffect(() => {
    if (!enabled) return
    let active = true,
      timer: number
    async function load() {
      try {
        const result = await request<Results>(path)
        if (active) {
          show(result)
          say('')
          if (restore.current) {
            restore.current = false
            requestAnimationFrame(() => frame()?.scrollTo(0, view.top))
          }
        }
      } catch (e) {
        if (active) {
          if (e instanceof Failure && e.status === 403) show(undefined)
          say(message(e))
        }
      } finally {
        if (active) timer = window.setTimeout(load, 3500)
      }
    }
    timer = window.setTimeout(load, 175)
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [enabled, path, rev])
  function filter(x: Partial<View>) {
    show(undefined)
    patch({ offset: 0, top: 0, keys: [], ...x })
  }
  function switchTab(id: string) {
    if (selected) {
      choose('')
      if (!admin) window.history.replaceState(null, '', '/#jobs')
      frame()?.scrollTo(0, 0)
    }
    if (id === tab && !offset) {
      refresh((v) => v + 1)
      return
    }
    filter({ tab: id })
  }
  function paginate(offset: number) {
    // Keep the selection across pages but never label stale rows with a new offset.
    show(undefined)
    say('')
    patch({ offset, top: 0 })
  }
  function go(k: string) {
    remember()
    change(k)
  }
  function toggle(id: string) {
    patch({
      keys: keys.includes(id) ? keys.filter((k) => k !== id) : [...keys, id],
    })
  }
  const current = data?.items.map((x) => x.id) || []
  const all = current.length > 0 && current.every((x) => keys.includes(x))
  const visible = Object.keys(names).filter(
    (k) =>
      (admin || !['label', 'worker', 'priority'].includes(k)) &&
      !hidden.includes(k),
  )
  const pathRef = useRef(path)
  pathRef.current = path
  async function allIds() {
    const query = new URLSearchParams(path.slice(6))
    query.set('limit', '100')
    let count = 0
    const ids = new Set<string>()
    do {
      query.set('offset', String(ids.size))
      const result = await request<Results>('tasks?' + query)
      if (pathRef.current !== path || (count && count !== result.total))
        throw new Error()
      const size = ids.size
      for (const row of result.items) ids.add(row.id)
      if (
        ids.size !== size + result.items.length ||
        (!result.items.length && ids.size < result.total)
      )
        throw new Error()
      count = result.total
    } while (ids.size < count)
    return [...ids]
  }
  async function exportRows() {
    try {
      const ids = keys.length ? keys : await allIds()
      const rows: Job[] = []
      for (let i = 0; i < ids.length; i += 500)
        rows.push(
          ...(await request<Job[]>('tasks/export', {
            ids: ids.slice(i, i + 500),
            ...(admin ? { reason } : {}),
          })),
        )
      csv('wamith-tasks.csv', [
        [
          'المعرّف',
          'الاسم',
          'الحالة',
          'النوع',
          'المنجز',
          'العدد',
          'التاريخ',
          'الرحلة',
        ],
        ...rows.map((r) => [
          r.id,
          r.title,
          states[r.state],
          kinds[r.kind],
          r.done,
          r.total,
          r.created,
          r.journey,
        ]),
      ])
    } catch (e) {
      say(message(e))
    }
  }
  return (
    <div className="jobs5">
      <header className="fixed51" data-admin={admin}>
        {admin && (
          <nav className="sub4 jobsNav5" aria-label="عمليات المعالجة">
            {adminTabs.map(([id, title, Icon]) => (
              <button
                key={id}
                aria-current={id === page ? 'page' : undefined}
                onClick={() => go(id)}
              >
                <Icon size={17} />
                {title}
              </button>
            ))}
          </nav>
        )}
        {['center', 'jobs'].includes(page) && (
          <>
            <div className="tools4 head5">
              <h1>{admin ? 'مركز المهام' : 'مهامي'}</h1>
              {selected && (
                <small>{admin ? 'اطلاع إداري' : 'تفاصيل المهمة'}</small>
              )}
              {!admin && !selected && (
                <button
                  className="primary4"
                  onClick={() => {
                    remember()
                    compose(true)
                  }}
                >
                  <Plus size={17} />
                  تحويل جديد
                </button>
              )}
              {!selected && (
                <button onClick={() => refresh((v) => v + 1)}>
                  <RefreshCw size={16} />
                  تحديث
                </button>
              )}
              {!admin && !selected && (
                <button
                  onClick={() =>
                    history
                      ? archive(undefined)
                      : request<NonNullable<typeof history>>('tasks/history')
                          .then(archive)
                          .catch((e) => say(message(e)))
                  }
                >
                  <History size={17} />
                  السجل السابق
                </button>
              )}
            </div>
            {(!admin || reason) && (
              <nav className="sub4 jobsNav5" aria-label="حالات المهام">
                {tabs.map(([k, v, Icon]) => (
                  <button
                    key={k}
                    data-tab={k}
                    aria-current={tab === k ? 'page' : undefined}
                    onClick={() => switchTab(k)}
                  >
                    <Icon size={16} />
                    {v}
                    <small>{k ? (data?.counts[k] ?? '') : ''}</small>
                  </button>
                ))}
              </nav>
            )}
          </>
        )}
      </header>
      {page === 'limits' ? (
        <Limits employee={employee} back={() => change('users')} />
      ) : page === 'logs' || page === 'servers' ? (
        <Monitor logs={page === 'logs'} />
      ) : page === 'notices' ? (
        <Notices open={(key) => change('jobs', key)} />
      ) : selected ? (
        <Task
          user={user}
          open={open}
          key={selected}
          id={selected}
          reason={admin ? reason : ''}
          back={
            employee === selected && selected.includes('/')
              ? () => change('notices')
              : back
          }
          library={(id) => change('books', id)}
        />
      ) : (
        <>
          {history && (
            <section className="surface">
              {history.map((h) => (
                <p key={h.source + h.id}>
                  <bdi>{h.id}</bdi> · {states[h.state] || 'غير محسومة'} ·{' '}
                  {h.raw}
                </p>
              ))}
            </section>
          )}
          {create && (
            <Create
              user={user}
              close={() => {
                compose(false)
                requestAnimationFrame(() => opener.current?.focus())
              }}
              open={open}
            />
          )}
          {admin && (
            <label>
              سبب الاطلاع الإداري
              <select
                aria-label="سبب الاطلاع الإداري"
                value={reason}
                onChange={(e) => filter({ reason: e.target.value })}
              >
                <option value="">اختر السبب</option>
                <option value="quality">فحص الجودة</option>
                <option value="support">مساندة</option>
                <option value="incident">متابعة عارض</option>
              </select>
            </label>
          )}
          {enabled && (
            <>
              <div className="surface taskList51">
                <div className="tools4 filters51">
                  <Search size={18} />
                  <input
                    type="search"
                    value={term}
                    placeholder="بحث بالاسم أو رقم التتبع"
                    aria-label="بحث في المهام"
                    onChange={(e) => filter({ term: e.target.value })}
                  />
                  <button
                    disabled={!current.length}
                    onClick={() =>
                      allIds()
                        .then((keys) => patch({ keys }))
                        .catch((e) => say(message(e)))
                    }
                  >
                    تحديد كل النتائج
                  </button>
                  <button
                    onClick={exportRows}
                    disabled={!keys.length && !current.length}
                  >
                    <Download size={16} />
                    {keys.length
                      ? 'تصدير المحدد · ' + keys.length
                      : 'تصدير السجل'}
                  </button>
                  {keys.length > 0 && (
                    <button onClick={() => patch({ keys: [] })}>
                      إلغاء التحديد
                    </button>
                  )}
                </div>
                <details className="secondary51">
                  <summary>
                    <Columns3 size={14} /> تخصيص الأعمدة · المرشحات (
                    {Number(!!kind) + hidden.length})
                  </summary>{' '}
                  <select
                    aria-label="نوع المهمة"
                    value={kind}
                    onChange={(e) => filter({ kind: e.target.value })}
                  >
                    <option value="">كل الأنواع</option>
                    {Object.entries(kinds).map(([id, title]) => (
                      <option value={id} key={id}>
                        {title}
                      </option>
                    ))}
                  </select>
                  <div className="tools4">
                    {Object.keys(names)
                      .filter(
                        (k) =>
                          k !== 'title' &&
                          (admin ||
                            !['label', 'worker', 'priority'].includes(k)),
                      )
                      .map((k) => (
                        <label className="row4" key={k}>
                          <input
                            type="checkbox"
                            checked={!hidden.includes(k)}
                            onChange={() =>
                              patch({
                                hidden: hidden.includes(k)
                                  ? hidden.filter((v) => v !== k)
                                  : [...hidden, k],
                              })
                            }
                          />
                          {names[k]}
                        </label>
                      ))}
                  </div>
                </details>
                {error && <p role="alert">{error}</p>}
                {!data && !error && <p role="status">جارٍ تحميل المهام…</p>}
                {data && (
                  <>
                    <div className="scroll5" tabIndex={0}>
                      <table className="jobsTable5">
                        <thead>
                          <tr>
                            <th>
                              <input
                                aria-label="تحديد الصفحة"
                                type="checkbox"
                                checked={all}
                                disabled={!current.length}
                                onChange={() =>
                                  patch({
                                    keys: all
                                      ? keys.filter((k) => !current.includes(k))
                                      : Array.from(
                                          new Set([...keys, ...current]),
                                        ),
                                  })
                                }
                              />
                            </th>
                            {visible.map((k) => (
                              <th key={k}>
                                {[
                                  'title',
                                  'state',
                                  'created',
                                  'progress',
                                  'updated',
                                  'priority',
                                ].includes(k) ? (
                                  <button
                                    className="sort5"
                                    aria-pressed={sort === k}
                                    onClick={() =>
                                      filter({
                                        sort: k,
                                        desc: sort === k ? !desc : false,
                                      })
                                    }
                                  >
                                    {names[k]}
                                    <ArrowDownUp size={14} />
                                  </button>
                                ) : (
                                  names[k]
                                )}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {data.items.map((row) => (
                            <tr key={row.id} data-row={row.id}>
                              <td>
                                <input
                                  type="checkbox"
                                  aria-label={'تحديد ' + row.id}
                                  checked={keys.includes(row.id)}
                                  onChange={() => toggle(row.id)}
                                />
                              </td>
                              {visible.map((k) => (
                                <td key={k}>
                                  {k === 'title' ? (
                                    <>
                                      <button
                                        className="jobTitle5"
                                        onClick={() => open(row.id)}
                                      >
                                        {row.title || kinds[row.kind]}
                                        <small>{row.id.slice(0, 8)}</small>
                                      </button>
                                      <button
                                        className="sort5"
                                        onClick={() => open(row.id)}
                                      >
                                        {row.state === 'complete'
                                          ? 'عرض النتيجة'
                                          : 'التفاصيل'}
                                      </button>
                                    </>
                                  ) : k === 'progress' ? (
                                    progress(row)
                                  ) : k === 'state' ? (
                                    <>
                                      {badge(row.state)}
                                      {row.state !== 'complete' && (
                                        <small>
                                          {reasons[row.reason] ||
                                            states[row.state]}
                                          {row.state === 'waiting'
                                            ? ' · ' +
                                              Math.max(
                                                0,
                                                Math.floor(
                                                  (Date.now() -
                                                    Date.parse(row.updated)) /
                                                    1000,
                                                ),
                                              ) +
                                              ' ث'
                                            : ''}
                                        </small>
                                      )}
                                      {row.state === 'partial' && (
                                        <small>
                                          تبقّى {row.total - row.done} · تعثّر{' '}
                                          {row.failed}
                                        </small>
                                      )}
                                      {row.state === 'cancelled' && (
                                        <small>
                                          حُفظت {row.done} من {row.total}
                                        </small>
                                      )}
                                      {row.state === 'failed' && (
                                        <small>
                                          المحاولة {row.attempt} · راجع المصدر
                                        </small>
                                      )}
                                      {row.state === 'complete' && (
                                        <small>
                                          {row.settings.model_version ||
                                            textModes[
                                              row.settings.text_source || ''
                                            ]}
                                        </small>
                                      )}
                                    </>
                                  ) : k === 'updated' ? (
                                    time(row.updated)
                                  ) : k === 'created' ? (
                                    time(row.created)
                                  ) : k === 'kind' ? (
                                    kinds[row.kind]
                                  ) : k === 'priority' ? (
                                    ['منخفضة', 'عادية', 'مرتفعة'][row.priority]
                                  ) : k === 'label' ? (
                                    row.label
                                  ) : (
                                    row.worker || '—'
                                  )}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    {!data.items.length && <p>لا توجد مهام مطابقة.</p>}
                    <div className="tools4">
                      <button
                        aria-label="السابق"
                        disabled={!offset}
                        onClick={() => paginate(offset - size)}
                      >
                        <ChevronRight size={17} />
                      </button>
                      <span>
                        {data.total ? offset + 1 : 0} –{' '}
                        {offset + data.items.length} من {data.total}
                      </span>
                      <button
                        aria-label="التالي"
                        disabled={offset + size >= data.total}
                        onClick={() => paginate(offset + size)}
                      >
                        <ChevronLeft size={17} />
                      </button>
                    </div>
                  </>
                )}
              </div>
            </>
          )}
        </>
      )}
    </div>
  )
}
