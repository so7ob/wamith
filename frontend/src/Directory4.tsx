import { useEffect, useState } from 'react'
import { User, request, message } from './gateway'
type Branch = { id: string; name: string; code: string; active: boolean }
export type Member = User & { enabled: boolean; active: boolean; files: number }
type Info = {
  active: boolean
  name: string
  members: Member[]
  branches: Branch[]
}
type Candidate = {
  old: string
  new: string
  changed: boolean
  fingerprint: string
}
type Filters = { term: string; role: string; top?: number }
export function Directory({
  page,
  user,
  filters,
  filter,
  change,
}: {
  page: string
  user: User
  filters: Filters
  filter: (filters: Filters) => void
  change: (key: string, id?: string) => void
}) {
  const [state, limit] = useState('')
  function statusChange(branch: Branch | null, active: boolean) {
    if (
      window.confirm(
        (active ? 'تفعيل ' : 'إيقاف ') +
          (branch?.name || data?.name) +
          ' في الدليل فقط؟ لن يتغير وصول الموظفين أو جلساتهم أو ملفاتهم أو مهامهم.',
      )
    )
      run('directory/state', { branch: branch?.id ?? null, active })
  }
  const [data, set] = useState<Info>()
  const [status, report] = useState('')
  const [busy, wait] = useState(false)
  const [reset, clear] = useState(0)
  const [edit, select] = useState<Branch>()
  const [person, choose] = useState('')
  const [provider, source] = useState(user.provider)
  const labels = {
    linked: 'تطابق تام',
    review: 'تحتاج مراجعة',
    unlinked: 'غير مرتبط',
  }
  const [summary, summarize] = useState<{
    members: { id: string; employee: string; state: keyof typeof labels }[]
  }>()
  const [warning, warn] = useState('')
  useEffect(() => {
    if (page !== 'links') return
    let active = true
    summarize(undefined)
    warn('')
    request<NonNullable<typeof summary>>(
      'directory/summary?provider=' + provider,
    )
      .then((rows) => {
        if (active) summarize(rows)
      })
      .catch((e) => {
        if (active) warn(message(e))
      })
    return () => {
      active = false
    }
  }, [provider, page, data])
  const [match, show] = useState<Candidate>()
  const { term, role } = filters
  function resetForm() {
    select(undefined)
    clear((v) => v + 1)
    document
      .querySelector<HTMLInputElement>('.branch4 input[name=name]')
      ?.focus()
  }
  useEffect(() => {
    if (page === 'users' && data && filters.top)
      document.querySelector('.content4')?.scrollTo(0, filters.top)
  }, [!!data])
  const member = data?.members.find((m) => m.id === person)
  async function run(path = '', values?: object) {
    wait(true)
    report('')
    try {
      if (path) {
        const result = await request<Candidate>(path, values)
        if (path.endsWith('/check')) {
          show(result)
          return
        }
        report('حُفظ التغيير')
        select(undefined)
        show(undefined)
      }
      set(await request<Info>('directory'))
    } catch (e) {
      report(message(e))
      show(undefined)
    } finally {
      wait(false)
    }
  }
  useEffect(() => {
    run()
  }, [])
  return (
    <section className="surface">
      {status && <p role="status">{status}</p>}
      {!data ? (
        'جارٍ التحقق…'
      ) : page === 'entities' ? (
        <>
          <h1>الشركات والفروع</h1>
          <form
            className="tools4"
            onSubmit={(e) => {
              e.preventDefault()
              run(
                'organization',
                Object.fromEntries(new FormData(e.currentTarget)),
              )
            }}
          >
            <label>
              اسم الجهة
              <input name="name" required defaultValue={data.name} />
            </label>
            <button disabled={busy}>تعديل الجهة</button>
          </form>
          <div className="counts5">
            <span>الفروع · {data.branches.length}</span>
            <span>النشطة · {data.branches.filter((b) => b.active).length}</span>
            <span>
              الموقوفة · {data.branches.filter((b) => !b.active).length}
            </span>
          </div>
          <p className="tag5">
            حالة الجهة في الدليل · {data.active ? 'نشطة' : 'موقوفة'}
          </p>
          <button
            disabled={
              busy || (data.active && data.branches.some((x) => x.active))
            }
            onClick={() => statusChange(null, !data.active)}
          >
            {data.active ? 'إيقاف الجهة' : 'تفعيل الجهة'}
          </button>
          <p>
            أوقف الفروع النشطة قبل إيقاف الجهة. تغيير حالة الدليل لا يغيّر دخول
            الموظفين أو ملكية الملفات.
          </p>
          <div className="tools4">
            <button disabled={!data.active || busy} onClick={resetForm}>
              تسجيل فرع
            </button>
          </div>
          <h2>{edit ? 'تعديل الفرع' : 'تسجيل فرع'}</h2>
          <form
            className="tools4 branch4"
            key={edit?.id || data.branches.length + '-' + reset}
            onSubmit={(e) => {
              e.preventDefault()
              run('branches', {
                id: edit?.id,
                ...Object.fromEntries(new FormData(e.currentTarget)),
              })
            }}
          >
            <p>
              نوع السجل · فرع
              <br />
              الشركة الأم · {data.name}
            </p>
            <label>
              اسم الفرع
              <input name="name" required defaultValue={edit?.name} />
            </label>
            <label>
              الرمز
              <input
                name="code"
                dir="ltr"
                required
                pattern="[a-zA-Z0-9\-]{2,18}"
                defaultValue={edit?.code}
              />
            </label>
            <button disabled={busy || (!edit && !data.active)}>
              حفظ الفرع
            </button>
            <button type="button" disabled={busy} onClick={resetForm}>
              إلغاء
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={(e) => {
                for (const input of e.currentTarget.form!.querySelectorAll(
                  'input',
                ))
                  input.value = ''
              }}
            >
              مسح الحقول
            </button>
          </form>
          {data.branches.map((b) => (
            <p key={b.id}>
              <button onClick={() => select(b)}>تعديل {b.name}</button> ·{' '}
              {b.code} ·{' '}
              <span className="tag5">
                حالة الفرع · {b.active ? 'نشط' : 'موقوف'}
              </span>{' '}
              <button
                disabled={busy || (!b.active && !data.active)}
                onClick={() => statusChange(b, !b.active)}
              >
                {(b.active ? 'إيقاف ' : 'تفعيل ') + b.name}
              </button>
            </p>
          ))}
        </>
      ) : page === 'links' ? (
        <>
          <h1>مطابقة الهويات</h1>
          <p>
            تُفحص الهوية في السجل المؤسسي والمزوّد المختار دون ربط تلقائي. تتطلب
            الموافقة مرجع قرار وتنهي جلسات الموظف.
          </p>
          <label>
            الموظف
            <select
              disabled={busy}
              value={person}
              onChange={(e) => {
                choose(e.target.value)
                show(undefined)
              }}
            >
              <option value="">اختر موظفًا</option>
              {data.members
                .filter((m) => m.id !== user.id)
                .map((m) => (
                  <option value={m.id} key={m.id}>
                    {m.label} · {m.employee}
                  </option>
                ))}
            </select>
          </label>
          <label>
            المزوّد
            <select
              disabled={busy}
              value={provider}
              onChange={(e) => {
                source(e.target.value)
                show(undefined)
              }}
            >
              <option>LDAP</option>
              <option>Keycloak</option>
            </select>
          </label>
          {member && (
            <button
              disabled={busy}
              onClick={() => {
                choose('')
                show(undefined)
              }}
            >
              إغلاق الارتباط
            </button>
          )}
          {member && (
            <button
              disabled={busy}
              onClick={() =>
                run('members/' + person + '/check', {
                  employee: member.employee,
                  provider,
                })
              }
            >
              فحص التعارض
            </button>
          )}
          {match && member && (
            <form
              onSubmit={(e) => {
                e.preventDefault()
                run('members/' + person + '/approve', {
                  employee: member.employee,
                  provider,
                  fingerprint: match.fingerprint,
                  approval: new FormData(e.currentTarget).get('approval'),
                })
              }}
            >
              <p>
                {match.changed ? 'إعادة ربط مقترحة' : 'هوية مطابقة'} ·{' '}
                {match.old} ← {match.new}
              </p>
              <label>
                مرجع الموافقة
                <input required name="approval" dir="ltr" minLength={4} />
              </label>
              <button disabled={busy}>توثيق الموافقة والربط</button>
            </form>
          )}
          {warning && <p role="alert">{warning}</p>}
          {summary && (
            <>
              <div className="counts5">
                <button aria-pressed={!state} onClick={() => limit('')}>
                  الكل · {summary.members.length}
                </button>
                {Object.entries(labels).map(([key, label]) => (
                  <button
                    key={key}
                    aria-pressed={state === key}
                    onClick={() => {
                      limit(state === key ? '' : key)
                      choose('')
                      show(undefined)
                    }}
                  >
                    <strong>{label}</strong> ·{' '}
                    {summary.members.filter((x) => x.state === key).length}
                  </button>
                ))}
              </div>
              {summary.members
                .filter((r) => !state || r.state === state)
                .map((row) => (
                  <article className="person4" key={row.id}>
                    <span>
                      {row.employee} ·{' '}
                      {data.members.find((m) => m.id === row.id)?.label}
                    </span>
                    <b>{labels[row.state]}</b>
                    {row.id === user.id ? (
                      <span>حسابي</span>
                    ) : (
                      <button
                        disabled={busy}
                        onClick={() => {
                          choose(row.id)
                          show(undefined)
                          document.querySelector('.content4')?.scrollTo(0, 0)
                        }}
                      >
                        عرض الارتباط {row.employee}
                      </button>
                    )}
                  </article>
                ))}
            </>
          )}
        </>
      ) : (
        <>
          <div className="tools4">
            <h1>المستخدمون</h1>
            <button onClick={() => change('provider')}>معاينة المزامنة</button>
          </div>
          <form
            className="tools4"
            onSubmit={(e) => {
              e.preventDefault()
              run('enroll', {
                employee: new FormData(e.currentTarget).get('employee'),
                provider: user.provider,
              })
            }}
          >
            <input
              name="employee"
              required
              placeholder="الرقم الوظيفي"
              aria-label="الرقم الوظيفي"
            />
            <button disabled={busy}>تهيئة من السجل المؤسسي</button>
          </form>
          <div className="tools4">
            <input
              placeholder="بحث في المستخدمين"
              value={term}
              aria-label="بحث في المستخدمين"
              onChange={(e) => filter({ term: e.target.value, role })}
            />
            <select
              aria-label="تصفية حسب الدور"
              value={role}
              onChange={(e) => filter({ term, role: e.target.value })}
            >
              <option value="">الكل</option>
              <option value="reader">مستخدم عادي</option>
              <option value="premium">مستخدم مميز</option>
              <option value="admin">مسؤول النظام</option>
            </select>
          </div>
          <div className="members5">
            <div className="columns5">
              <span>الموظف والحالة</span>
              <span>الفرع</span>
              <span>الدور</span>
              <span>الملفات</span>
              <span>الإجراء</span>
            </div>
            {data.members
              .filter(
                (m) =>
                  (!role || m.role === role) &&
                  [m.label, m.login, m.employee]
                    .join(' ')
                    .toLowerCase()
                    .includes(term.trim().toLowerCase()),
              )
              .map((m) => (
                <article key={m.id} className="person4">
                  <div>
                    <b>
                      {m.label} · {m.employee}
                    </b>
                    <p>
                      {m.login} ·{' '}
                      <span className="tag5">
                        {m.active && m.enabled ? 'نشط' : 'موقوف'}
                      </span>
                    </p>
                  </div>
                  <label>
                    الفرع
                    <select
                      disabled={busy}
                      value={m.branch || ''}
                      onChange={(e) =>
                        run('members/' + m.id + '/branch', {
                          branch: e.target.value,
                        })
                      }
                    >
                      <option disabled value="">
                        اختر الفرع
                      </option>
                      {data.branches.map((b) => (
                        <option key={b.id} value={b.id}>
                          {b.name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <span>
                    {
                      { reader: 'عادي', premium: 'مميز', admin: 'مسؤول' }[
                        m.role
                      ]
                    }
                  </span>
                  <span data-count={m.files}>{m.files} ملف</span>
                  <div className="tools4">
                    <button
                      aria-label={'حصة ' + m.employee}
                      onClick={() => {
                        filter({
                          ...filters,
                          top: document.querySelector('.content4')?.scrollTop,
                        })
                        change('limits', m.id)
                      }}
                    >
                      الحصة
                    </button>
                    {m.id !== user.id ? (
                      <button
                        aria-label={'صلاحيات ' + m.employee}
                        onClick={() => {
                          filter({
                            ...filters,
                            top: document.querySelector('.content4')?.scrollTop,
                          })
                          change('roles', m.id)
                        }}
                      >
                        الصلاحيات
                      </button>
                    ) : (
                      <span>حسابي</span>
                    )}
                  </div>
                </article>
              ))}
          </div>
        </>
      )}
    </section>
  )
}
