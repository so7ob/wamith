import { useEffect, useState, useRef } from 'react'
import { request, message } from './gateway'
type Event = {
  id: number
  at: string
  actor_name?: string
  actor: string | null
  action: string
  reference: string
  result: string
  reason: string
  trace: string
}
function label(key: string) {
  const actions: Record<string, string> = {
    'personal.list': 'عرض مكتبتي',
    'organization.list': 'اطلاع الإدارة',
    display: 'تفضيلات الحساب',
    'audit.read': 'قراءة سجل التدقيق',
    'audit.export': 'تصدير السجل',
    login: 'تسجيل الدخول',
    logout: 'تسجيل الخروج',
    ldap: 'دخول الدليل',
    oidc: 'الدخول الموحّد',
    me: 'طلب الحساب',
    sync: 'مزامنة الدليل',
    switch: 'تغيير المزوّد',
    policy: 'تعديل الصلاحيات',
    policies: 'عرض الصلاحيات',
    preview: 'فحص الاتصال',
    'version.add': 'حفظ نسخة',
    'document.read': 'فتح مستند',
    'page.read': 'فتح صفحة',
    'identity.approve': 'اعتماد الربط',
    'identity.check': 'فحص الربط',
    'identity.summary': 'عرض المطابقة',
    'directory.read': 'عرض الدليل',
    'page.compare': 'مقارنة صفحة',
    export: 'تصدير نسخة',
    restore: 'استعادة ملف',
    trash: 'نقل للمحذوفات',
    bootstrap: 'تهيئة الجهة',
    reject: 'رفض الطلب',
    check: 'فحص الربط',
    save: 'حفظ نسخة',
    compare: 'مقارنة',
    'lab.history': 'حدث اختباري مؤرشف',
    'lab.fill': 'اختبار التصفح',
    'branch.add': 'تسجيل فرع',
    'branch.assign': 'إسناد فرع',
    'branch.edit': 'تعديل فرع',
    'branch.activate': 'تفعيل فرع',
    'branch.deactivate': 'إيقاف فرع',
    'provider.settings': 'إعدادات الاتصال',
    workspace: 'فحص تفويض',
    provision: 'تهيئة موظف',
    'organization.edit': 'تعديل الجهة',
    'organization.activate': 'تفعيل الجهة',
    'organization.deactivate': 'إيقاف الجهة',
    'original.read': 'تنزيل الأصل',
    'image.read': 'عرض الصورة',
    'thumbnail.read': 'عرض المصغرة',
    'results.read': 'قراءة النتائج',
    'related.read': 'المرفقات والمهام',
    'attachment.read': 'تنزيل المرفق',
    'grant.scopes': 'منح التفويض',
    'grant.models': 'إتاحة نموذج',
    'revoke.scopes': 'سحب التفويض',
    'revoke.models': 'سحب النموذج',
  }
  return (
    actions[key] || (key.startsWith('task.') ? 'إجراء على المهام' : 'طلب خدمة')
  )
}
export function Audit() {
  const [items, set] = useState<Event[]>([])
  const [filter, search] = useState('')
  const [status, report] = useState('')
  const generation = useRef(0)
  const [busy, wait] = useState(false)
  const [more, show] = useState(false)
  const [outcome, setOutcome] = useState('')
  const path = '?outcome=' + outcome + '&q=' + encodeURIComponent(filter.trim())
  async function load(append = false) {
    const ticket = ++generation.current
    wait(true)
    report('')
    const cursor =
      append && items.length ? '&before=' + items[items.length - 1].id : ''
    try {
      const rows = await request<Event[]>('audit' + path + cursor)
      if (ticket !== generation.current) return
      set((previous) => (append ? [...previous, ...rows] : rows))
      show(rows.length === 300)
    } catch (e) {
      if (ticket === generation.current) report(message(e))
    } finally {
      if (ticket === generation.current) wait(false)
    }
  }
  useEffect(() => {
    const timer = setTimeout(() => load(), 200)
    return () => clearTimeout(timer)
  }, [filter, outcome])
  return (
    <section className="surface">
      <h1>سجل التدقيق</h1>
      <p>البحث في كل أحداث الجهة · ٣٠٠ حدث في الدفعة · بتوقيت المتصفح</p>
      <div className="tools4">
        <input
          type="search"
          placeholder="رقم التتبع أو الإجراء"
          aria-label="بحث في التدقيق"
          value={filter}
          maxLength={160}
          onChange={(e) => {
            generation.current++
            set([])
            show(false)
            search(e.target.value)
          }}
        />
        <select
          aria-label="نتيجة التدقيق"
          value={outcome}
          onChange={(e) => {
            generation.current++
            set([])
            show(false)
            setOutcome(e.target.value)
          }}
        >
          <option value="">كل النتائج</option>
          <option value="ok">نجاح</option>
          <option value="denied">رفض</option>
        </select>
        <button onClick={() => load()}>تحديث السجل</button>
        <a download href={'/api/v1/audit/export' + path}>
          تصدير السجل
        </a>
      </div>
      <p>
        يشمل التصدير كل النتائج المطابقة مع إخفاء الأسماء والمراجع والأسباب.
      </p>
      {busy && <p role="status">جارٍ البحث…</p>}
      {!busy && !status && !items.length && <p>لا توجد أحداث مطابقة.</p>}
      {status && <p role="alert">{status}</p>}
      <div className="auditHead5">
        <b>الوقت</b>
        <b>الفاعل</b>
        <b>الإجراء</b>
        <b>النتيجة</b>
        <b>المرجع</b>
        <b>التتبع</b>
      </div>
      {items.map((row) => (
        <details className="event4" key={row.id}>
          <summary>
            <span>{new Date(row.at).toLocaleString('ar')}</span>
            <span>{row.actor_name || row.actor || 'دون جلسة'}</span>
            <span>{label(row.action)}</span>
            <b>{row.result === 'ok' ? 'نجاح' : 'رفض'}</b>
            <bdi>{row.reference}</bdi>
            <bdi>{row.trace}</bdi>
          </summary>
          <p>
            الرمز التقني · <bdi>{row.action}</bdi>
          </p>
          <p>
            الفاعل · <bdi>{row.actor || 'دون جلسة'}</bdi>
          </p>
          <p>
            المرجع · <bdi>{row.reference}</bdi>
          </p>
          <p>
            السبب · <bdi>{row.reason || '—'}</bdi>
          </p>
          <p>
            التتبع · <bdi>{row.trace}</bdi>
          </p>
        </details>
      ))}
      {more && (
        <button disabled={busy} onClick={() => load(true)}>
          الأحداث الأقدم
        </button>
      )}
    </section>
  )
}
