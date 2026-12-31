import { useState, useEffect, useRef } from 'react'

// Recount-style meter: a small floating panel over the board with per-hero bars for the
// current fight. Data comes from the server's `meter` field (combat_meter.py).

const MODES = [
  { key: 'damage_dice_rolled', label: 'Damage Dice Rolled', byLabel: 'Dice against' },
  { key: 'expected_damage', label: 'Expected Damage', byLabel: 'Expected damage to',
    description: 'Based on defense thresholds before rolls; excludes shields, overkill and roll-changing effects.' },
  { key: 'damage_done', label: 'Damage Done', byLabel: 'Damage to', expectedKey: 'expected_damage' },
  { key: 'attacks_taken', label: 'Attacks Taken', byLabel: 'Attacks from',
    description: 'Each damaging event counts once, including conditions and hazards.' },
  { key: 'physical_dice_taken', label: 'Physical Dice Taken', byLabel: 'Physical dice from' },
  { key: 'elemental_dice_taken', label: 'Elemental Dice Taken', byLabel: 'Elemental dice from' },
  { key: 'expected_damage_taken', label: 'Expected Damage Taken', byLabel: 'Expected damage from',
    description: 'Based on defense thresholds before rolls; excludes shields, overkill and roll-changing effects.' },
  { key: 'damage_taken', label: 'Damage Taken', byLabel: 'Damage from', expectedKey: 'expected_damage_taken' },
  { key: 'healing_done', label: 'Healing Done', byLabel: 'Healing on' },
  { key: 'overhealing', label: 'Overhealing', byLabel: 'Overhealing on' },
  { key: 'activations', label: 'Activations', byLabel: 'Activations by cost' },
  { key: 'activation_energy', label: 'Energy: Activating', byLabel: 'Activation energy by cost' },
  { key: 'ability_energy', label: 'Energy: Abilities', byLabel: 'Energy per ability' },
]

// Older preferences stored the selected view as an index in this order.
const LEGACY_MODE_KEYS = [
  'damage_done', 'healing_done', 'damage_taken', 'overhealing', 'activations',
  'activation_energy', 'ability_energy', 'damage_dice_rolled', 'expected_damage',
  'attacks_taken', 'physical_dice_taken', 'elemental_dice_taken', 'expected_damage_taken',
]

// WoW-ish class colours, by hero archetype name; anything else gets a fallback by position.
const CLASS_COLORS = {
  Warrior: '#c69b6d',
  Paladin: '#f48cba',
  Rogue: '#fff468',
  Ranger: '#aad372',
  Mage: '#3fc7eb',
  Priest: '#e8e8e8',
  Shaman: '#2f8bff',
  Warlock: '#8788ee',
  Arcanist: '#c08cff',
}
const FALLBACK_COLORS = ['#ff7c0a', '#a330c9', '#8788ee', '#00ff98', '#c41e3a', '#33937f']
const BREAKDOWN_COLOR = '#7a8aa6'

const STORAGE_KEY = 'tableraid.damageMeter'
const LUCK_DESCRIPTION = 'Difference from expected damage. Expected damage uses defense thresholds only; shields, overkill, direct HP loss and roll-changing effects can also affect the difference. A dash means no damage was expected.'
const DEFAULT_RIGHT = 'calc(var(--right-panel-width, 220px) + 16px)' // set by SidePanel.jsx

function loadPrefs() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY)) || {}
  } catch {
    return {}
  }
}

function heroColor(hero, index) {
  return CLASS_COLORS[hero.class] || FALLBACK_COLORS[index % FALLBACK_COLORS.length]
}

function formatValue(value) {
  return Number(value.toFixed(2)).toString()
}

function formatLuck(actual, expected) {
  if (!(expected > 0)) return '—'
  const percent = Math.round(100 * (actual - expected) / expected)
  return `${percent > 0 ? '+' : ''}${percent}%`
}

