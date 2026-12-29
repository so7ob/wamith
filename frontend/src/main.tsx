import './style.css'
import { createRoot } from 'react-dom/client'
import {
  useState,
  useEffect,
  useRef,
  useLayoutEffect,
  type CSSProperties,
} from 'react'
import {
  House,
  LibraryBig,
  ListChecks,
  BookOpenCheck,
  Wallet,
  GitCompareArrows,
  Plus,
  CircleHelp,
  Settings,
  LayoutDashboard,
  Users,
  ClipboardCheck,
  Coins,
  Landmark,
  Database,
  BrainCircuit,
  Boxes,
  Cable,
  Server,
  ChartColumn,
  Search,
  Bell,
  Moon,
  Sun,
  Menu,
  PanelRight,
  ChevronsUpDown,
  HardDrive,
  type LucideIcon,
} from 'lucide-react'
import { account, read, write, keyFor, roles, selectDoc } from './data'
import { route, resolve, allowed } from './routes'
import {
  Icon,
  Brand,
  Modal,
  Entry,
  Progress,
  Context,
  useApp,
  useWidth,
  type Session,
} from './ui'
import { Pages, LibraryActions } from './pages'
import { Editor } from './editor'
import { Scenarios } from './samples'
const Gallery: typeof import('./review').Gallery | null = REVIEW
  ? require('./review').Gallery
  : null
const Review: typeof import('./review').Review | null = REVIEW
  ? require('./review').Review
  : null
