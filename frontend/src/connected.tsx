import { Jobs, management, type Memory } from './Jobs5'
import { Profile, defaults, useEdges, Display } from './Profile5'
import { Audit } from './Audit4'
import { Library, type Guard } from './Library4'
import { Rights, Roles } from './Roles4'
import { Directory } from './Directory4'
import { useState, useRef, useEffect } from 'react'
import { createRoot } from 'react-dom/client'
import {
  UsersRound,
  ListChecks,
  Bell,
  Layers,
  Building2,
  LibraryBig,
  FileSearch,
  ChartNoAxesCombined,
  Network,
  Link2,
  ContactRound,
  ArrowRight,
  type LucideIcon,
  Moon,
  Sun,
  ShieldCheck,
  LogOut,
  UserRound,
  KeyRound,
  BookOpenCheck,
} from 'lucide-react'
import { request, User, message, Failure } from './gateway'
import './style.css'
import './connected.css'

function Provider({ user, review }: { user: User; review: () => void }) {
  const [target, set] = useState(user.provider)
  const dialog = useRef<HTMLDialogElement>(null)
  type Settings = {
    LDAP: {
      address: string
      configured: boolean
      base?: string
      identifier: string
      verify: boolean
    }
    Keycloak: {
      issuer: string
      configured: boolean
      client: string
      pkce: string
    }
  }
  const [settings, configure] = useState<Settings>()
  const mode = target.split('-')[0] === 'LDAP' ? 'LDAP' : 'Keycloak'
  useEffect(() => {
    request<Settings>('provider/settings')
      .then(configure)
      .catch((e) => report(message(e)))
  }, [])
  const [status, report] = useState('')
  const [preview, show] = useState<{
    ticket: string
    issuer: string
    total: number
    active: number
  }>()
  const [busy, wait] = useState(false)
  async function run(action: string) {
    wait(true)
    report('جارٍ التحقق…')
    const provider = target.split('-')[0]
    try {
      if (action === 'check') {
        show(undefined)
        show(
          await request('provider/check', {
            provider,
            broken: target.includes('-'),
          }),
        )
        report('نجح الاتصال')
      } else {
        const result = await request<{ changed: boolean }>(
          'provider/' + action,
          action === 'sync' ? {} : { provider, ticket: preview?.ticket },
        )
        if (result.changed) window.location.replace('/')
        show(undefined)
        report('تمت المزامنة')
      }
    } catch (e) {
      show(undefined)
      report(message(e))
    } finally {
      wait(false)
    }
  }
  return (
    <div className="surface">
      <h2>الدليل والمصادقة</h2>
      <p>
        المزوّد الساري للجهة <b dir="ltr">{user.provider}</b>
      </p>
      <label>
        ملف الاتصال
        <select
          disabled={busy}
          value={target}
          onChange={(e) => {
            set(e.target.value)
            show(undefined)
            report('')
          }}
        >
          {['LDAP', 'Keycloak'].flatMap((x) => [
            <option key={x}>{x}</option>,
            <option key={x + '-off'} value={x + '-off'}>
              {x} · معطّل للاختبار
            </option>,
          ])}
        </select>
      </label>
      {settings && (
        <section>
          <h3>
            إعدادات الاتصال · {settings[mode].configured ? 'مهيأ' : 'غير مهيأ'}
          </h3>
          <p className="protected5">
            مصدر القيم ملف الاتصال المحمي في الخادم. يديره مسؤول التهيئة خارج
            المتصفح. اختر الملف ثم افحصه قبل التفعيل. التحقق الأمني إلزامي.
          </p>
          <dl className="settings4">
            {(mode === 'LDAP'
              ? [
                  ['عنوان الدليل', settings.LDAP.address],
                  ['نطاق البحث', settings.LDAP.base ?? 'غير متاح'],
                  ['سمة المعرّف الثابت', settings.LDAP.identifier],
                  [
                    'التحقق من الشهادة',
                    settings.LDAP.verify ? 'إلزامي' : 'خطأ',
                  ],
                ]
              : [
                  ['المُصدر', settings.Keycloak.issuer],
                  ['معرّف التطبيق', settings.Keycloak.client],
                  ['التحقق باستخدام PKCE', settings.Keycloak.pkce],
                ]
            ).map(([label, value]) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>
                  <bdi>{value}</bdi>
                </dd>
              </div>
            ))}
          </dl>
          <button type="button" onClick={() => dialog.current?.showModal()}>
            معاينة صفحة الدخول
          </button>
          <dialog
            ref={dialog}
            className="surface preview4"
            aria-label="معاينة صفحة الدخول"
          >
            <button onClick={() => dialog.current?.close()}>
              إغلاق المعاينة
            </button>
            <Signin mode={mode} preview />
          </dialog>
        </section>
      )}
      <div className="tools4">
        <button disabled={busy} onClick={() => run('check')}>
          فحص الاتصال والمعاينة
        </button>
        <button disabled={busy} onClick={() => run('sync')}>
          مزامنة الحالة
        </button>
        <button disabled={busy} onClick={review}>
          مراجعة المطابقة
        </button>
      </div>
      <p role="status">{status}</p>
      {preview && (
        <section>
          <bdi>{preview.issuer}</bdi>
          <p>
            {preview.active} نشط من {preview.total}. عند تغيير المزوّد تنتهي
            الجلسات الحالية لكل الجهة.
          </p>
          <button
            className="primary4"
            disabled={busy}
            onClick={() => run('activate')}
          >
            تفعيل للجهة
          </button>
        </section>
      )}
    </div>
  )
}

