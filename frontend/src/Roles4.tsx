import { useEffect, useState } from 'react'
import { request, User, message } from './gateway'
type Model = { id: string; name: string; version: string; preferred: boolean }
type Access = { scopes: string[]; models: Model[]; compare: boolean }
type Policies = {
  comparison: Record<string, Record<string, string | boolean>>
  models: Model[]
  members: (User & { enabled: boolean; scopes: string[]; models: string[] })[]
}
const labels = [
  ['review', 'مراجعة التصحيحات'],
  ['finance', 'المالية'],
  ['prepare', 'إعداد الكشوف'],
  ['approve', 'اعتماد الكشوف'],
  ['record', 'تسجيل مرجع الصرف'],
  ['technical', 'التقنية'],
]
export function Rights() {
  const [data, set] = useState<Access>()
  const [status, report] = useState('')
  useEffect(() => {
    request<Access>('capabilities')
      .then(set)
      .catch((e) => report(message(e)))
  }, [])
  return (
    <section className="surface">
      <h2>نماذجي وتفويضاتي</h2>
      {data && (
        <>
          <p>
            {data.compare
              ? 'مقارنة صفحة متاحة في المكتبة'
              : 'النموذج الافتراضي'}
          </p>
          {data.models.map((m) => (
            <p key={m.id}>
              {m.name} · {m.version} {m.preferred ? ' · افتراضي' : ''}
            </p>
          ))}
          {labels
            .filter(([s]) => data.scopes.includes(s))
            .map(([s, n]) => (
              <button
                key={s}
                onClick={() =>
                  request('delegations/' + s)
                    .then(() => report('التفويض ساري · ' + n))
                    .catch((e) => report(message(e)))
                }
              >
                تحقق من تفويض {n}
              </button>
            ))}
        </>
      )}
      <p role="status">{status}</p>
    </section>
  )
}
export function Roles({ user, employee }: { user: User; employee: string }) {
  const [data, set] = useState<Policies>()
  const [person, choose] = useState(employee)
  const [busy, wait] = useState(false)
  const [status, report] = useState('')
  function load() {
    return request<Policies>('policies').then(set)
  }
  useEffect(() => {
    load().catch((e) => report(message(e)))
  }, [])
  const member = data?.members.find((m) => m.id === person)
  return (
    <div className="surface">
      <h1>الأدوار والصلاحيات</h1>
      <p>
        يتطلب تغيير الصلاحية إعادة دخول الموظف. تقتصر التفويضات على نطاقها
        المحلي.
      </p>
      <label>
        الموظف
        <select
          value={person}
          disabled={busy}
          onChange={(e) => {
            choose(e.target.value)
            report('')
          }}
        >
          <option value="">اختر موظفًا</option>
          {data?.members
            .filter((m) => m.id !== user.id)
            .map((m) => (
              <option key={m.id} value={m.id}>
                {m.label} · {m.employee}
              </option>
            ))}
        </select>
      </label>
      {data && (
        <div className="scroll5" tabIndex={0}>
          <table>
            <caption>صلاحيات الدور والتفويض الفردي</caption>
            <thead>
              <tr>
                <th>الوصول</th>
                <th>عادي</th>
                <th>مميز</th>
                <th>مسؤول</th>
              </tr>
            </thead>
            <tbody>
              {[
                ['personal', 'مكتبتي'],
                ['models', 'النماذج'],
                ['compare', 'مقارنة صفحة'],
                ['administration', 'إدارة الجهة'],
                ...labels,
              ].map(([k, title]) => (
                <tr key={k}>
                  <th>{title}</th>
                  {['reader', 'premium', 'admin'].map((role) => (
                    <td key={role}>
                      {
                        (
                          {
                            true: 'متاح',
                            false: 'غير متاح',
                            role: 'ضمن الدور',
                            default: 'الافتراضي',
                            all: 'الكل',
                            grant: 'بحسب المنح',
                            delegation: 'بتفويض فردي',
                          } as Record<string, string>
                        )[String(data.comparison[role][k])]
                      }
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {member && (
        <form
          key={person}
          onSubmit={async (e) => {
            e.preventDefault()
            wait(true)
            const f = new FormData(e.currentTarget)
            try {
              await request('members/' + person + '/policy', {
                role: f.get('role'),
                enabled: f.has('enabled'),
                approval: f.get('approval'),
                scopes: f.getAll('scope'),
                models: f.getAll('model'),
              })
              await load()
              choose('')
              report('حُفظ القرار وأُبطلت الجلسات السابقة')
            } catch (e) {
              report(message(e))
            } finally {
              wait(false)
            }
          }}
        >
          <label>
            الدور
            <select name="role" defaultValue={member.role}>
              <option value="reader">عادي</option>
              <option value="premium">مميز</option>
              <option value="admin">مسؤول</option>
            </select>
          </label>
          <label className="row4">
            <input
              type="checkbox"
              name="enabled"
              defaultChecked={member.enabled}
            />
            الحساب مفعّل
          </label>
          <h2>التفويضات المحلية</h2>
          <p>
            كل تفويض مستقل. لا يمنح تفويض المالية بقية التفويضات، ولا ينفّذ أيّ
            منها صرفًا.
          </p>
          <div className="tools4">
            {labels.map(([s, n]) => (
              <label key={s} className="row4">
                <input
                  name="scope"
                  type="checkbox"
                  value={s}
                  defaultChecked={member.scopes.includes(s)}
                />
                {n}
              </label>
            ))}
          </div>
          <h2>نماذج إضافية للمميز</h2>
          {data?.models
            .filter((m) => !m.preferred)
            .map((m) => (
              <label key={m.id} className="row4">
                <input
                  name="model"
                  type="checkbox"
                  value={m.id}
                  defaultChecked={member.models.includes(m.id)}
                />
                {m.name}
              </label>
            ))}
          <label>
            مرجع القرار
            <input name="approval" required minLength={4} dir="ltr" />
          </label>
          <button disabled={busy} className="primary4">
            حفظ الصلاحيات
          </button>
        </form>
      )}
      <p role="status">{status}</p>
    </div>
  )
}
