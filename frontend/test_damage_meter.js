import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import React from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

const server = await createServer({ server: { middlewareMode: true }, appType: 'custom', logLevel: 'silent' })
const { default: DamageMeter } = await server.ssrLoadModule('/src/components/DamageMeter.jsx')
const { default: Cell } = await server.ssrLoadModule('/src/components/Cell.jsx')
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

test('double-clicking meter controls keeps its position; double-clicking the header resets it', () => {
  const buttonTarget = { closest: selector => selector === 'button' ? {} : null }
  const headerTarget = { closest: () => null }
  function renderAfterDoubleClick(target) {
    globalThis.localStorage = { getItem: () => JSON.stringify({ modeKey: 'damage_done', pos: { left: 123, top: 100 } }) }
    let fired = false
    function Probe() {
      const meter = DamageMeter({
        meter: { heroes: [{ name: 'Hero', damage_done: 1, expected_damage: 1 }] },
        round: 1,
      })
      if (!fired) {
        fired = true
        meter.props.children[0].props.onDoubleClick({ target })
      }
      return meter
    }
    return renderToStaticMarkup(React.createElement(Probe))
  }
  assert.ok(renderAfterDoubleClick(buttonTarget).includes('left:123px'))
  // Back to the default corner, which follows the resizable right panel (DEFAULT_RIGHT in DamageMeter.jsx)
  const reset = renderAfterDoubleClick(headerTarget)
  assert.ok(!reset.includes('left:123px'))
  assert.ok(reset.includes('right:calc(var(--right-panel-width, 220px) + 16px)'))
})

test('figure health bars follow the server show_health flag', () => {
  const figure = { name: 'Blizzard', type: 'marker', current_health: 1, max_health: 1, icon: 'blizzard' }
  const cell = f => renderToStaticMarkup(React.createElement(Cell, { figures: [f], cellSize: 60 }))
  assert.ok(!cell({ ...figure, show_health: false }).includes('height:5px'))
  assert.ok(!cell({ ...figure, name: 'ICEFALL', type: 'obstacle', icon: null, show_health: false }).includes('height:5px'))
  assert.ok(cell({ ...figure, name: 'Frost Tomb', type: 'minion', show_health: true }).includes('height:5px'))
  assert.ok(!cell(figure).includes('height:5px'))  // no flag, no bar
})
