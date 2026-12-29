import test from 'node:test'
import assert from 'node:assert/strict'
import { account, selectDoc, lines } from '../src/data'
import { jobs, progress, rangeLabel } from '../src/jobs'
import { revise } from '../src/revisions'
import { publication } from '../src/workbook'

test('stable references survive sorting, insertion and name collisions, fail closed when missing', () => {
  for (const id of [0, 1, 2]) {
    const a = account(id)
    const states = () => jobs.map((j) => progress(a, j))
    const snapshot = states()
    assert.deepEqual(
      snapshot.map((s) => s.total),
      [24, 4, 1, 6, 24, 8],
    )
    assert.deepEqual(
      snapshot.map((s) => s.completed),
      [16, 0, 1, 2, 18, 1],
    )
    assert.equal(snapshot[4].percent, 75)
    assert.equal(a.files[4].pages, 1)
    a.files.reverse()
    a.files.unshift({ ...a.files.at(-1)!, id: 'another' })
    assert.deepEqual(states(), snapshot)
    a.files.pop()
    assert.equal(states()[4].resume, false)
    assert.equal(states()[4].total, 0)
  }
})
test('scoped, sparse, completed, failed and empty jobs use explicit units', () => {
  const a = account(0)
  const job = {
    ...jobs[4],
    scope: [1, 2, 3, 5, 6, 7, 7],
    done: new Set([2, 6, 4]),
  }
  const state = progress(a, job)
  assert.equal(state.total, 6)
  assert.equal(state.doc!.pages, 24)
  assert.equal(state.percent, 33)
  assert.equal(rangeLabel(state.left), '1، 3، 5، 7')
  for (const scope of [[], [0], [25], [2, 6]])
    assert.equal(progress(a, { ...job, scope }).resume, false)
  assert.equal(progress(a, jobs[3]).retry, true)
  assert.equal(progress(a, jobs[3]).resume, false)
})
test('restore makes recoverable snapshots scoped to one page with stable ancestry', () => {
  const a = account(0)
  const saved = revise({ ...a.book, edits: { '1-2': 'أ', '2-2': 'ب' } })!
  const draft = {
    ...saved,
    edits: { '1-2': 'ج', '2-2': 'د' },
    sent: ['sent'],
    done: [1, 2],
  }
  const next = revise(draft, 1)!
  assert.equal(next.edits['2-2'], 'د')
  assert.equal(next.edits['1-2'], 'أ')
  assert.deepEqual(next.versions[1], draft.edits)
  assert.deepEqual(next.revisions[2], {
    id: 'r3',
    source: 'r1',
    parent: 'r2',
    page: 1,
    kind: 'استعادة',
  })
  assert.deepEqual([next.sent, next.done], [draft.sent, draft.done])
  assert.equal(revise(next, 1), null)
  assert.equal(revise(next, 3), null)
  assert.equal(revise(next, 0)!.edits['1-2'], lines(1)[2].read)
  a.book = next
  Object.assign(a, selectDoc(a, a.files[1].id))
  assert.equal(a.book.versions.length, 0)
  Object.assign(a, selectDoc(a, next.id))
  assert.deepEqual(a.book, next)
})
test('draft uses reading order, first reading is immutable', () => {
  const b = account(0).book
  b.edits['1-2'] = 'كَلِمة'
  assert.equal(publication(b, 1).rows[2].text, 'كَلِمة')
  assert.equal(publication(b, 1, true).rows[2].text, lines(1)[2].read)
  assert.equal(publication(b, 0).text, '')
})