function Signin({
  mode,
  preview = false,
}: {
  mode: string
  preview?: boolean
}) {
  const [error, set] = useState(
    location.hash.startsWith('#denied/')
      ? 'تعذّر الوصول · رقم التتبع ' + location.hash.slice(8)
      : '',
  )
  const [busy, wait] = useState(false)
  return (
    <div className="entry4">
      <form
        className="surface"
        onSubmit={async (e) => {
          e.preventDefault()
          if (busy || preview) return
          wait(true)
          set('')
          const f = e.currentTarget
          try {
            if (mode === 'LDAP') {
              const body = Object.fromEntries(new FormData(f))
              f.reset()
              await request('ldap', body)
              directoryChange.postMessage('login')
              location.replace('/')
            } else
              location.assign(
                (await request<{ location: string }>('oidc', {})).location,
              )
          } catch (e) {
            wait(false)
            set(message(e))
          }
        }}
      >
        <span className="brand">وميض</span>
        <h1>{mode === 'LDAP' ? 'تسجيل الدخول' : 'الدخول الموحّد'}</h1>
        <p>استخدم حساب الجهة للوصول إلى مساحة العمل.</p>
        {mode === 'LDAP' && (
          <>
            <label>
              اسم الدخول
              <input
                disabled={preview}
                name="login"
                autoComplete="username"
                dir="ltr"
                required
              />
            </label>
            <label>
              كلمة المرور
              <input
                disabled={preview}
                name="password"
                type="password"
                autoComplete={preview ? 'off' : 'current-password'}
                required
              />
            </label>
          </>
        )}
        <button className="primary4" disabled={busy || preview}>
          <KeyRound size={18} />
          {busy
            ? 'جارٍ التحقق…'
            : mode === 'LDAP'
              ? 'دخول'
              : 'المتابعة إلى الدخول الموحّد'}
        </button>
        {error && <p role="alert">{error}</p>}
        <details>
          <summary>مساعدة الدخول</summary>
          {mode === 'Keycloak' && (
            <p>
              الخروج ينهي جلسة وميض. لاستخدام حساب آخر اختر تغيير الحساب في صفحة
              المزوّد.
            </p>
          )}
          <p>
            تواصل مع مسؤول الدليل في جهتك واذكر رقم التتبع دون إرسال كلمة
            المرور.
          </p>
        </details>
      </form>
      <div className="splash4">
        <BookOpenCheck size={76} strokeWidth={1.3} />
        <h2>مساحة عمل وميض</h2>
        <p>القراءة والمراجعة وحفظ النسخ</p>
      </div>
    </div>
  )
}

