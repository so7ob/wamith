import {
  RotateCw,
  Plus,
  Minus,
  Undo2,
  Redo2,
  Replace,
  ZoomIn,
  ZoomOut,
  Scan,
  Crop,
  Type,
  Columns2,
  ChevronUp,
  ChevronDown,
  Link2,
  LayoutGrid,
  Focus,
  Copy,
  FileText,
  RefreshCw,
  CloudCheck,
  TriangleAlert,
  FileStack,
  FileSearch,
  type LucideIcon,
} from 'lucide-react'
import type { Mode } from './data'
export const tools: Record<string, [string, LucideIcon]> = {
  map: ['صور الصفحات', LayoutGrid],
  undo: ['تراجع', Undo2],
  redo: ['إعادة', Redo2],
  find: ['بحث واستبدال', Replace],
  boxes: ['تحديد مناطق النص', Scan],
  rotate: ['تدوير الأصل', RotateCw],
  out: ['تصغير الأصل', ZoomOut],
  in: ['تكبير الأصل', ZoomIn],
  natural: ['الحجم الطبيعي', Focus],
  crop: ['قصاصة السطر', Crop],
  even: ['تقسيم متساوٍ', Columns2],
  sync: ['مزامنة التمرير', Link2],
  less: ['تصغير الخط', Minus],
  larger: ['تكبير الخط', Plus],
  prevError: ['الخطأ السابق', ChevronUp],
  nextError: ['الخطأ التالي', ChevronDown],
  typography: ['البنية العربية', Type],
  details: ['بيانات المستند', FileText],
  reread: ['إعادة قراءة نطاق', RefreshCw],
  copy: ['نسخ نص الصفحة', Copy],
  recovery: ['استعادة المسودة', CloudCheck],
  conflict: ['حل تعارض المسودات', TriangleAlert],
  original: ['المخرجات الأصلية', FileStack],
  preview: ['معاينة التنسيق', FileSearch],
}
export const bands = {
  doc: ['map', 'undo', 'redo', 'find'],
  orig: ['boxes', 'rotate', 'out', 'in', 'natural', 'crop', 'even'],
  text: ['sync', 'less', 'larger', 'prevError', 'nextError', 'typography'],
  more: [
    'details',
    'reread',
    'copy',
    'recovery',
    'conflict',
    'original',
    'preview',
  ],
}
export function distribute(mode: Mode, widths: number[]) {
  const visible: string[][] = [],
    hidden: string[] = []
  for (const [i, [group, items]] of Object.entries(bands).entries()) {
    const active =
      group === 'orig'
        ? mode !== 'text'
        : group === 'text'
          ? mode !== 'orig'
          : true
    const n =
      group === 'more' || !active ? 0 : Math.max(0, Math.floor(widths[i] / 32))
    visible.push(items.slice(0, n))
    if (active) hidden.push(...items.slice(n))
  }
  return { visible, hidden }
}
export function shortcut(e: {
  key: string
  code: string
  ctrlKey: boolean
  metaKey: boolean
  shiftKey: boolean
  altKey: boolean
}) {
  if (e.ctrlKey || e.metaKey)
    return (
      {
        KeyS: 'save',
        KeyF: 'find',
        KeyH: 'find',
        KeyZ: e.shiftKey ? 'redo' : 'undo',
        KeyY: 'redo',
      } as Record<string, string>
    )[e.code]
  if (e.altKey)
    return e.key === 'ArrowDown'
      ? 'nextError'
      : e.key === 'ArrowUp'
        ? 'prevError'
        : undefined
  if (e.key === 'Enter') return e.shiftKey ? 'up' : 'down'
}
