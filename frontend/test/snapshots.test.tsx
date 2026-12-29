import assert from 'node:assert/strict'
import test from 'node:test'
import { account } from '../src/data'
import { finish, revise } from '../src/revisions'
import { publication, type Workbook } from '../src/workbook'

test('missing saved or approved content never publishes the draft', () => {
  const b = account(0).book
  b.edits['1-0'] = 'مسودة'
  for (const version of ['آخر نسخة محفوظة', 'الصفحات المعتمدة']) {
    b.workbook = { pages: {}, options: { version } } as Workbook
    assert.equal(publication(b, 1).text, '')
  }
})
test('draft layout is not part of a saved revision', () => {
  const b = account(0).book
  b.workbook = {
    pages: {
      1: {
        order: [1, 0],
        bodyLine: 1,
        body: 'فقرة',
        footnote: 'قديمة',
        link: true,
      },
    },
    options: { version: 'آخر نسخة محفوظة' },
  } as unknown as Workbook
  b.edits['1-0'] = 'نَصٌّ مَحْفُوظ'
  const next = revise(b)!
  Object.assign(next.workbook!.pages[1], {
    order: [0, 1],
    footnote: 'حاشية جديدة',
    bodyLine: 0,
    body: 'نص أضيف بعد الحفظ',
  })
  assert.equal(publication(next, 1).text, 'فقرة\nنَصٌّ مَحْفُوظ\n[1] قديمة')
})

test('approved content and saved content survive linked note, body and order edits', () => {
  const b = account(0).book
  b.workbook = {
    pages: {
      1: {
        order: [0, 1],
        body: 'فقرة',
        bodyLine: 1,
        footnote: 'قديم',
        link: true,
      },
    },
    options: {
      scope: 'تحديد نطاق',
      range: '1-2',
      version: 'الصفحات المعتمدة',
      breaks: true,
    },
  } as unknown as Workbook
  b.edits['1-0'] = 'مُعْتَمَد'
  const a = revise(b)!
  Object.assign(a, finish(a))
  const sheet = a.workbook!.pages[1]
  sheet.order.reverse()
  Object.assign(sheet, {
    bodyLine: 0,
    body: 'حديث',
    footnote: 'حديثة',
    link: false,
  })
  const result = publication(a, 2)
  assert.deepEqual(result.selected, [1])
  assert.equal(result.text, 'مُعْتَمَد\nفقرة\n[1] قديم')
  assert.equal(
    publication(a, 2, false, false, false, 1).text.split('\f')[0].trim(),
    result.text,
  )
  const restored = revise(a, 1)!
  assert.equal(restored.revisions.length, 3)
  assert.deepEqual(restored.workbook!.pages[1].order, [0, 1])
  assert.deepEqual(restored.layouts[1]?.[1].order, [1, 0])
  assert.deepEqual(restored.approvedLayouts, a.approvedLayouts)
  assert.equal(revise(restored, 1), null)
})
test('legacy text-only snapshots report unavailable structure and never borrow current notes', () => {
  const b = account(0).book
  b.workbook = {
    pages: { 1: { order: [], footnote: 'حديثة' } },
    options: { version: 'آخر نسخة محفوظة' },
  } as unknown as Workbook
  b.versions.push({ '1-0': 'سابق' })
  const out = publication(b, 1)
  assert.match(out.message, /النص فقط/)
  assert.ok(out.text.startsWith('سابق') && !out.text.includes('حديثة'))
})
