import { useEffect, useState } from 'react'
import { User, request, message } from './gateway'
type Branch = { id: string; name: string; code: string }
export type Member = User & { enabled: boolean; active: boolean }
type Info = { name: string; members: Member[]; branches: Branch[] }
type Candidate = {
  old: string
  new: string
  changed: boolean
  fingerprint: string
}
export function Directory({ page, user }: { page: string; user: User }) {
  const [data, set] = useState<Info>()
  const [status, report] = useState('')
  const [busy, wait] = useState(false)
  const [edit, select] = useState<Branch>()
  const [person, choose] = useState('')
  const [provider, source] = useState('LDAP')
  const [match, show] = useState<Candidate>()
  const [term, filter] = useState('')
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
          <h2>{edit ? 'تعديل الفرع' : 'تسجيل فرع'}</h2>
          <form
            className="tools4"
            key={edit?.id || data.branches.length}
            onSubmit={(e) => {
              e.preventDefault()
              run('branches', {
                id: edit?.id,
                ...Object.fromEntries(new FormData(e.currentTarget)),
              })
            }}
          >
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
            <button disabled={busy}>حفظ الفرع</button>
            {edit && (
              <button type="button" onClick={() => select(undefined)}>
                إلغاء
              </button>
            )}
          </form>
          {data.branches.map((b) => (
            <p key={b.id}>
              <button onClick={() => select(b)}>تعديل {b.name}</button> ·{' '}
              {b.code}
            </p>
          ))}
        </>
      ) : page === 'links' ? (
        <>
          <h1>مطابقة الهويات</h1>
          <p>
            تُفحص الهوية في السجل المؤسسي والمزوّدين معًا. تتطلب الموافقة مرجع قرار
            وتنهي جلسات الموظف.
          </p>
          <label>
            الموظف
            <select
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
        </>
      ) : (
        <>
          <h1>المستخدمون</h1>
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
          <input
            placeholder="بحث في المستخدمين"
            aria-label="بحث في المستخدمين"
            onChange={(e) => filter(e.target.value)}
          />
          {data.members
            .filter((m) =>
              [m.label, m.login, m.employee].join(' ').includes(term),
            )
            .map((m) => (
              <article key={m.id} className="person4">
                <div>
                  <b>
                    {m.label} · {m.employee}
                  </b>
                  <p>
                    {m.login} · {m.active && m.enabled ? 'نشط' : 'موقوف'}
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
              </article>
            ))}
        </>
      )}
    </section>
  )
}
