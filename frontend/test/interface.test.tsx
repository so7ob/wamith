import assert from 'node:assert/strict'
import test from 'node:test'
import { readFileSync } from 'node:fs'
import { renderToStaticMarkup } from 'react-dom/server'
import { Brand, Grid, Empty } from '../src/ui'
import { allowed, resolve, routes } from '../src/routes'
import { comparePage, account, keyFor, lines, selectDoc } from '../src/data'
import { bands, distribute, shortcut } from '../src/commands'
import { mergeNotes, serialize } from '../src/notes'
test('navigation groups, children and ordering', () => {
  assert.equal(new Set(routes.map((x) => x.id)).size, 142)
  assert.equal(new Set(routes.map((x) => x.key)).size, 142)
  assert.equal(new Set(routes.map((x) => x.group)).size, 27)
  assert.equal(routes.filter((x) => x.is_tab).length, 113)
  assert.deepEqual(
    routes.filter((x) => x.is_tab && x.group === 'library').map((x) => x.key),
    ['library', 'folders', 'favorites', 'archive', 'downloadsHub', 'bin'],
  )
  for (const x of routes)
    assert(
      routes.some(
        (y) => y.is_tab && y.key === x.selected_tab && y.group === x.group,
      ),
    )
  for (const k of ['newTicket', 'ticket'])
    assert.equal(resolve(k, 0, true).selected_tab, 'support')
})
test('deep links and search share visibility', () => {
  for (const n of [0, 1, 2]) {
    for (const row of routes)
      for (const k of [row.id, row.key]) {
        const visible = n >= row.role_in_v41
        assert.equal(allowed(n, true).includes(row), visible)
        assert.equal(resolve(k, n, true).key, visible ? row.key : 'denied')
      }
  }
  assert.equal(resolve('designKit', 2, false).key, 'denied')
})
test('account and document scoping', () => {
  assert.notEqual(keyFor(0, true), keyFor(1, true))
  assert.notEqual(keyFor(0, false), keyFor(0, true))
  const a = account(0)
  assert.notEqual(a.files[0].id, account(1).files[0].id)
  a.book = { ...a.book, id: 'book', index: 7 }
  Object.assign(a, selectDoc(a, 'other'))
  assert.equal(selectDoc(a, 'book').book?.index, 7)
  assert.notEqual(lines(1)[0].id, lines(2)[0].id)
})
test('one page until the selected model is confirmed', () => {
  for (const role of [0, 1, 2]) {
    const c = comparePage(role, 8)
    assert.deepEqual(
      c.rows.map((x) => x.page),
      role ? [8, 8] : [8],
    )
    assert.equal(c.remaining, 0)
    assert.equal(c.credit, 0)
    assert.equal(comparePage(role, 8, 'unknown', true).remaining, 0)
    assert.equal(
      comparePage(role, 8, c.rows[0].model, true).remaining,
      role ? 23 : 0,
    )
  }
})
test('all command partitions cover the available actions exactly once', () => {
  for (const mode of ['both', 'orig', 'text'] as const)
    for (let w = 0; w < 600; w += 7) {
      const { visible, hidden } = distribute(mode, [w, 600 - w, w])
      const all = [
        ...bands.doc,
        ...bands.more,
        ...(mode === 'text' ? [] : bands.orig),
        ...(mode === 'orig' ? [] : bands.text),
      ]
      assert.equal(new Set(all).size, all.length)
      assert.deepEqual([...visible.flat(), ...hidden].sort(), all.sort())
    }
})
test('keyboard bindings work with a non-Latin layout', () => {
  const keyboard = {
    ctrlKey: true,
    metaKey: false,
    altKey: false,
    shiftKey: false,
    key: 'س',
    code: 'KeyS',
  }
  assert.equal(shortcut(keyboard), 'save')
  assert.equal(
    shortcut({ ...keyboard, ctrlKey: false, shiftKey: true, key: 'Enter' }),
    'up',
  )
  assert.equal(shortcut({ ...keyboard, code: 'KeyH' }), 'find')
  assert.equal(
    shortcut({ ...keyboard, ctrlKey: false, altKey: true, key: 'ArrowDown' }),
    'nextError',
  )
})
test('review import is atomic, scoped, idempotent and reversible', () => {
  const note = {
    screen: { number: '001', key: 'home' },
    id: 'example',
    comment: 'نص',
    location: { elementX: 0.5, elementY: 0.2 },
    role: { id: 0 },
  }
  const src = JSON.stringify({ format: 'wameed.review/1', notes: [note] })
  const items = mergeNotes(src, [], 0)
  const out = serialize(items)
  assert.equal(JSON.parse(out).format, 'wamith.review/1')
  assert.deepEqual(mergeNotes(out, items, 0), items)
  for (const bad of [
    '{',
    src.replace('0.5', '9'),
    src.replace('home', 'admin'),
    src.replace('wameed', 'other'),
  ])
    assert.throws(() => mergeNotes(bad, items, 0))
  assert.throws(() => mergeNotes(src, items, 1))
  assert.equal(items.length, 1)
})
test('components render labels, escaped Arabic and empty state', () => {
  assert.match(renderToStaticMarkup(<Brand small />), /symbol/)
  assert.match(renderToStaticMarkup(<Empty message="فارغ" />), /status/)
  assert.match(
    renderToStaticMarkup(<Grid cols={['اسم']} rows={[['<مثال>']]} />),
    /&lt;مثال&gt;/,
  )
})
test('standard output excludes review resources and source maps', () => {
  const normal = readFileSync('dist/standard/index.html', 'utf8')
  const review = readFileSync('dist/review/index.html', 'utf8')
  for (const marker of [
    'wamith.review',
    'wameed.review',
    '.dock{',
    'wamith-notes.json',
  ]) {
    assert.ok(review.includes(marker))
    assert.ok(!normal.includes(marker))
  }
  assert.ok(!normal.includes('sourceMappingURL='))
})

