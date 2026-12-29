import { Scenarios } from './samples'
import { useState } from 'react'
import { route, routes } from './routes'
import { Entry, Grid, Progress, useApp, Field } from './ui'
import { Metrics } from './pages'
const content: Record<string, string> = {
  contrib: 'مشروع رحلات البحر|12 صفحة متاحة|reserve',
  assigned: 'الجزء الأول|الصفحات 4–8|editor',
  mine: 'القديمه ← القديمة|بانتظار التحقق|appeal',
  reserve: 'اختيار صفحات|من 4 إلى 8|assigned',
  expired: 'انتهى وقت الحجز|راجع الصفحات المتاحة|contrib',
  appeal: 'التصحيح المرفوض|اعتراض للمراجعة المستقلة|mine',
  points: 'نقاط خارج الكشف|40 نقطة|ledger',
  ledger: 'تصحيح موضع كلمة|قيد المراجعة|payslip',
  payslip: 'كشف تجريبي|غير مصروف|financialAppeal',
  financialAppeal: 'طلب مراجعة كشف|توضيح سبب الاعتراض|ledger',
  admin: 'مؤشرات النشاط|آخر سبعة أيام|activity',
  activity: 'الجلسات|86 حسابًا|users',
  throughput: 'توزيع الملفات|342 مستندًا|queue',
  quality: 'دقة المراجعة|97.4%|qualityCenter',
  work: 'صفحات محجوزة|26 صفحة|projects',
  funds: 'الكشف الجاري|قيد الإعداد|finance',
  system: 'حالة الخادمين|جاهزان في العينة|servers',
  users: 'حساب تجربة 01|مستخدم عادي|access',
  entities: 'فرع المكتبة|حسابات مؤسسية|entityForm',
  entityForm: 'نطاق الفرع|وحدة قراءة|entities',
  access: 'مراجع مستقل|دور محلي|auth',
  auth: 'LDAP أو Keycloak|هوية مؤسسية دون اتصال|ident',
  ident: 'هوية تجريبية|تحتاج مطابقة|users',
  quotas: 'الأولوية العادية|100 صفحة|queue',
  allDocs: 'سجل الرحلات|خاص بصاحبه|queue',
  queue: 'WMD-301|قيد المعالجة|jobdetail',
  advanced: 'معالجة الصفحات|تحديد المناطق|models',
  jobdetail: 'الصفحة الثانية|قراءة ضوئية|queue',
  supportAdmin: 'HD-101 · عينة مستقلة|بانتظار رد الفريق|users',
  projects: 'فهرسة الدوريات|30 صفحة|project',
  project: 'مصدر مصرح|تحديد نطاق المشروع|assign',
  assign: 'إسناد الصفحات|مراجع العينة|projects',
  qualityCenter: 'مراجعة موضع|الصفحة 1 · السطر 3|review',
  verification: 'سلامة التعديل|يتطلب مراجعة|wordaudit',
  wordaudit: 'موضع الكلمة 4|تعديل واحد|review',
  objections: 'اعتراض توضيحي|بانتظار مراجع آخر|review',
  review: 'القديمه ← القديمة|تصحيح إملائي|rules',
  rules: 'تصحيح كلمة|بعد المراجعة المستقلة|ruleHistory',
  ruleHistory: 'قاعدة التجربة|غير مفعلة|pricing',
  pricing: 'تسعير النقطة|عند إعداد الكشف|rateHistory',
  rateHistory: 'فترة مرجعية|دون تغيير بأثر رجعي|finance',
  finance: 'كشف تجريبي|فترة مفتوحة|prepare',
  prepare: 'نقاط مؤهلة|قبل التسعير|sheet',
  sheet: 'نموذج كشف|تفاصيل الاعتماد معلقة|pay',
  pay: 'مرجع صرف خارجي|لا تحويل مالي|reconcile',
  reconcile: 'مطابقة كشف|مصدر خارجي|settle',
  settle: 'اعتراض مفتوح|فارق للحسم|sheetLog',
  sheetLog: 'مراجعة العينة|قرار غير نافذ|finance',
  datasets: 'مجموعة الحروف|120 سطرًا|samples',
  samples: 'قصاصة 03|مصطنعة|lineage',
  lineage: 'مصدر هندسي|يحتاج إذن استخدام|fonts',
  fonts: 'خط نسخي|تغطية التشكيل|corpus',
  corpus: 'نصوص مصطنعة|مراجعة المصدر|synthetic',
  synthetic: 'سطور مشكولة|معاينة التوليد|align',
  align: 'أزواج صور ونصوص|مراجعة المحاذاة|leak',
  leak: 'التدريب والاختبار|كشف التشابه|datasets',
  lab: 'تجربة قراءة|إعداد محلي|experiment',
  experiment: 'تدريب تمثيلي|مجموعة الحروف|training',
  training: 'الحقبة 6 من 10|خسارة 0.24|quant',
  quant: 'مقارنة الدقة|INT8 مقابل FP16|models',
  models: 'وميض العام|افتراضي|model',
  model: 'نسخة القراءة|أثر تجريبي|evaluate',
  addmodel: 'مصدر محلي|يتطلب تحققًا|models',
  evaluate: 'معدل خطأ الحرف|2.6%|bench',
  bench: 'اختبار السطور|مقارنة نموذجين|release',
  release: 'مرشح افتراضي|التراجع متاح للعرض|versionsML',
  versionsML: 'نسخة سابقة|أرشيف تجريبي|models',
  integrations: 'واجهة القراءة|عقد wamith.page/1|keys',
  keys: 'عميل تجريبي|دون مفتاح فعلي|requests',
  requests: 'طلب استخراج|صفحة واحدة|webui',
  webui: 'عميل خارجي اختياري|منفصل عن التشغيل|extract',
  extract: 'استخراج النص|حفظ ترتيب الصفحات|apiOwner',
  apiOwner: 'ملكية النتائج|حساب الطلب|integrations',
  servers: 'خادم التطبيق والبيانات|CPU 34% · RAM 52%|logs',
  logs: 'بدء فحص العينة|قراءة فقط|terminal',
  terminal: 'سجل العامل|لا تنفيذ أوامر|backup',
  backup: 'نسخة المختبر|في انتظار التحقق|restoreLab',
  restoreLab: 'استعادة مستقلة|فحص الاتساق|migration',
  migration: 'قائمة الأصول|تحتاج مراجعة الملكية|servers',
  settings: 'إعدادات الحسابات|تفضيلات العرض|retention',
  retention: 'الاحتفاظ بالملفات|تُحدد المدة بالسياسة|settings',
  reports: 'الأداء الأسبوعي|زمن المعالجة|audit',
  audit: 'وصول تجريبي|عرض سجل فقط|reports',
}
const summaries: Record<string, string[][]> = {
  users: [
    ['حسابات نشطة', '86'],
    ['فروع', '3'],
    ['أدوار محلية', '4'],
    ['بانتظار المطابقة', '2'],
  ],
  allDocs: [
    ['المستندات', '342'],
    ['خاصة', '321'],
    ['مواد مسندة', '21'],
    ['قيد المعالجة', '8'],
  ],
  queue: [
    ['انتظار', '7'],
    ['قيد القراءة', '2'],
    ['اكتملت', '112'],
    ['متعطلة', '3'],
  ],
  supportAdmin: [
    ['مفتوحة', '6'],
    ['مسندة', '3'],
    ['بانتظار رد', '2'],
    ['مغلقة', '15'],
  ],
  projects: [
    ['المشاريع', '4'],
    ['صفحات متاحة', '120'],
    ['محجوزة', '22'],
    ['بانتظار التحقق', '9'],
  ],
  qualityCenter: [
    ['قيد المراجعة', '18'],
    ['مقبولة', '120'],
    ['مرفوضة', '3'],
    ['اعتراضات', '2'],
  ],
  datasets: [
    ['المجموعات', '3'],
    ['التدريب', '120'],
    ['التحقق', '32'],
    ['الاختبار', '28'],
  ],
  lab: [
    ['التجربة', '018'],
    ['الحقبة', '6 / 10'],
    ['الخسارة', '0.24'],
    ['خطأ الحرف', '2.6%'],
  ],
  models: [
    ['نماذج القراءة', '2'],
    ['الافتراضي', 'العام'],
    ['نسخ المقارنة', '2'],
    ['التقييمات', '12'],
  ],
  integrations: [
    ['طلبات العينة', '24'],
    ['متوسط الزمن', '2.3 ث'],
    ['المكتملة', '23'],
    ['المتعثرة', '1'],
  ],
  servers: [
    ['المعالج', '34%'],
    ['الذاكرة', '52%'],
    ['معالج الرسوم', '63%'],
    ['الطابور', '7'],
  ],
  reports: [
    ['الملفات', '342'],
    ['الصفحات', '5820'],
    ['النجاح', '99%'],
    ['متوسط الزمن', '2.3 ث'],
  ],
  contrib: [
    ['مواد متاحة', '3'],
    ['مسندة', '1'],
    ['تصحيحات', '12'],
    ['بانتظار المراجعة', '7'],
  ],
}
const examples: Record<string, string[][]> = {
  users: [
    ['تجربة 02', 'مستخدم مميز'],
    ['تجربة 03', 'مسؤول النظام'],
  ],
  projects: [
    ['مفردات البحر', '12 صفحة'],
    ['دليل القارئ', '44 صفحة'],
  ],
  queue: [
    ['WMD-302', 'بانتظار العامل'],
    ['WMD-303', 'اكتملت'],
  ],
  allDocs: [
    ['أطلس المدن', 'مسند للمراجعة'],
    ['مفردات البحر', 'خاص بصاحبه'],
  ],
  datasets: [
    ['قصاصات الكلمات', '32 سطرًا'],
    ['حروف مشكولة', '28 سطرًا'],
  ],
  models: [['وميض للكتب', 'للمقارنة فقط']],
  admin: [
    ['التحويل', '342 ملفًا'],
    ['مدة الانتظار', '8 ثوانٍ'],
  ],
  finance: [['نوفمبر · مثال', 'مطابقة خارجية']],
  contrib: [
    ['دليل الموانئ', '6 صفحات متاحة'],
    ['وصف المدن', 'تحت المراجعة'],
  ],
  points: [['في انتظار التحقق', '7 كلمات']],
  supportAdmin: [['HD-102 · مثال', 'قيد المتابعة']],
  integrations: [
    ['طلب تجريبي', 'استخراج نص'],
    ['الملكية', 'حساب العميل'],
  ],
  servers: [['خادم القراءة', 'GPU 63%']],
}
function Inspection({ group }: { group: string }) {
  if (group === 'qualityCenter' || group === 'contrib')
    return (
      <div className="stack">
        <div className="crop">قرأنا وصفًا دقيقًا للمدينة القديمة.</div>
        <div className="between">
          <del>القديمه</del>
          <ins>القديمة</ins>
        </div>
        <small>الصفحة 1 · السطر 3 · ثقة السطر 73%</small>
      </div>
    )
  if (group === 'servers' || group === 'queue' || group === 'projects')
    return (
      <div>
        <small>تقدّم المهمة التجريبية</small>
        <Progress n={68} />
        <small>68% من نطاق العينة</small>
      </div>
    )
  if (group === 'lab' || group === 'models')
    return (
      <div className="stack">
        <b>منحنى الخسارة · عينة</b>
        <svg
          className="chart"
          viewBox="0 0 250 90"
          role="img"
          aria-label="انخفاض الخسارة في ست حقب"
        >
          <path
            fill="none"
            stroke="currentColor"
            strokeWidth="3"
            d="M5 8 L50 20 L98 54 L147 51 L196 69 L245 77"
          />
        </svg>
      </div>
    )
  if (group === 'integrations')
    return (
      <pre dir="ltr">
        wamith.page/1
        <br />
        method · native
        <br />
        page · 1
      </pre>
    )
  return null
}
export function Representation() {
  const { a, r, go } = useApp(),
    [q, filter] = useState('')
  const [name, state, next] = content[r.key].split('|')
  const links = routes.filter(
    (x) =>
      x.group === r.group && !x.is_tab && x.key !== r.key && x.key !== next,
  )
  const dashboard = r.group === 'admin',
    money = ['points', 'finance', 'rules'].includes(r.group),
    personal = r.role_in_v41 === 0
  const form = [
    'appeal',
    'reserve',
    'financialAppeal',
    'entityForm',
    'project',
    'assign',
    'experiment',
    'addmodel',
    'prepare',
    'settle',
    'settings',
    'extract',
    'auth',
    'advanced',
    'pay',
    'pricing',
    'quotas',
    'synthetic',
    'retention',
  ].includes(r.key)
  return (
    <div className="stack">
      <div className="between">
        <p>
          {personal ? 'حساب العينة ' + (a.role + 1) : 'مساحة الإدارة'} · {name}
        </p>
        <button onClick={() => go(next)}>{route(next)!.title}</button>
      </div>
      {r.role_in_v41 === 2 && <Scenarios />}
      {summaries[r.group] && <Metrics items={summaries[r.group]} />}
      {dashboard && (
        <Metrics
          items={[
            ['المستخدمون النشطون', 86],
            ['المستندات', 342],
            ['الصفحات', '5,820'],
            ['دقة المراجعة', '97.4%'],
          ]}
        />
      )}
      {money && (
        <Metrics
          items={[
            ['نقاط خارج الكشف', 40],
            ['كلمات قيد التحقق', 7],
            ['نقاط في الكشف', 0],
            ['الصرف', 'خارجي'],
          ]}
        />
      )}
      <div className="two wide">
        <div className="stack">
          {dashboard && (
            <section className="card">
              <h2>{r.title}</h2>
              <div className="bars">
                {[23, 38, 42, 57, 46, 88, 68].map((v, i) => (
                  <small key={i}>
                    <i style={{ height: v }} />
                    {i + 1}
                  </small>
                ))}
              </div>
            </section>
          )}
          {form ? (
            <section className="card stack">
              <h2>{r.title}</h2>
              <Field label={name}>
                <input defaultValue={state} />
              </Field>
              <Field label="ملاحظات العينة">
                <textarea rows={3} />
              </Field>
              <small>نموذج عرض فقط. لا تُرسل مدخلاته.</small>
            </section>
          ) : (
            <>
              <input
                type="search"
                placeholder={'بحث في ' + r.title}
                aria-label={'بحث في ' + r.title}
                value={q}
                onChange={(e) => filter(e.target.value)}
              />
              <Grid
                cols={['المرجع', r.title, 'الحالة']}
                rows={[
                  [r.id + '-01', name, state],
                  ...(examples[r.key] || []).map(([s, v], i) => [
                    r.id + '-0' + (i + 2),
                    s,
                    v,
                  ]),
                ].filter((row) => row.join(' ').includes(q))}
              />
            </>
          )}
          {['servers', 'training', 'jobdetail', 'queue'].includes(r.key) && (
            <Progress n={60} />
          )}
        </div>
        <section className="card stack">
          <h2>{r.title}</h2>
          <p>{state}</p>
          <Inspection group={r.group} />
          <small>
            {money
              ? 'تُراجع الكلمة قبل الاحتساب ويُحدّد السعر عند إعداد الكشف. يتم الصرف خارجيًا.'
              : personal
                ? 'التصحيح يخضع لمراجعة مستقلة مع حفظ موضع الكلمة.'
                : 'بيانات تمثيلية محلية فقط.'}
          </small>
          {links.map((x) => (
            <Entry key={x.id} name={x.title} action={() => go(x.key)} />
          ))}
          <small>عرض تجريبي · لا يغيّر أي سجل فعلي أو قرار معلّق.</small>
        </section>
      </div>
    </div>
  )
}
