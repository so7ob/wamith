import { useEffect, useState } from 'react'
import { request, message, User } from './gateway'
import { Bell, Activity, Download, RefreshCw, Save } from 'lucide-react'
export const states: Record<string, string> = {
  waiting: 'في الانتظار',
  running: 'قيد المعالجة',
  complete: 'المكتملة',
  partial: 'الجزئية',
  failed: 'المتعثرة',
  cancelled: 'الملغاة',
  held: 'معلّقة',
  leased: 'جارٍ العمل',
  pending: 'بانتظار عامل',
}
export const kinds: Record<string, string> = {
  read: 'قراءة',
  export: 'تصدير',
  integration: 'تكامل',
  training: 'تدريب',
}
export function time(value: string) {
  return new Date(value).toLocaleString('ar')
}
export function download(filename: string, raw: string, type = 'text/plain') {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(
    new Blob([raw], { type: type + ';charset=UTF-8' }),
  )
  a.download = filename
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 5000)
}
export function csv(file: string, values: (string | number)[][]) {
  download(
    file,
    '\ufeff' +
      values
        .map((row) =>
          row
            .map((value) => {
              let v = String(value)
              if (/^[\s]*[=+@-]/.test(v)) v = "'" + v
              return '"' + v.replaceAll('"', '""') + '"'
            })
            .join(','),
        )
        .join('\r\n'),
    'text/csv',
  )
}
type Budget = {
  account: string
  limit_bytes: number | null
  used: number
  reserved: number
  physical: number
  available: number
  limit: number
}
export function Usage({ data }: { data: Budget }) {
  return (
    <>
      <div className="counts5">
        {Object.entries({
          الحصة: data.limit,
          المستخدم: data.used,
          المحجوز: data.reserved,
          المتاح: data.available,
          الفعلي: data.physical,
        }).map(([name, n]) => (
          <div key={name}>
            {name}
            <br />
            <bdi>{n.toLocaleString('en')} بايت</bdi>
          </div>
        ))}
      </div>
      <small>
        الجيجابايت مليار بايت. تُحتسب البصمة مرة لكل مالك، ويشمل الفعلي النسخ بين
        مساحات الحفظ. تُحجز 65,536 بايت للوحدة ثم يُحتسب الحجم الفعلي.
      </small>
    </>
  )
}
type Limit = { gb: number; pages: number; parallel: number }
type Policy = {
  reader: Limit
  premium: Limit
  admin: Limit
  start: string
  end: string
  order: string
  rotate: boolean
  alert: boolean
  pause: boolean
  zone: string
  threshold: number
}
export function Limits({
  employee,
  back,
}: {
  employee: string
  back: () => void
}) {
  const [list, set] = useState<User[]>([])
  const [member, pick] = useState(employee)
  const [data, show] = useState<Budget>()
  const [policy, edit] = useState<Policy>()
  const [note, say] = useState('')
  const [history, audit] = useState<
    { at: string; actor: string; previous: Policy; settings: Policy }[]
  >([])
  const [busy, wait] = useState(false)
  useEffect(() => {
    request<{ members: User[] }>('directory')
      .then((v) => set(v.members))
      .catch((e) => say(message(e)))
    request<Policy>('policy')
      .then(edit)
      .catch((e) => say(message(e)))
  }, [])
  useEffect(() => {
    let active = true
    show(undefined)
    if (member)
      request<Budget>('budget?account=' + encodeURIComponent(member))
        .then((x) => {
          if (active) show(x)
        })
        .catch((e) => say(message(e)))
    return () => {
      active = false
    }
  }, [member])
  const roles = { reader: 'عادي', premium: 'مميز', admin: 'مسؤول' }
  return (
    <>
      <section className="surface">
        <h2>حصة الموظف</h2>
        {employee && <button onClick={back}>العودة إلى المستخدمين</button>}
        <label>
          الموظف
          <select
            aria-label="صاحب الحصة"
            value={member}
            onChange={(e) => pick(e.target.value)}
          >
            <option value="">اختر موظفًا</option>
            {list.map((x) => (
              <option key={x.id} value={x.id}>
                {x.label} · {x.employee}
              </option>
            ))}
          </select>
        </label>
        {data && data.account === member && (
          <form
            key={member}
            onSubmit={async (e) => {
              e.preventDefault()
              const v = new FormData(e.currentTarget).get('gb')
              if (
                !window.confirm('تأكيد تعديل الحصة لهذا الحساب دون حذف ملفاته؟')
              )
                return
              wait(true)
              try {
                show(
                  await request('budget', { account: member, gb: v || null }),
                )
                say('حُفظت حصة الموظف')
              } catch (e) {
                say(message(e))
              } finally {
                wait(false)
              }
            }}
          >
            <Usage data={data} />
            <label>
              حصة التخزين بالجيجابايت
              <input
                name="gb"
                type="number"
                min="0"
                max="100000"
                step="0.000000001"
                placeholder="حصة الدور"
                defaultValue={
                  data.limit_bytes === null ? '' : data.limit_bytes / 1e9
                }
              />
            </label>
            <small>
              تطبّق على الموظف المحدد وحده. اترك القيمة فارغة للعودة إلى حد
              الدور.
            </small>
            <button disabled={busy}>حفظ حصة الموظف</button>
          </form>
        )}
      </section>
      <p role="status">{note}</p>
      {policy && (
        <form
          className="surface"
          onSubmit={async (e) => {
            e.preventDefault()
            if (!window.confirm('حفظ سياسة المختبر للجهة؟')) return
            wait(true)
            try {
              edit(await request('policy', policy))
              say('حُفظت الحصص والأولوية')
              audit(await request('policy/history'))
            } catch (e) {
              say(message(e))
            } finally {
              wait(false)
            }
          }}
        >
          <div className="policy51">
            <h2>حدود الاستخدام لكل دور</h2>
            <p>
              قيم المختبر قابلة للتغيير. حصة الموظف المحددة تتقدم على قيمة
              الدور.
            </p>
            {(Object.keys(roles) as (keyof typeof roles)[]).map((k) => (
              <div className="tools4" key={k}>
                <b>{roles[k]}</b>
                {(['gb', 'pages', 'parallel'] as const).map((field, i) => (
                  <label key={field}>
                    {['جيجابايت', 'صفحات يومية', 'مهام متزامنة'][i]}
                    <input
                      type="number"
                      required
                      min={1}
                      value={policy[k][field]}
                      onChange={(e) =>
                        edit({
                          ...policy,
                          [k]: {
                            ...policy[k],
                            [field]: Number(e.target.value),
                          },
                        })
                      }
                    />
                  </label>
                ))}
              </div>
            ))}
          </div>
          <div className="policy51">
            <h2>خادم المعالجة</h2>
            <p>سياسة الجهة · ترتيب الطوابير ونافذة التدريب</p>
            <div className="tools4">
              <label>
                ترتيب الأولوية
                <select
                  value={policy.order}
                  onChange={(e) => edit({ ...policy, order: e.target.value })}
                >
                  <option value="interactive">
                    القراءة ثم التصدير ثم التدريب
                  </option>
                  <option value="fifo">حسب الوصول</option>
                </select>
              </label>
              {(['start', 'end'] as const).map((k, i) => (
                <label key={k}>
                  {i ? 'نهاية النافذة' : 'بداية نافذة التدريب'}
                  <input
                    required
                    type="time"
                    value={policy[k]}
                    onChange={(e) => edit({ ...policy, [k]: e.target.value })}
                  />
                </label>
              ))}
              <label>
                المنطقة الزمنية
                <input
                  required
                  dir="ltr"
                  value={policy.zone}
                  onChange={(e) => edit({ ...policy, zone: e.target.value })}
                />
              </label>
              <label>
                عتبة الضغط بالمهام
                <input
                  required
                  type="number"
                  min="1"
                  value={policy.threshold}
                  onChange={(e) =>
                    edit({ ...policy, threshold: +e.target.value })
                  }
                />
              </label>
            </div>
            <small>
              تساوي الوقتين يتيح التدريب طوال اليوم. يسري التعليق بين وحدتين مع
              إبقاء آخر نقطة حفظ.
            </small>
            {(['rotate', 'alert', 'pause'] as const).map((k, i) => (
              <label className="row4" key={k}>
                <input
                  type="checkbox"
                  checked={policy[k]}
                  onChange={(e) => edit({ ...policy, [k]: e.target.checked })}
                />
                {
                  [
                    'توزيع دوري بين المستخدمين',
                    'إخطار صاحب الحساب عند بلوغ 80٪',
                    'تعليق التدريب عند ازدياد الضغط',
                  ][i]
                }
              </label>
            ))}
            <div className="tools4">
              <button disabled={busy} className="primary4">
                <Save size={17} />
                حفظ الحصص
              </button>
              <button
                type="button"
                onClick={() =>
                  request<typeof history>('policy/history')
                    .then(audit)
                    .catch((e) => say(message(e)))
                }
              >
                سجل التغييرات
              </button>
            </div>
          </div>
          {history.map((x) => (
            <details key={x.at}>
              <summary>
                {time(x.at)} · {list.find((v) => v.id === x.actor)?.label}
              </summary>
              <p dir="ltr">
                {JSON.stringify(x.previous)} → {JSON.stringify(x.settings)}
              </p>
            </details>
          ))}
        </form>
      )}
    </>
  )
}
type Sample = {
  instance?: string
  started?: number
  measured: number
  state: string
  rss: number | null
  cpu_seconds: number | null
}
type Health = {
  services: {
    app: Sample
    processing: Sample & {
      configured: string[]
      active: string[]
      seen?: number
    }
    host: {
      cores: number
      load: number
      memory: number
      available: number
      disk: number
      free: number
      gpu: number[][] | null
      measured: number
    }
  }
  cpu: number
  free: number
  application: string
  database: string
  workers: {
    name: string
    queues: string[]
    seen: string
    responding: boolean
    busy: number
    last_success?: string
  }[]
}
const incident: Record<string, string> = {
  leased: 'إسناد وحدة',
  published: 'تثبيت النتيجة',
  created: 'إنشاء المهمة',
  accepted: 'استلام المهمة',
  queue: 'في قائمة الانتظار',
  input: 'تعذّرت قراءة المصدر',
  processing: 'تنفيذ المعالجة',
  held: 'تعليق المهمة',
  waiting: 'انتظار',
  partial: 'إنجاز جزئي',
  failed: 'تعذّرت المعالجة',
  owner: 'طلب المالك',
  retry: 'إعادة محاولة',
  expired: 'انتهاء الحجز',
  recovery: 'استعادة العمل',
  resume: 'استئناف الناقص',
  capacity: 'نفاد الحصة',
  resource: 'تعذر المورد',
  single: 'معالجة وحدة محددة',
  permissions: 'تعليق بسبب الصلاحيات',
  timeout: 'انتهاء المهلة',
  published_duplicate: 'استلام متكرر',
  window: 'خارج نافذة التدريب',
  pressure: 'ضغط المعالجة',
  pending: 'انتظار الاستئناف',
  done: 'اكتملت الوحدات',
}
const levels: Record<string, string> = {
  info: 'معلومة',
  warning: 'تحذير',
  error: 'خطأ',
}
const serviceStatus: Record<string, string> = {
  ready: 'جاهز',
  degraded: 'تشغيل جزئي',
  disconnected: 'منقطع',
}
const measured = (v?: number) =>
  v ? time(new Date(v * 1000).toISOString()) : 'غير متاح'