const icons: Record<string, LucideIcon> = {
  home: House,
  library: LibraryBig,
  jobs: ListChecks,
  compare: GitCompareArrows,
  contrib: BookOpenCheck,
  points: Wallet,
  help: CircleHelp,
  profile: Settings,
  admin: LayoutDashboard,
  users: Users,
  allDocs: LibraryBig,
  queue: ListChecks,
  supportAdmin: CircleHelp,
  projects: BookOpenCheck,
  qualityCenter: ClipboardCheck,
  rules: Coins,
  finance: Landmark,
  datasets: Database,
  lab: BrainCircuit,
  models: Boxes,
  integrations: Cable,
  servers: Server,
  settings: Settings,
  reports: ChartColumn,
}
const adminMenu = [
  ['الإدارة العامة', 'admin', 'users', 'allDocs', 'queue', 'supportAdmin'],
  ['المراجعة والمكافآت', 'projects', 'qualityCenter', 'rules', 'finance'],
  ['الذكاء الاصطناعي', 'datasets', 'lab', 'models'],
  ['النظام والتشغيل', 'integrations', 'servers', 'settings', 'reports'],
]
function Sidebar({ mobile }: { mobile: boolean }) {
  const { a, r, go } = useApp(),
    admin = r.role_in_v41 === 2,
    mini = a.prefs.collapsed && !mobile
  const [fold, setFold] = useState<string[]>([])
  const groups = admin
    ? adminMenu
    : [
        [
          'مساحة العمل',
          'home',
          'library',
          'jobs',
          ...(a.role ? ['compare'] : []),
        ],
        ['المشاركة والمكافآت', 'contrib', 'points'],
      ]
  function item(k: string) {
    const I = icons[k],
      title = k === 'profile' ? 'التفضيلات' : route(k)!.group_title
    return (
      <button
        className="nav"
        key={k}
        data-nav={k}
        aria-current={
          r.group === k || (k === 'library' && r.group === 'editor')
            ? 'page'
            : undefined
        }
        aria-label={title}
        title={title}
        onClick={() => go(k === 'profile' ? 'preferences' : k)}
      >
        <I size={19} />
        {!mini && (
          <>
            <span className="grow">{title}</span>
            {k === 'jobs' && <b className="bubble">4</b>}
          </>
        )}
      </button>
    )
  }
  useLayoutEffect(() => {
    document
      .querySelector('.side .nav[aria-current]')
      ?.scrollIntoView({ block: 'nearest' })
  }, [r.group, mobile])
  return (
    <aside
      className={
        'side ' + (mini ? 'mini ' : '') + (a.prefs.dense ? 'dense' : '')
      }
    >
      <button className="logo" onClick={() => go(admin ? 'admin' : 'home')}>
        <Brand small={mini} />
      </button>
      {a.role === 2 && (
        <button
          className="soft"
          aria-label="تبديل المساحة"
          onClick={() => go(admin ? 'home' : 'admin')}
        >
          <ChevronsUpDown />
          {!mini && (admin ? 'المساحة الشخصية' : 'لوحة الإدارة')}
        </button>
      )}
      {!admin && (
        <button
          className="primary create"
          aria-label="تحويل جديد"
          onClick={() => go('upload')}
        >
          <Plus />
          {!mini && 'تحويل جديد'}
        </button>
      )}
      <nav>
        {groups.map(([title, ...keys]) => (
          <section key={title}>
            {!mini &&
              (admin ? (
                <button
                  className="navhead"
                  aria-expanded={!fold.includes(title)}
                  onClick={() =>
                    setFold(
                      fold.includes(title)
                        ? fold.filter((x) => x !== title)
                        : [...fold, title],
                    )
                  }
                >
                  {title}
                  <ChevronsUpDown size={14} />
                </button>
              ) : (
                <h3 className="navhead">{title}</h3>
              ))}
            {(mini || !fold.includes(title)) && keys.map(item)}
          </section>
        ))}
      </nav>
      {!mini && !admin && (
        <div className="storage">
          <div className="between">
            <HardDrive />
            مساحة التخزين <b>32%</b>
          </div>
          <Progress n={32} />
          3.2 من 10 غيغابايت مستخدمة
        </div>
      )}
      {item('help')}
      {item('profile')}
      <button className="account" onClick={() => go('profile')}>
        <span className="avatar">و{a.role + 1}</span>
        {!mini && (
          <span>
            حساب تجريبي<small>{roles[a.role]}</small>
          </span>
        )}
      </button>
    </aside>
  )
}
function SearchPanel({ close }: { close: () => void }) {
  const { a, set, go } = useApp(),
    [q, change] = useState('')
  return (
    <Modal title="البحث في وميض" close={close}>
      <input
        type="search"
        aria-label="عبارة البحث"
        value={q}
        onChange={(e) => change(e.target.value)}
      />
      {allowed(a.role, REVIEW)
        .filter((x) => x.title.includes(q))
        .map((x) => (
          <Entry
            key={x.id}
            name={x.title}
            hint={x.group_title}
            action={() => go(x.key)}
          />
        ))}
      {a.files
        .filter((f) => f.title.includes(q))
        .map((f) => (
          <Entry
            key={f.id}
            name={f.title}
            action={() => {
              set({ ...selectDoc(a, f.id), origin: 'library' })
              go(f.kind === 'DOCX' ? 'result' : 'editor')
            }}
          />
        ))}
    </Modal>
  )
}
export function Tabs() {
  const { a, r, go } = useApp()
  const tabs = allowed(a.role, REVIEW).filter(
    (x) => x.group === r.group && x.is_tab,
  )
  useLayoutEffect(() => {
    document
      .querySelector('.tabs [aria-current]')
      ?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }, [r.selected_tab])
  return tabs.length > 1 ? (
    <nav className="tabs">
      {tabs.map((t) => (
        <button
          data-tab={t.key}
          key={t.id}
          aria-current={r.selected_tab === t.key ? 'page' : undefined}
          onClick={() => go(t.key)}
        >
          {t.tab_title}
        </button>
      ))}
    </nav>
  ) : null
}
function Shell() {
  const { a, r, go, pref } = useApp(),
    narrow = useWidth() <= 1020
  const [panel, show] = useState('')
  useEffect(() => {
    show('')
  }, [r.key, a.role, narrow])
  useEffect(() => {
    const open = (e: KeyboardEvent) => {
      if (
        (e.ctrlKey || e.metaKey) &&
        e.code === 'KeyK' &&
        !document.querySelector('dialog')
      ) {
        e.preventDefault()
        show('search')
      }
    }
    window.addEventListener('keydown', open)
    return () => window.removeEventListener('keydown', open)
  }, [])
  const body = useRef<HTMLElement>(null)
  useLayoutEffect(() => {
    if (body.current)
      body.current.scrollTop =
        r.group === 'library' && (r.is_tab || r.key === 'tiles') ? a.list.y : 0
  }, [r.key, a.role])
  return (
    <div
      id="shell"
      data-page={r.key}
      style={
        {
          '--side': (a.prefs.collapsed ? 72 : a.prefs.width) + 'px',
        } as CSSProperties
      }
    >
      {!narrow && <Sidebar mobile={false} />}
      <div className="desk">
        <header className="top">
          <Icon
            icon={narrow ? Menu : PanelRight}
            label={narrow ? 'القائمة' : 'طي القائمة'}
            onClick={() =>
              narrow ? show('menu') : pref({ collapsed: !a.prefs.collapsed })
            }
          />
          <button
            className="quick"
            aria-label="البحث في وميض"
            onClick={() => show('search')}
          >
            <Search />
            <span>ابحث في وميض</span>
            <kbd>Ctrl K</kbd>
          </button>
          <small className="demo">بيانات تجريبية</small>
          <span className="grow" />
          {Review && <Review />}
          <Icon
            icon={a.prefs.dark ? Sun : Moon}
            label="تبديل المظهر"
            onClick={() => pref({ dark: !a.prefs.dark })}
          />
          <Icon icon={Bell} label="الإشعارات" onClick={() => go('alerts')} />
        </header>
        {r.group === 'editor' ? (
          <Editor key={a.role + '-' + a.book.id} />
        ) : (
          <>
            <div className="head">
              <div className="between title">
                <h1>{r.group_title}</h1>
                {r.group === 'library' ? (
                  <LibraryActions />
                ) : r.key === 'home' ? (
                  <small>الثلاثاء، 29 ديسمبر 2026</small>
                ) : (
                  <span className="stage">عينة · {r.id}</span>
                )}
              </div>
              <Tabs />
            </div>
            <main ref={body} tabIndex={0}>
              {r.key === 'designKit' && Gallery ? (
                <>
                  <Gallery />
                  <Scenarios key={'sample' + a.role + r.key} />
                </>
              ) : (
                <>
                  <Pages key={a.role + '-' + r.key} />
                  {r.role_in_v41 !== 2 && (
                    <Scenarios key={'sample' + a.role + r.key} />
                  )}
                </>
              )}
            </main>
          </>
        )}
        {narrow && (
          <nav className="bottom">
            {['home', 'library', 'upload', 'jobs'].map((k, i) => {
              const I = icons[k] || Plus
              return (
                <button
                  key={k}
                  aria-current={r.group === k ? 'page' : undefined}
                  onClick={() => go(k)}
                >
                  <I />
                  {['الرئيسية', 'تحويلاتي', 'تحويل', 'المهام'][i]}
                </button>
              )
            })}
            <button onClick={() => show('menu')}>
              <Menu />
              المزيد
            </button>
          </nav>
        )}
      </div>
      {panel === 'menu' && (
        <Modal side title="القائمة" close={() => show('')}>
          <div
            onClick={(e) => {
              if ((e.target as Element).closest('button:not(.navhead)'))
                show('')
            }}
          >
            <Sidebar mobile />
          </div>
        </Modal>
      )}
      {panel === 'search' && <SearchPanel close={() => show('')} />}
    </div>
  )
}
function App() {
  const load = (n: number) => read(keyFor(n, REVIEW), account(n))
  const [a, update] = useState(() =>
    load(REVIEW ? Number(sessionStorage.getItem('demoRole')) || 0 : 0),
  )
  const [hash, change] = useState(location.hash),
    [message, notify] = useState('')
  const r = resolve(hash.slice(1).split('?')[0], a.role, REVIEW)
  useLayoutEffect(() => {
    document.documentElement.dataset.theme = a.prefs.dark ? 'dark' : 'light'
    document.title = r.title + ' · وميض'
    if (!write(keyFor(a.role, REVIEW), a))
      notify('تعذر الحفظ المحلي. تحقق من سعة المتصفح.')
  }, [a, r])
  useEffect(() => {
    const handler = () => change(location.hash)
    window.addEventListener('hashchange', handler)
    return () => window.removeEventListener('hashchange', handler)
  }, [])
  useEffect(() => {
    if (message) {
      const t = setTimeout(() => notify(''), 3500)
      return () => clearTimeout(t)
    }
  }, [message])
  const go = (key: string) => {
    location.hash = key
    change('#' + key)
  }
  const session: Session = {
    a,
    r,
    notify,
    go,
    persist: (d) => {
      const next = { ...a, ...d }
      if (!write(keyFor(a.role, REVIEW), next)) {
        notify('تعذر الحفظ المحلي. بقيت المسودة دون استبدال.')
        return false
      }
      update(next)
      return true
    },
    set: (d) => update((old) => ({ ...old, ...d })),
    pref: (d) => update((old) => ({ ...old, prefs: { ...old.prefs, ...d } })),
    reset: () => {
      update(account(a.role))
      notify('استُعيدت افتراضيات هذا الحساب')
    },
    switchTo: (n, key) => {
      if (!REVIEW) return
      sessionStorage.setItem('demoRole', String(n))
      update(load(n))
      go(key || (n === 2 ? 'admin' : 'home'))
    },
  }
  return (
    <Context.Provider value={session}>
      <Shell />
      {message && (
        <div className="toast" role="status">
          {message}
        </div>
      )}
    </Context.Provider>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
