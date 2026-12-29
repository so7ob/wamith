import { useState } from 'react'
import { useApp, Field } from './ui'
import { route } from './routes'
import { examples } from './scenarios'
import { csv, download } from './workbook'

const initial: Record<string, string> = {
  'عدد الحقب': '10',
  'حجم الدفعة': '8',
  'معدل التعلّم': '0.001',
  البذرة: '42',
  'التدرّج التراكمي': '4',
  'فترة الإحماء': '300',
  'إيقاف بعد حقب': '5',
  'اسم التجربة': 'تجربة السطور',
  'قيمة النقطة بالريال اليمني': '2',
  'تاريخ السريان': '2026-12-01',
  'تاريخ نفاذ الإصدار': '2026-12-01',
  'المبلغ المصروف': '80',
  'رقم مرجع الصرف': 'DEMO-01',
  'تاريخ الصرف': '2026-12-29',
  'التحقق من الشهادة': '1',
  'التحقق باستخدام PKCE': '1',
  'عنوان الدليل': 'directory.example.invalid',
  المُصدر: 'sso.example.invalid',
  'معرّف التطبيق': 'sample',
  'نطاق البحث': 'عينة',
}
const featured = [
  'compare',
  'users',
  'auth',
  'ident',
  'supportAdmin',
  'experiment',
  'training',
  'lab',
  'pricing',
  'rateHistory',
  'pay',
  'sheet',
  'prepare',
]
export function Scenarios() {
  const { r, a, go, set, pref } = useApp()
  const [extra, expand] = useState(false),
    [message, show] = useState('')
  const [provider, select] = useState('LDAP')
  const [inputs, edit] = useState<Record<string, string>>({})
  const [fields, actions] = examples[r.key] || []
  if (!actions) return null
  const training = a.training || { state: 'قيد العرض', point: 0 }
  const auth = r.key === 'auth'
  const current = auth
    ? provider === 'LDAP'
      ? 'عنوان الدليل|نطاق البحث|سمة المعرّف الثابت=objectGUID/entryUUID'
      : 'المُصدر|معرّف التطبيق|?التحقق باستخدام PKCE'
    : ''
  const advanced = extra
    ? r.key === 'experiment'
      ? '#البذرة|#التدرّج التراكمي|#فترة الإحماء|#إيقاف بعد حقب|?استئناف من آخر وزن|?تعطيل زيادة البيانات'
      : '~ملاحظات الإعداد'
    : ''
  const controls = [fields, current, advanced]
    .filter(Boolean)
    .join('|')
    .split('|')
    .filter(Boolean)
    .map((raw) => {
      const [key, opts] = raw.split('='),
        name = key.replace(/^[?#@~]/, '')
      const choices = opts?.split('/')
      return {
        name,
        choices,
        kind: key[0],
        value:
          inputs[name] ??
          (name === 'قيمة النقطة بالريال اليمني'
            ? String(a.rate ?? 2)
            : undefined) ??
          initial[name] ??
          choices?.[0] ??
          '',
      }
    })
  const values = Object.fromEntries(controls.map((x) => [x.name, x.value]))
  const run = (name: string, target?: string) => {
    if (target) return go(target)
    if (name === 'استعادة عرض القائمة') pref({ width: 240 })
    if (name === 'نهاري' || name === 'ليلي') pref({ dark: name === 'ليلي' })
    if (name === 'تخصيص العرض') document.querySelector('main')?.scrollTo(0, 0)
    if (name === 'إعادة الضبط') edit({})
    if (name === 'تبديل المظهر') pref({ dark: !a.prefs.dark })
    if (name === 'خيارات متقدمة' || name === 'تطبيق') {
      expand(!extra)
      return show(extra ? 'طُبّقت خيارات العينة' : 'خيارات العينة مفتوحة')
    }
    if (name === 'معاينة صفحة الدخول')
      return go(provider === 'LDAP' ? 'login' : 'sso')
    if (name === 'معاينة المزامنة')
      return show('4 حسابات عينة · 3 مطابقات وحالة تحتاج تدقيقًا')
    if (name === 'عرض الارتباط')
      return show(
        values['الحساب'] +
          ' · DEMO-' +
          values['الحساب'].slice(-1) +
          ' · بحاجة لمراجعة المطابقة',
      )
    if (auth) return show(provider + ' · ' + name + ' · محاكاة محلية فقط')
    if (r.key === 'supportAdmin') {
      if (name === 'حفظ الرد' && !values['الرد']?.trim())
        return show('اكتب ردًا تجريبيًا')
      if (name === 'عرض')
        return show(
          'HD-101 · توقفت معالجة العينة · ' +
            (a.reply || 'بانتظار رد') +
            (a.caseClosed ? ' · مغلق' : ''),
        )
      if (name === 'حفظ الرد') set({ reply: values['الرد'] })
      if (name === 'إغلاق الطلب') set({ caseClosed: true })
    }
    if (name === 'بدء تجربة') {
      if (!(
        Number(values['عدد الحقب']) > 0 &&
        Number(values['حجم الدفعة']) > 0 &&
        Number(values['معدل التعلّم']) > 0
      ))
        return show('راجع معاملات التجربة')
      set({ training: { state: 'قيد المحاكاة', point: 0 } })
      return go('training')
    }
    if (['training', 'lab', 'terminal'].includes(r.key)) {
      if (name === 'حفظ نقطة استئناف')
        set({ training: { ...training, point: 6 } })
      if (
        name === 'إيقاف مؤقت' ||
        name === 'إيقاف التجربة' ||
        name === 'الاستئناف'
      )
        set({
          training: {
            ...training,
            state: name === 'الاستئناف' ? 'قيد المحاكاة' : name,
          },
        })
    }
    if (name === 'حفظ السعر التجريبي') {
      const price = Number(values['قيمة النقطة بالريال اليمني'])
      if (!(price > 0 && values['تاريخ السريان']))
        return show('أدخل سعرًا موجبًا وتاريخ السريان')
      set({ rate: price })
      return show(
        'معاينة 40 نقطة · ' +
          40 * price +
          ' ريالًا · ' +
          values['تاريخ السريان'] +
          ' · ' +
          values['دورية إعداد الكشوف'],
      )
    }
    if (name === 'تثبيت السعر وإعداد الكشف') {
      const statement = {
        title: values['عنوان الكشف'],
        from: values['من تاريخ'],
        to: values['إلى تاريخ'],
        rate: a.rate ?? 2,
      }
      set({ statement })
      return show('ثُبّت سعر العينة · ' + statement.rate + ' · بانتظار المراجعة')
    }
    if (r.key === 'sheet' && name === 'اعتماد الكشف')
      return show('قرار 086 معلّق · لا اعتماد فعلي')
    if (name === 'تسجيل المرجع') {
      if (
        !values['رقم مرجع الصرف'].trim() ||
        !values['تاريخ الصرف'] ||
        !(Number(values['المبلغ المصروف']) > 0) ||
        values['تم التنفيذ في النظام المالي الخارجي'] !== '1'
      )
        return show('أكمل المرجع والتاريخ والمبلغ والتأكيد التمثيلي')
      set({
        payment: {
          reference: values['رقم مرجع الصرف'],
          date: values['تاريخ الصرف'],
          amount: Number(values['المبلغ المصروف']),
        },
      })
      return show(
        'معاينة المرجع · ' +
          values['رقم مرجع الصرف'] +
          ' · ' +
          values['تاريخ الصرف'] +
          ' · ' +
          values['المبلغ المصروف'] +
          ' · لا صرف فعلي',
      )
    }

    if (name.endsWith('CSV'))
      download(
        'list.csv',
        csv([
          ['الشاشة', 'الإجراء'],
          [r.title, name],
          ...Object.entries(values),
        ]),
      )
    if (name.endsWith('TXT')) download('log.txt', 'سجل العينة · ' + r.title)
    show(
      'معاينة · ' +
        name +
        ' · ' +
        controls
          .map(
            (x) =>
              x.name +
              ' ' +
              (x.kind === '?' ? (x.value === '1' ? 'نعم' : 'لا') : x.value),
          )
          .join(' · '),
    )
  }
  return (
    <details className="card sampleControls" open={featured.includes(r.key)}>
      <summary>تجربة إجراءات {r.title}</summary>
      <div className="stack">
        <small>
          بيانات مصطنعة فقط. هذه معاينة محلية بلا اتصال أو تنفيذ فعلي.
        </small>
        {auth && (
          <div className="row wrap">
            {['LDAP', 'Keycloak'].map((s) => (
              <button
                key={s}
                aria-pressed={s === provider}
                onClick={() => {
                  select(s)
                  show('')
                }}
              >
                {s}
              </button>
            ))}
          </div>
        )}
        {['training', 'lab'].includes(r.key) && (
          <p data-training>
            {training.state} · نقطة الاستئناف {training.point}
          </p>
        )}
        <div className="cards">
          {controls.map(({ name, choices, kind, value }) => {
            const update = (v: string) => edit({ ...inputs, [name]: v })
            if (kind === '?')
              return (
                <label key={name}>
                  <input
                    aria-label={name}
                    type="checkbox"
                    checked={value === '1'}
                    onChange={(e) => update(e.target.checked ? '1' : '0')}
                  />
                  {name}
                </label>
              )
            const props = {
              'aria-label': name,
              value,
              onChange: (
                e: React.ChangeEvent<
                  HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement
                >,
              ) => update(e.target.value),
            }
            return (
              <Field key={name} label={name}>
                {choices ? (
                  <select {...props}>
                    {choices.map((v) => (
                      <option key={v}>{v}</option>
                    ))}
                  </select>
                ) : kind === '~' ? (
                  <textarea {...props} />
                ) : (
                  <input
                    autoComplete="off"
                    type={
                      kind === '#' ? 'number' : kind === '@' ? 'date' : 'text'
                    }
                    {...props}
                  />
                )}
              </Field>
            )
          })}
        </div>
        <div className="row wrap">
          {[...actions.split('|'), ...(extra ? ['تطبيق'] : [])].map((s) => {
            const [name, target] = s.split('>')
            if (target && (route(target)?.role_in_v41 ?? 3) > a.role)
              return null
            const code = target || name
            return (
              <button
                key={s}
                data-control={code}
                disabled={
                  r.key === 'supportAdmin' &&
                  a.caseClosed &&
                  ['إغلاق الطلب', 'حفظ الرد'].includes(name)
                }
                onClick={() => run(name, target)}
              >
                {name}
              </button>
            )
          })}
        </div>
        {r.key === 'sheet' && a.statement && (
          <p>
            {a.statement.title} · سعر الإعداد {a.statement.rate} · 40 نقطة ·{' '}
            {a.statement.rate * 40} ريالًا · قرار معلّق
          </p>
        )}
        {r.key === 'pay' && a.payment && (
          <p>
            {a.payment.reference} · {a.payment.date} · {a.payment.amount} ·
            محاكاة
          </p>
        )}
        {message && <output role="status">{message}</output>}
      </div>
    </details>
  )
}