function isMeterControl(target) {
  return !!target.closest('button')
}

function Bar({ label, value, expected, showLuck, max, total, color, rounds, onClick }) {
  const pct = total > 0 ? Math.round((100 * value) / total) : 0
  const perRound = rounds > 0 ? (value / rounds).toFixed(1) : '0.0'
  return (
    <div
      onClick={onClick}
      title={[onClick && 'Click for breakdown', showLuck && LUCK_DESCRIPTION].filter(Boolean).join(' ') || undefined}
      style={{
        position: 'relative', height: 18, marginBottom: 2, background: '#1b1b28',
        cursor: onClick ? 'pointer' : 'default', borderRadius: 2, overflow: 'hidden',
      }}
    >
      <div style={{
        position: 'absolute', inset: 0, width: `${max > 0 ? (100 * value) / max : 0}%`,
        background: color, opacity: 0.85, transition: 'width 0.3s',
      }} />
      <div style={{
        position: 'relative', display: 'flex', alignItems: 'center', height: '100%',
        padding: '0 5px', fontSize: 11, color: '#fff', textShadow: '0 0 2px #000, 0 0 2px #000',
        gap: 4, whiteSpace: 'nowrap',
      }}>
        <span style={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis' }}>{label}</span>
        <span>{formatValue(value)}{showLuck && ` (${formatLuck(value, expected)})`} ({perRound}/rd, {pct}%)</span>
      </div>
    </div>
  )
}

export default function DamageMeter({ meter, round }) {
  const prefs = useRef(loadPrefs()).current
  const [minimized, setMinimized] = useState(prefs.minimized ?? false)
  const [modeIdx, setModeIdx] = useState(() => {
    const key = prefs.modeKey ?? LEGACY_MODE_KEYS[prefs.modeIdx % LEGACY_MODE_KEYS.length]
    return Math.max(0, MODES.findIndex(mode => mode.key === key))
  })
  const [pos, setPos] = useState(prefs.pos ?? null)  // {left, top} once dragged; null = default corner
  const [detail, setDetail] = useState(null)  // hero name whose breakdown is shown
  const drag = useRef(null)
  const panelRef = useRef(null)

  useEffect(() => {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ minimized, modeKey: MODES[modeIdx].key, pos }))
  }, [minimized, modeIdx, pos])

  useEffect(() => {
    function onMove(e) {
      if (!drag.current) return
      const { dx, dy, w, h } = drag.current
      const game = document.getElementById('root').getBoundingClientRect()  // the window, less the site bar
      setPos({
        left: Math.min(Math.max(0, e.clientX - dx), window.innerWidth - w),
        top: Math.min(Math.max(game.top, e.clientY - dy), game.bottom - h),
      })
    }
    function onUp() { drag.current = null }
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
    return () => {
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
    }
  }, [])

  if (!meter || !meter.heroes?.length) return null

  const mode = MODES[modeIdx % MODES.length]
  const rounds = Math.max(1, round || 1)
  const placement = pos
    ? { left: pos.left, top: `max(${pos.top}px, var(--site-bar-height, 0px))` }
    : { right: DEFAULT_RIGHT, bottom: 92 }  // bottom-right of the board, clear of the boss panel and log

  function startDrag(e) {
    if (e.button !== 0 || isMeterControl(e.target)) return
    const rect = panelRef.current.getBoundingClientRect()
    drag.current = { dx: e.clientX - rect.left, dy: e.clientY - rect.top, w: rect.width, h: rect.height }
    e.preventDefault()
  }

  if (minimized) {
    return (
      <button
        onClick={() => setMinimized(false)}
        title="Show combat meter"
        style={{
          position: 'fixed', right: DEFAULT_RIGHT, bottom: 92, zIndex: 50,
          background: '#2a2238', color: '#ddd', border: '1px solid #5a4a78',
          fontSize: 12, padding: '4px 10px', boxShadow: '0 2px 6px #0008',
        }}
      >📊 Meter</button>
    )
  }

  const heroes = meter.heroes.map((h, i) => ({ ...h, color: heroColor(h, i) }))
  const detailHero = detail ? heroes.find(h => h.name === detail) : null

  let rows
  if (detailHero) {
    const by = detailHero[mode.key + '_by'] || {}
    rows = Object.entries(by).map(([name, value]) => ({ label: name, value, color: detailHero.color }))
  } else {
    rows = heroes
      .map(h => ({ label: h.name, value: h[mode.key], expected: h[mode.expectedKey], color: h.color, hero: h.name }))
      .sort((a, b) => b.value - a.value)
  }
  // With two players' heroes, leave out the ones with nothing yet: the list would cover the board
  const shown = heroes.length <= 6 ? rows : rows.filter(r => r.value > 0)
  const total = rows.reduce((s, r) => s + r.value, 0)
  const expectedTotal = detailHero
    ? detailHero[mode.expectedKey]
    : rows.reduce((s, r) => s + (r.expected ?? 0), 0)
  const max = rows.reduce((m, r) => Math.max(m, r.value), 0)

  const cycle = (d) => { setModeIdx((modeIdx + d + MODES.length) % MODES.length) }
  const headerBtn = { background: 'transparent', color: '#ccc', fontSize: 12, padding: '0 4px', lineHeight: '16px' }

  return (
    <div
      ref={panelRef}
      style={{
        position: 'fixed', ...placement, zIndex: 50, width: 270,
        background: '#10101aee', border: '1px solid #5a4a78', borderRadius: 4,
        boxShadow: '0 2px 10px #000a', userSelect: 'none',
      }}
    >
      <div
        onMouseDown={startDrag}
        onDoubleClick={e => { if (!isMeterControl(e.target)) setPos(null) }}
        title="Drag to move · double-click to snap back to the corner"
        style={{
          display: 'flex', alignItems: 'center', gap: 2, padding: '3px 4px',
          background: '#2a2238', borderBottom: '1px solid #5a4a78', cursor: 'move', fontSize: 12,
        }}
      >
        {detailHero
          ? <button onClick={() => setDetail(null)} style={headerBtn} title="Back to all heroes">↩</button>
          : <button onClick={() => cycle(-1)} style={headerBtn} title="Previous view">◀</button>}
        <span title={mode.description} style={{ flex: 1, textAlign: 'center', fontWeight: 600, color: '#eee' }}>
          {detailHero ? `${detailHero.name}: ${mode.byLabel}` : mode.label}
        </span>
        {!detailHero && <button onClick={() => cycle(1)} style={headerBtn} title="Next view">▶</button>}
        <button onClick={() => setMinimized(true)} style={headerBtn} title="Minimize">—</button>
      </div>

      <div style={{ padding: 4 }}>
        {rows.length === 0 || (total === 0 && !(mode.expectedKey && expectedTotal > 0))
          ? <div style={{ fontSize: 11, color: '#777', fontStyle: 'italic', padding: '4px 2px' }}>Nothing yet.</div>
          : shown.map(r => (
            <Bar
              key={r.label}
              label={r.label}
              value={r.value}
              expected={r.expected}
              showLuck={!!mode.expectedKey && !detailHero}
              max={max}
              total={total}
              color={detailHero ? BREAKDOWN_COLOR : r.color}
              rounds={rounds}
              onClick={!detailHero && (r.value > 0 || r.expected > 0) ? () => setDetail(r.hero) : undefined}
            />
          ))}
        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 10, color: '#888', padding: '2px 2px 0' }}>
          <span title={mode.expectedKey ? LUCK_DESCRIPTION : undefined}>
            Total {formatValue(total)}{mode.expectedKey && ` (${formatLuck(total, expectedTotal)})`}
          </span>
          <span>{rounds} round{rounds === 1 ? '' : 's'}</span>
        </div>
      </div>
    </div>
  )
}