const sections: [string, string, LucideIcon][] = [
  ['users', 'المستخدمون', ContactRound],
  ['entities', 'الشركات والفروع', Building2],
  ['roles', 'الأدوار والصلاحيات', ShieldCheck],
  ['links', 'مطابقة الهويات', Link2],
  ['provider', 'الدليل والمصادقة', Network],
]
const menu: [string, string, LucideIcon][] = [
  ['account', 'الملف الشخصي', UserRound],
  ['books', 'مكتبتي', LibraryBig],
  ['jobs', 'مهامي', ListChecks],
  ['notices', 'الإشعارات', Bell],
  ['center', 'مركز المهام', Layers],
  ['inspect', 'اطلاع الإدارة', FileSearch],
  ['users', 'المستخدمون والجهات', UsersRound],
  ['audit', 'التقارير والتدقيق', ChartNoAxesCombined],
]
function Workspace({
  user,
  dark,
  apply,
}: {
  user: User
  dark: boolean
  apply: (x: Display) => void
}) {
  const display = user.display || defaults
  const guard: Guard = useRef()
  function navigate(next: () => void) {
    if (guard.current) guard.current(next)
    else next()
  }
  const target =
    /^#jobs\/([a-f0-9-]{36}(?:\/[0-9]+\/(?:[a-f0-9-]{36}|unknown))?)$/.exec(
      location.hash,
    )
  const direct = location.hash.slice(1)
  const linked = [
    'jobs',
    'notices',
    ...(user.role === 'admin' ? management : []),
  ]
  const [page, go] = useState(
    linked.includes(direct)
      ? direct
      : target
        ? 'jobs'
        : location.hash.startsWith('#book/')
          ? 'books'
          : 'account',
  )
  useEdges(page)
  const [filters, filter] = useState<{
    term: string
    role: string
    top?: number
  }>({ term: '', role: '' })
  const [employee, select] = useState(target?.[1] || '')
  const admin = user.role === 'admin'
  const inPeople = admin && sections.some(([k]) => k === page)
  const memory: Memory = useRef({})
  const [fromTask, returnTo] = useState(false)
  const group = inPeople ? 'users' : management.includes(page) ? 'center' : page
  function change(key: string, member = '') {
    navigate(() => {
      history.replaceState(
        null,
        '',
        key === 'books' && member
          ? '/#book/' + encodeURIComponent(member)
          : key === 'jobs' && member
            ? '/#jobs/' + member
            : linked.includes(key)
              ? '/#' + key
              : '/',
      )
      returnTo(page === 'jobs' && key === 'books' && !!member)
      select(member)
      go(key)
    })
  }
  useEffect(() => {
    for (const name of ['.rail4', '.sub4']) {
      document
        .querySelector(name + ' [aria-current]')
        ?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
    }
  }, [page])
  const [error, report] = useState('')
  return (
    <div
      className="workspace4"
      style={
        {
          '--rail5': display.rail + 'px',
          '--font5': display.font + 'px',
          '--leading5': display.leading,
        } as React.CSSProperties
      }
    >
      <nav className="rail4" aria-label="أقسام وميض">
        <span className="brand">وميض</span>
        {menu
          .filter(
            ([key]) =>
              admin || ['account', 'books', 'jobs', 'notices'].includes(key),
          )
          .map(([k, n, Icon]) => (
            <button
              key={k}
              aria-current={group === k ? 'page' : undefined}
              onClick={() => change(k)}
            >
              <Icon size={18} />
              {n}
            </button>
          ))}
      </nav>
      <div className="bar4">
        <b>{user.label}</b>
        <button
          onClick={() =>
            navigate(async () => {
              try {
                await request('logout', {})
                directoryChange.postMessage('logout')
                document.getElementById('root')?.replaceChildren()
                location.replace('/')
              } catch (e) {
                report(message(e))
              }
            })
          }
        >
          <LogOut size={16} />
          خروج
        </button>
      </div>
      <main className="content4" key={page} tabIndex={0}>
        {inPeople && (
          <section className="people4">
            <h2>المستخدمون والجهات</h2>
            <nav className="sub4" aria-label="إدارة المستخدمين والجهات">
              {sections.map(([k, n, Icon]) => (
                <button
                  key={k}
                  aria-current={page === k ? 'page' : undefined}
                  onClick={() => change(k)}
                >
                  <Icon size={17} />
                  {n}
                </button>
              ))}
            </nav>
            {page !== 'users' && (
              <button onClick={() => change('users')}>
                <ArrowRight size={16} />
                العودة إلى المستخدمين
              </button>
            )}
          </section>
        )}
        {admin && page === 'audit' && (
          <h2 className="people4">التقارير والتدقيق</h2>
        )}
        {error && <p role="alert">{error}</p>}
        {page === 'account' && (
          <Profile user={user} dark={dark} apply={apply} />
        )}
        {['users', 'entities', 'links'].includes(page) && (
          <Directory
            key={page}
            page={page}
            user={user}
            filters={filters}
            filter={filter}
            change={change}
          />
        )}
        {(['notices', 'jobs'].includes(page) ||
          (admin && management.includes(page))) && (
          <Jobs
            page={page}
            user={user}
            employee={employee}
            change={change}
            memory={memory}
          />
        )}
        {page === 'books' && fromTask && (
          <button onClick={() => change('jobs')}>العودة إلى مهامي</button>
        )}
        {page === 'books' && <Library guard={guard} user={user} />}
        {page === 'inspect' && <Library guard={guard} user={user} inspect />}
        {page === 'audit' && <Audit />}
        {page === 'roles' && <Roles user={user} employee={employee} />}
        {page === 'account' && <Rights />}
        {page === 'provider' && (
          <Provider user={user} review={() => change('links')} />
        )}
      </main>
    </div>
  )
}

