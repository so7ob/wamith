import test from 'node:test'
import assert from 'node:assert/strict'
import { versionText } from '../src/Library4'

test('ordered legacy readings remain immutable and distinct from connected text', () => {
  const body = Object.freeze({
    lines: Object.freeze(['نَصٌّ A', 'B 12 بِسْمِ']),
    order: Object.freeze([1, 0]),
  })
  assert.equal(
    versionText({ provenance: 'legacy-selected', body }),
    'B 12 بِسْمِ\nنَصٌّ A',
  )
  assert.equal(
    versionText({ provenance: 'connected', body: { text: 'عربي\nEnglish' } }),
    'عربي\nEnglish',
  )
})
test('empty content is valid, incomplete content is not a draft', () => {
  const decode = (body: unknown) =>
    versionText({ provenance: 'legacy-selected', body })
  assert.equal(decode({ lines: [''], order: [0] }), '')
  assert.equal(versionText({ provenance: 'connected', body: { text: '' } }), '')
  for (const body of [
    null,
    {},
    { lines: ['a'] },
    { lines: ['a'], order: [] },
    { lines: ['a', 'b'], order: [0, 0] },
    { lines: ['a'], order: [1] },
    { lines: [null], order: [0] },
    { lines: ['x'], order: ['0'] },
    { text: 'مسودة' },
  ])
    assert.equal(decode(body), null)
})