import { remaining } from '../src/commands'
import { importNotes, reviewKey } from '../src/notes'
import { pageRange, csv } from '../src/workbook'
import { examples } from '../src/scenarios'
test('visible content and commands partition each editor tab', () => {
  for (const mode of ['both', 'orig', 'text'] as const) {
    for (const [tab, actions] of Object.entries({
      editor: [],
      versions: ['conflict', 'recovery', 'original'],
      export: ['copy', 'preview', 'original'],
      whole: ['preview'],
      order: [],
      table: [],
    })) {
      for (const n of [0, 1, 2, 3, 4]) {
        const direct = new Set([...actions, ...bands.doc.slice(0, n)])
        const menu = remaining(mode, tab === 'editor', tab, direct)
        assert.ok(menu.every((id) => !direct.has(id)))
        const expected = [
          ...bands.doc,
          ...bands.more,
          ...(tab === 'editor' && mode !== 'text' ? bands.orig : []),
          ...(tab === 'editor' && mode !== 'orig' ? bands.text : []),
        ]
        assert.deepEqual([...direct, ...menu].sort(), expected.sort())
      }
    }
  }
})
test('mixed notes retain context and split by role even for a shared id, rolling back on quota', () => {
  const notes = [0, 1, 2].map((id) => ({
    screen: { number: '001', key: 'home', section: 'sample' },
    number: id + 5,
    role: { id },
    location: { elementX: 0, elementY: 1 },
    context: { activeTab: 'home', modelIndex: id },
    id: 'shared',
    comment: 'role-' + id,
  }))
  const raw = JSON.stringify({ format: 'wamith.review/1', notes })
  const draft = { comment: 'keep' }
  const seed = JSON.stringify({ draft, notes: [], originals: [] })
  const map = new Map([[reviewKey(0), seed]])
  let full = true
  const store = {
    getItem: (k: string) => map.get(k) ?? null,
    setItem: (k: string, v: string) => {
      if (full && k === reviewKey(2)) throw Error('full')
      map.set(k, v)
    },
    removeItem: (k: string) => map.delete(k),
  } as unknown as Storage
  assert.throws(() => importNotes(raw, store))
  assert.deepEqual([...map], [[reviewKey(0), seed]])
  full = false
  importNotes(raw, store)
  importNotes(raw, store)
  for (const [id, note] of notes.entries()) {
    const value = map.get(reviewKey(id))!
    const db = JSON.parse(value)
    assert.deepEqual(JSON.parse(serialize(db.notes)).notes, [note])
    assert.equal(db.originals.length, 1)
    assert.equal(value.includes('role-' + ((id + 1) % 3)), false)
    if (!id) assert.deepEqual(db.draft, draft)
  }
  const before = [...map]
  assert.throws(() => importNotes(raw.replace('"id":2', '"id":4'), store))
  assert.deepEqual([...map], before)
})
test('page selection, spreadsheet escaping and sample links', () => {
  assert.deepEqual(pageRange('١-٣، ٣,5', 6), [1, 2, 3, 5])
  for (const r of ['0', '1,9', '1-', '3-1', '1e2'])
    assert.deepEqual(pageRange(r, 6), [])
  assert.equal(csv([['=1', 'a"b']]), '\ufeff"\'=1","a""b"')
  for (const [key, [, actions]] of Object.entries(examples)) {
    assert.ok(routes.some((x) => x.key === key))
    for (const action of actions.split('|')) {
      const to = action.split('>')[1]
      if (to)
        assert.ok(
          routes.some((x) => x.key === to),
          to,
        )
    }
  }
})