const directoryChange = new BroadcastChannel('wamith-session')
directoryChange.onmessage = () => {
  document.getElementById('root')?.replaceChildren()
  location.replace('/')
}
function Connected() {
  const [dark, toggle] = useState(false)
  const [mode, set] = useState('')
  const [user, enter] = useState<User>()
  const [error, report] = useState('')
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? 'dark' : 'light'
  }, [dark])
  useEffect(() => {
    async function boot() {
      try {
        const current = await request<User>('me')
        toggle(current.display?.dark || false)
        enter(current)
      } catch (e) {
        try {
          if (!(e instanceof Failure) || e.status !== 401) throw e
          set((await request<{ provider: string }>('mode')).provider)
        } catch (e) {
          report(message(e))
        }
      }
    }
    boot()
  }, [])
  useEffect(() => {
    if (!user) return
    async function refresh() {
      try {
        const u = await request<User>('me')
        if (JSON.stringify(user) === JSON.stringify(u)) return
        if (
          u.id === user?.id &&
          u.role === user.role &&
          u.org === user.org &&
          u.provider === user.provider
        ) {
          enter(u)
          return
        }
      } catch (e) {
        // A transport outage is not proof of a session change.
        if (!(e instanceof Failure) || ![401, 403].includes(e.status)) return
      }
      document.getElementById('root')?.replaceChildren()
      location.replace('/')
    }
    const t = setInterval(refresh, 15000)
    window.addEventListener('focus', refresh)
    return () => {
      clearInterval(t)
      window.removeEventListener('focus', refresh)
    }
  }, [user])
  return (
    <div className="connected">
      <button
        className="theme4"
        aria-label="تبديل المظهر"
        onClick={() => toggle(!dark)}
      >
        {dark ? <Sun size={18} /> : <Moon size={18} />}
      </button>
      {user ? (
        <Workspace
          user={user}
          dark={dark}
          apply={(display) => {
            enter({ ...user, display })
            toggle(display.dark)
          }}
        />
      ) : mode ? (
        <Signin mode={mode} />
      ) : (
        <div className="surface" role="status">
          {error || 'جارٍ الاتصال…'}
          {error && (
            <button onClick={() => location.reload()}>إعادة المحاولة</button>
          )}
        </div>
      )}
    </div>
  )
}
window.addEventListener('pagehide', () => {
  document.getElementById('root')?.replaceChildren()
})
window.addEventListener('pageshow', (e) => {
  if (e.persisted) location.reload()
})
createRoot(document.getElementById('root')!).render(<Connected />)