function Services({ services: { app, processing, host } }: Health) {
  const bytes = (v: number | null, unit = 1e9) =>
    v == null
      ? 'غير متاح'
      : (v / unit).toFixed(2) + (unit === 1e9 ? ' ج.ب' : ' م.ب')
  return (
    <>
      <div className="services51">
        {[app, processing].map((x, i) => (
          <article
            key={i}
            className="tile5"
            data-service={i ? 'processing' : 'app'}
            data-state={x.state}
          >
            <div className="stage51">
              <b>{i ? 'خادم المعالجة' : 'خادم التطبيق والبيانات'}</b>
              <strong className={'service51 ' + x.state}>
                {serviceStatus[x.state]}
              </strong>
            </div>
            <p>
              {i
                ? 'معالجة على CPU · ' +
                  processing.active.length +
                  ' من ' +
                  processing.configured.length +
                  ' عمّال'
                : 'FastAPI · PostgreSQL'}
            </p>
            <small>
              آخر نبض · {measured(i ? processing.seen : x.measured)}
            </small>
            <p>
              الذاكرة {bytes(x.rss, 1e6)} · وقت المعالج{' '}
              {x.cpu_seconds?.toFixed(1) ?? 'غير متاح'} ث
            </p>
            {i === 1 && <span>{processing.configured.join(' · ')}</span>}
            {i === 1 && x.state !== 'ready' && (
              <p role="status">
                لم يصل نبض حديث من{' '}
                {processing.configured
                  .filter((k) => !processing.active.includes(k))
                  .join('، ') || 'خدمة المعالجة'}
                . افحص الخدمة وقناة الاتصال.
              </p>
            )}
            <details>
              <summary>تفاصيل المثيل</summary>
              <bdi>{x.instance || 'غير متاح'}</bdi>
              <p>البدء · {measured(x.started)}</p>
              <p>القياس · {measured(x.measured)}</p>
            </details>
          </article>
        ))}
      </div>
      <div className="device51">
        <b>جهاز واحد · موارد مشتركة</b>
        <small>القياس · {measured(host.measured)}</small>
        <span>
          {host.cores} معالجًا منطقيًا · حمل الدقيقة {host.load.toFixed(2)}
        </span>
        <span>
          الذاكرة المتاحة {bytes(host.available)} من {bytes(host.memory)}
        </span>
        <span>
          التخزين المتاح {bytes(host.free)} من {bytes(host.disk)}
        </span>
        <span>
          GPU ·{' '}
          {host.gpu
            ?.map((g) => g[0] + '٪ · ' + g[1] + ' / ' + g[2] + ' MiB')
            .join('، ') || 'غير متاح'}
        </span>
      </div>
    </>
  )
}
type Log = {
  level: string
  id: number
  task: string
  code: string
  trace: string
  journey: string
  at: string
  number: number
  worker: string
  attempt: number
}
export function Monitor({ logs }: { logs: boolean }) {
  const [data, set] = useState<Health>()
  const [rows, list] = useState<Log[]>([])
  const [q, search] = useState('')
  const [error, say] = useState('')
  const [rev, refresh] = useState(0)
  const [before, older] = useState(0)
  const [level, rank] = useState('')
  const param = '?level=' + level + '&term=' + encodeURIComponent(q)
  useEffect(() => {
    let active = true
    say('')
    function fail(e: unknown) {
      if (active) {
        say(message(e))
        if (!logs) set(undefined)
      }
    }
    let again: number
    const timer = setTimeout(() => {
      if (!logs)
        request<Health>('work/health')
          .then((x) => {
            if (active) {
              set(x)
              say('')
            }
          })
          .catch(fail)
          .finally(() => {
            if (active)
              again = window.setTimeout(() => refresh((v) => v + 1), 5000)
          })
      else
        request<Log[]>(
          'operations' + param + (before ? '&before=' + before : ''),
        )
          .then((x) => {
            if (active) list(x)
          })
          .catch(fail)
    }, 180)
    return () => {
      active = false
      clearTimeout(timer)
      clearTimeout(again)
    }
  }, [rev, param, before, logs])
  return (
    <section className="surface">
      <div className="tools4">
        <h2>{logs ? 'سجل التشغيل' : 'الخوادم والموارد'}</h2>
        <button
          onClick={() => {
            refresh(rev + 1)
            older(0)
          }}
        >
          <RefreshCw size={16} />
          {logs ? 'تحديث' : 'فحص الموارد'}
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      {!logs && data && (
        <>
          {data.services ? (
            <Services {...data} />
          ) : (
            <p>
              {data.application} · {data.database}
            </p>
          )}
          <h3>عمّال المعالجة</h3>
          {!data.workers.length && <p>لم يتصل عامل بعد.</p>}
          {data.workers.map((w) => (
            <article key={w.name} className="person4">
              <bdi>{w.name}</bdi>
              <span>{w.queues.map((q) => kinds[q]).join(' · ')}</span>
              <b className="tag5">
                {!w.responding ? 'انقطع النبض' : w.busy ? 'يعالج' : 'متصل'}
              </b>
              <time>
                {time(w.seen)}
                <small>
                  آخر نجاح ·{' '}
                  {w.last_success ? time(w.last_success) : 'غير متاح'}
                </small>
              </time>
            </article>
          ))}
        </>
      )}
      {logs && (
        <>
          <div className="tools4">
            <select
              aria-label="مستوى الحدث"
              value={level}
              onChange={(e) => {
                rank(e.target.value)
                older(0)
              }}
            >
              <option value="">الكل</option>
              <option value="info">معلومة</option>
              <option value="warning">تحذير</option>
              <option value="error">خطأ</option>
            </select>{' '}
            <input
              type="search"
              placeholder="بحث في سجل التشغيل"
              aria-label="بحث في سجل التشغيل"
              value={q}
              onChange={(e) => {
                search(e.target.value)
                older(0)
              }}
            />
            <button
              onClick={async () => {
                try {
                  const data = await request<Log[]>('operations/export' + param)
                  csv('operations.csv', [
                    [
                      'الوقت',
                      'الرحلة',
                      'الطلب',
                      'المحاولة',
                      'العامل',
                      'الحدث',
                      'التتبع',
                    ],
                    ...data.map((r) => [
                      r.at,
                      r.journey,
                      r.task,
                      r.attempt,
                      r.worker || '',
                      r.code,
                      r.trace,
                    ]),
                  ])
                } catch (e) {
                  say(message(e))
                }
              }}
            >
              <Download size={16} />
              تصدير سجل التشغيل
            </button>
          </div>
          <div className="scroll5" tabIndex={0}>
            <table>
              <thead>
                <tr>
                  {[
                    'الوقت',
                    'الحدث',
                    'المهمة',
                    'العامل',
                    'المحاولة',
                    'الوحدة',
                    'التتبع',
                  ].map((h) => (
                    <th key={h}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id}>
                    <td>{time(r.at)}</td>
                    <td>
                      <b>
                        {incident[r.code] || states[r.code] || 'حدث تشغيلي'}
                      </b>
                      <small>
                        {levels[r.level]} · {r.worker ? 'المعالجة' : 'التطبيق'}
                      </small>
                      <details>
                        <summary>تفاصيل</summary>
                        <bdi>{r.code}</bdi>
                        <p>
                          الرحلة · <bdi>{r.journey}</bdi>
                        </p>
                        <button
                          onClick={() =>
                            navigator.clipboard
                              .writeText(r.task)
                              .catch(() => say('تعذّر النسخ'))
                          }
                        >
                          نسخ معرّف المهمة
                        </button>
                      </details>
                    </td>
                    <td>
                      <bdi title={r.task}>{r.task.slice(0, 8)}</bdi>
                    </td>
                    <td>{r.worker || '—'}</td>
                    <td>{r.attempt}</td>
                    <td>{r.number}</td>
                    <td>{r.trace}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {rows.length === 200 && (
            <button onClick={() => older(rows.at(-1)!.id)}>دفعة أقدم</button>
          )}
        </>
      )}
    </section>
  )
}
const labels: Record<string, string> = {
  complete: 'اكتمال المهمة',
  failed: 'تعثر المهمة',
  partial: 'نتيجة جزئية',
  cancelled: 'إلغاء المهمة',
  quota: 'بلوغ 80٪ من الحصة',
  decisions: 'قرار مراجعة التصحيح',
  statements: 'صدور كشف المستحقات',
  assignments: 'إسناد مواد جديدة',
}
type Notice = {
  id: number
  task?: string
  kind: string
  attempt: number
  attempt_id?: string
  at: string
  seen: boolean
}
export function Notices({ open }: { open: (key: string) => void }) {
  const [rows, set] = useState<Notice[]>([])
  const [prefs, edit] = useState<Record<string, boolean>>({})
  const [note, tell] = useState('')
  const [budget, show] = useState<Budget>()
  async function load() {
    try {
      const [n, c, b] = await Promise.all([
        request<Notice[]>('notices'),
        request<typeof prefs>('task-config'),
        request<Budget>('budget'),
      ])
      set(n)
      edit(c)
      show(b)
    } catch (e) {
      tell(message(e))
    }
  }
  useEffect(() => {
    load()
  }, [])
  async function mark(items: Notice[], jump = false) {
    try {
      const ids = items.map((n) => n.id)
      for (let i = 0; i < ids.length; i += 500)
        await request('notices/read', { ids: ids.slice(i, i + 500) })
      set(rows.map((n) => (ids.includes(n.id) ? { ...n, seen: true } : n)))
      if (jump && items[0].task)
        open(
          items[0].task +
            '/' +
            items[0].id +
            '/' +
            (items[0].attempt_id || 'unknown'),
        )
      else if (jump) document.querySelector('#usage5')?.scrollIntoView()
    } catch (e) {
      tell(message(e))
    }
  }
  return (
    <div className="notices51">
      <section className="surface">
        <div className="tools4">
          <h2>الإشعارات</h2>
          <button onClick={() => mark(rows.filter((n) => !n.seen))}>
            تحديد الكل كمقروء
          </button>
          <button onClick={load}>تحديث</button>
        </div>
        {!rows.length && <p>لا إشعارات حاليًا</p>}
        {rows.map((n) => (
          <div className="person4" data-notice={n.id} key={n.id}>
            <button onClick={() => mark([n], true)}>
              <Bell size={16} />
              {labels[n.kind]}
              {n.task ? ' · ' + n.task.slice(0, 8) : ''}
            </button>
            <time>
              {time(n.at)}
              {n.task && (
                <small>
                  {n.attempt_id
                    ? 'المحاولة ' + n.attempt + ' · ' + n.attempt_id.slice(0, 8)
                    : 'محاولة غير محددة'}
                </small>
              )}
            </time>
            <span>{n.seen ? 'مقروء' : 'جديد'}</span>
          </div>
        ))}
      </section>
      {budget && (
        <section className="surface" id="usage5">
          <h2>استخدام التخزين</h2>
          <Usage data={budget} />
        </section>
      )}
      <section className="surface">
        <h2>
          <Activity size={18} /> تفضيلات الإشعارات
        </h2>
        <small>
          يُحفظ تفضيل القرارات والكشوف والإسناد لحين اتصال تلك المسارات.
        </small>
        {Object.keys(labels).map((k) => (
          <label className="row4" key={k}>
            <input
              type="checkbox"
              checked={!!prefs[k]}
              onChange={(e) => edit({ ...prefs, [k]: e.target.checked })}
            />
            {labels[k]}
          </label>
        ))}
        <button
          onClick={() =>
            request('task-config', prefs)
              .then(() => tell('حُفظت تفضيلات الإشعارات'))
              .catch((e) => tell(message(e)))
          }
        >
          حفظ التفضيلات
        </button>
        <p role="status">{note}</p>
      </section>
    </div>
  )
}
