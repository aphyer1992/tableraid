import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import React from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

const server = await createServer({ server: { middlewareMode: true }, appType: 'custom', logLevel: 'silent' })
const { default: DamageMeter } = await server.ssrLoadModule('/src/components/DamageMeter.jsx')
after(() => server.close())

function render(modeKey, heroes) {
  globalThis.localStorage = { getItem: () => JSON.stringify({ modeKey }) }
  return renderToStaticMarkup(React.createElement(DamageMeter, { meter: { heroes }, round: 2 }))
}

test('damage done compares each hero and the total against expected damage', () => {
  const html = render('damage_done', [
    { name: 'Above', damage_done: 35, expected_damage: 30 },
    { name: 'Below', damage_done: 20, expected_damage: 40 },
    { name: 'Blocked', damage_done: 0, expected_damage: 1 },
    { name: 'No baseline', damage_done: 3, expected_damage: 0 },
  ])
  for (const text of ['35 (+17%)', '20 (-50%)', '0 (-100%)', '3 (—)', 'Total 58 (-18%)']) {
    assert.ok(html.includes(text), text)
  }
})

test('damage taken uses its own expectation, even when every attack is blocked', () => {
  let html = render('damage_taken', [{ name: 'Hero', damage_taken: 3, expected_damage_taken: 6 }])
  assert.ok(html.includes('3 (-50%)'))
  assert.ok(html.includes('Total 3 (-50%)'))
  html = render('damage_taken', [{ name: 'Hero', damage_taken: 0, expected_damage_taken: 1 }])
  assert.ok(html.includes('0 (-100%)'))
  assert.ok(!html.includes('Nothing yet.'))
})

test('equal expected damage is zero percent and other views retain their format', () => {
  let html = render('damage_done', [{ name: 'Hero', damage_done: 5, expected_damage: 5 }])
  assert.ok(html.includes('5 (0%)'))
  html = render('healing_done', [{ name: 'Healer', healing_done: 5 }])
  assert.ok(html.includes('5 (2.5/rd, 100%)'))
  assert.ok(!html.includes('Difference from expected damage'))
})
