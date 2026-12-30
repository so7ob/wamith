export type User = {
  id: string
  org: string
  organization: string
  display?: import('./Profile5').Display
  label: string
  role: 'reader' | 'premium' | 'admin'
  login: string
  email: string
  employee: string
  branch?: string
  provider: string
}
export class Failure extends Error {
  constructor(
    public status: number,
    public trace: string,
    public reason?: string,
  ) {
    super('تعذر إتمام الطلب')
  }
}
export async function request<T>(path: string, body?: object): Promise<T> {
  let res: Response
  try {
    res = await fetch('/api/v1/' + path, {
      method: body ? 'POST' : 'GET',
      credentials: 'same-origin',
      cache: 'no-store',
      headers: { 'content-type': 'application/json', 'x-wamith': '1' },
      body: body && JSON.stringify(body),
      signal: AbortSignal.timeout(15000),
    })
  } catch {
    throw new Failure(0, 'محلي')
  }
  if (!res.ok) {
    if (res.status === 401 && path !== 'me') {
      document.getElementById('root')?.replaceChildren()
      window.location.replace('/')
    }
    throw new Failure(
      res.status,
      res.headers.get('X-Trace') || 'محلي',
      res.headers.get('X-Wamith-Reason') || undefined,
    )
  }
  return res.json()
}
export function message(e: unknown) {
  return e instanceof Failure
    ? (e.reason === 'reader'
        ? 'تعذّر قبول الطلب. تحقق من صور الصفحات وتوافق إصدار القارئ وبصمته.'
        : e.status === 503 || !e.status
          ? 'الخدمة غير متاحة الآن'
          : e.status === 409
            ? 'تعارض في السجل'
            : 'تعذّر الوصول. تحقق من بيانات الدخول أو الصلاحيات') +
        ' · رقم التتبع ' +
        e.trace
    : 'تعذر إتمام الطلب'
}
