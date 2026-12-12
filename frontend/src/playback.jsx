// Plays back the ordered animation steps the server returns with each action
// (see combat_trace.py / api/serializers.py serialize_trace_step).
//
// Every step carries the board + hero panel as they stood right after that
// moment, so playback is just "show step i's board, with step i's overlay
// (dice / streak / slide / banner) on top", then move on. No game logic here.

import { useState, useEffect, useLayoutEffect, useCallback, useRef } from 'react'

// Default pace: 1 = normal, 0.5 = twice as fast. usePlayback(pace) overrides it.
const PACE = 1

const STEP_MS = {
  banner: 1100,
  attack: 420,
  defense: 1000,
  hp: 650,
  heal: 650,
  spawn: 450,
  aoe: 600,
}
const MOVE_MS_PER_SQUARE = 115

function partDuration(step) {
  if (step.kind === 'move') return Math.max(1, step.path.length - 1) * MOVE_MS_PER_SQUARE + 80
  return STEP_MS[step.kind] ?? 300
}

// A beat = one or more parts shown at once over one board.
function beatDuration(beat, pace) {
  return Math.max(...beat.parts.map(partDuration)) * pace
}

// Within a simultaneous group, play every attack at once, then every set of
// dice, then every HP change, then any knockback moves, then anything else.
const GROUP_RANK = { aoe: 0, attack: 0, defense: 1, hp: 2, heal: 2, move: 3 }

function toBeats(steps) {
  const beats = []
  for (const st of steps) {
    if (st.kind !== 'group') {
      beats.push({ parts: [st], map: st.map, heroes: st.heroes })
      continue
    }
    const clusters = new Map()
    for (const sub of st.steps) {
      const r = GROUP_RANK[sub.kind] ?? 4
      if (!clusters.has(r)) clusters.set(r, [])
      clusters.get(r).push(sub)
    }
    // An area attack is drawn as one expanding ring, not a streak per target.
    const aoeSources = new Set(st.steps.filter(p => p.kind === 'aoe' && p.source).map(p => p.source.id))
    for (const r of [...clusters.keys()].sort((a, b) => a - b)) {
      const parts = clusters.get(r).filter(p => !(p.kind === 'attack' && p.source && aoeSources.has(p.source.id)))
      if (!parts.length) continue
      // Attacks and dice show the board before anyone's HP drops; HP changes
      // and moves show it after the last of them.
      const ref = r <= 1 ? parts[0] : parts[parts.length - 1]
      beats.push({ parts, map: ref.map, heroes: ref.heroes })
    }
  }
  return beats
}

export function usePlayback(pace = PACE) {
  const [pb, setPb] = useState(null) // { steps: beats, index }

  const start = useCallback((resp) => {
    const steps = resp?.steps
    setPb(steps && steps.length ? { steps: toBeats(steps), index: 0 } : null)
  }, [])
  const skip = useCallback(() => setPb(null), [])

  // Advance one step at a time.
  useEffect(() => {
    if (!pb) return
    const t = setTimeout(() => {
      setPb(p => (p && p.index + 1 < p.steps.length ? { ...p, index: p.index + 1 } : null))
    }, beatDuration(pb.steps[pb.index], pace))
    return () => clearTimeout(t)
  }, [pb, pace])

  // While playing, swallow keyboard input (capture phase, so the game's own
  // hotkeys never see it); Space / Enter / Escape skip to the end.
  const active = pb !== null
  useEffect(() => {
    if (!active) return
    const onKey = (e) => {
      if (e.ctrlKey || e.metaKey || e.altKey || e.key.startsWith('F')) return
      e.stopImmediatePropagation()
      e.preventDefault()
      if (e.key === ' ' || e.key === 'Escape' || e.key === 'Enter') setPb(null)
    }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
  }, [active])

  const step = pb ? pb.steps[pb.index] : null

  // Overlay the step's board onto the live fight state; no pending interaction
  // while playing, so nothing on the board is clickable.
  const view = useCallback(
    (fight) => (!fight || !step ? fight : { ...fight, map: step.map, heroes: step.heroes, pending_interaction: null }),
    [step],
  )

  return {
    active,
    step,
    index: pb?.index ?? 0,
    pace,
    start,
    skip,
    view,
    hiddenFigureIds: new Set((step?.parts || []).filter(p => p.kind === 'move' && p.figure).map(p => p.figure.id)),
  }
}

// ---------------------------------------------------------------------------
// Overlay
// ---------------------------------------------------------------------------

const HERO_ICONS = {
  Warrior: 'warrior', Paladin: 'paladin', Rogue: 'rogue',
  Ranger: 'ranger', Mage: 'mage', Priest: 'priest',
}

const KEYFRAMES = `
@keyframes tr-draw { to { stroke-dashoffset: 0; } }
@keyframes tr-fade-late { 0%, 70% { opacity: 1; } 100% { opacity: 0; } }
@keyframes tr-pop { 0% { transform: scale(0.2) rotate(-90deg); opacity: 0; } 70% { transform: scale(1.15) rotate(8deg); opacity: 1; } 100% { transform: scale(1) rotate(0); opacity: 1; } }
@keyframes tr-rise { 0% { transform: translate(-50%, -30%); opacity: 0; } 20% { opacity: 1; } 100% { transform: translate(-50%, -140%); opacity: 0; } }
@keyframes tr-flash { 0% { opacity: 0.65; } 100% { opacity: 0; } }
@keyframes tr-ring { 0% { transform: translate(-50%, -50%) scale(0.2); opacity: 1; } 100% { transform: translate(-50%, -50%) scale(1.3); opacity: 0; } }
@keyframes tr-aoe { 0% { transform: scale(0.05); opacity: 1; } 80% { opacity: 0.9; } 100% { transform: scale(1); opacity: 0; } }
@keyframes tr-aoe-fill { 0% { transform: scale(0.05); opacity: 0.25; } 100% { transform: scale(1); opacity: 0; } }
@keyframes tr-banner { 0% { opacity: 0; transform: translate(-50%, -8px); } 15%, 80% { opacity: 1; transform: translate(-50%, 0); } 100% { opacity: 0; } }
`

function findFigure(map, id) {
  for (const row of map.cells) for (const cell of row) for (const f of cell.figures) if (f.id === id) return f
  return null
}

export function PlaybackOverlay({ step, width, height, cellSize, onSkip, pace = PACE }) {
  const center = (p) => ({ x: (p.x + 0.5) * cellSize, y: (height - 1 - p.y + 0.5) * cellSize })
  const W = width * cellSize
  const H = height * cellSize

  return (
    <div
      onClick={onSkip}
      title="Click (or press Space) to skip"
      style={{ position: 'absolute', left: 0, top: 0, width: W, height: H, zIndex: 50, cursor: 'pointer', overflow: 'visible' }}
    >
      <style>{KEYFRAMES}</style>
      {step.parts.map((part, i) => (
        <Part key={i} part={part} map={step.map} center={center} cellSize={cellSize} W={W} H={H} pace={pace} />
      ))}
      <div style={{
        position: 'absolute', right: 4, bottom: 2, fontSize: 10, color: 'rgba(255,255,255,0.55)',
        textShadow: '0 0 2px #000', pointerEvents: 'none',
      }}>Space / click to skip</div>
    </div>
  )
}

function Part({ part, map, center, cellSize, W, H, pace }) {
  const pos = part.figure?.position
  switch (part.kind) {
    case 'move':
      return <MoveToken step={part} map={map} center={center} cellSize={cellSize} pace={pace} />
    case 'attack':
      return part.source?.position && part.target?.position ? (
        <AttackStreak from={center(part.source.position)} to={center(part.target.position)}
          color={part.color} W={W} H={H} pace={pace} />
      ) : null
    case 'aoe':
      return part.origin ? (
        <AoeRing c={center(part.origin)} radius={part.radius} cellSize={cellSize} W={W} H={H}
          color={part.color} pace={pace}
          toward={part.toward ? center(part.toward) : null} halfAngle={part.half_angle} />
      ) : null
    case 'defense':
      return pos ? <DefenseDice rolls={part.rolls} c={center(pos)} cellSize={cellSize} pace={pace} /> : null
    case 'hp':
    case 'heal':
      return pos ? <Float c={center(pos)} cellSize={cellSize} heal={part.kind === 'heal'} amount={part.amount} pace={pace} /> : null
    case 'spawn':
      return pos ? (
        <div style={{
          position: 'absolute', left: center(pos).x, top: center(pos).y, width: cellSize, height: cellSize,
          borderRadius: '50%', border: '3px solid #ffd24d', pointerEvents: 'none',
          animation: `tr-ring ${STEP_MS.spawn * pace}ms ease-out forwards`,
        }} />
      ) : null
    case 'banner':
      return (
        <div style={{
          position: 'absolute', left: '50%', top: 10, transform: 'translateX(-50%)',
          background: 'rgba(10,10,20,0.88)', color: '#f1c40f', border: '1px solid #c8a96b',
          borderRadius: 6, padding: '6px 16px', fontSize: 16, fontWeight: 700, whiteSpace: 'nowrap',
          animation: `tr-banner ${STEP_MS.banner * pace}ms ease forwards`, pointerEvents: 'none',
        }}>{part.text}</div>
      )
    default:
      return null
  }
}

function MoveToken({ step, map, center, cellSize, pace }) {
  const ref = useRef(null)
  const fig = findFigure(step.map || map, step.figure?.id) || {}
  const icon = fig.icon || HERO_ICONS[fig.name]
  const size = cellSize - 10
  const pts = step.path.map(center)

  useLayoutEffect(() => {
    const el = ref.current
    if (!el || pts.length === 0) return
    const frames = pts.map(p => ({ transform: `translate(${p.x - size / 2}px, ${p.y - size / 2}px)` }))
    const anim = el.animate(frames, {
      duration: Math.max(1, pts.length - 1) * MOVE_MS_PER_SQUARE * pace,
      easing: 'linear', fill: 'forwards',
    })
    return () => anim.cancel()
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const start = pts[0]
  return (
    <div ref={ref} style={{
      position: 'absolute', left: 0, top: 0, width: size, height: size,
      transform: `translate(${start.x - size / 2}px, ${start.y - size / 2}px)`,
      borderRadius: '50%', boxShadow: '0 0 10px rgba(255,255,255,0.5)',
      background: fig.cell_color || '#333', display: 'flex', alignItems: 'center', justifyContent: 'center',
      color: '#fff', fontSize: 12, fontWeight: 700, pointerEvents: 'none',
    }}>
      {fig.fixed_representation
        ? <span style={{ fontSize: 14 }}>{fig.fixed_representation}</span>
        : icon
        ? <img src={`/images/${icon}.png`} alt="" style={{ width: size, height: size, borderRadius: '50%' }} />
        : (fig.name || '?').slice(0, 3)}
    </div>
  )
}

// Expanding ring from the attacker out to the AOE's range (to the board's far
// corner when the range is unlimited), fading out as it arrives.
// With `toward` + `halfAngle` (a cone attack) only that arc of the ring is drawn.
function AoeRing({ c, radius, cellSize, W, H, color = '#c77dff', pace, toward = null, halfAngle = 45 }) {
  const far = Math.max(Math.hypot(c.x, c.y), Math.hypot(W - c.x, c.y), Math.hypot(c.x, H - c.y), Math.hypot(W - c.x, H - c.y))
  const r = radius == null ? far + 10 : (radius + 0.5) * cellSize
  const ms = STEP_MS.aoe * pace
  if (toward) {
    const dir = Math.atan2(toward.y - c.y, toward.x - c.x)
    const h = (halfAngle * Math.PI) / 180
    const pt = (a) => `${c.x + r * Math.cos(a)} ${c.y + r * Math.sin(a)}`
    const large = 2 * h > Math.PI ? 1 : 0
    const arc = `M ${pt(dir - h)} A ${r} ${r} 0 ${large} 1 ${pt(dir + h)}`
    const sector = `M ${c.x} ${c.y} L ${pt(dir - h)} A ${r} ${r} 0 ${large} 1 ${pt(dir + h)} Z`
    const grow = { transformOrigin: `${c.x}px ${c.y}px` }
    return (
      <svg width={W} height={H} style={{ position: 'absolute', left: 0, top: 0, pointerEvents: 'none', overflow: 'hidden' }}>
        <path d={arc} fill="none" stroke={color} strokeWidth={6} strokeLinecap="round"
          style={{ ...grow, filter: `drop-shadow(0 0 6px ${color})`, animation: `tr-aoe ${ms}ms ease-out forwards` }} />
        <path d={sector} fill={color} style={{ ...grow, animation: `tr-aoe-fill ${ms}ms ease-out forwards` }} />
      </svg>
    )
  }
  return (
    <svg width={W} height={H} style={{ position: 'absolute', left: 0, top: 0, pointerEvents: 'none', overflow: 'hidden' }}>
      <circle cx={c.x} cy={c.y} r={r} fill="none" stroke={color} strokeWidth={6}
        style={{ transformOrigin: `${c.x}px ${c.y}px`, filter: `drop-shadow(0 0 6px ${color})`,
                 animation: `tr-aoe ${ms}ms ease-out forwards` }} />
      <circle cx={c.x} cy={c.y} r={r} fill={color}
        style={{ transformOrigin: `${c.x}px ${c.y}px`, animation: `tr-aoe-fill ${ms}ms ease-out forwards` }} />
    </svg>
  )
}

function AttackStreak({ from, to, color = '#c3cad3', W, H, pace }) {
  const len = Math.hypot(to.x - from.x, to.y - from.y)
  const ms = STEP_MS.attack * pace
  return (
    <svg width={W} height={H} style={{ position: 'absolute', left: 0, top: 0, pointerEvents: 'none', overflow: 'visible' }}>
      <g style={{ animation: `tr-fade-late ${ms}ms linear forwards` }}>
        <line x1={from.x} y1={from.y} x2={to.x} y2={to.y} stroke={color} strokeWidth={9} strokeLinecap="round" opacity={0.35}
          style={{ strokeDasharray: len, strokeDashoffset: len, animation: `tr-draw ${ms * 0.55}ms ease-out forwards` }} />
        <line x1={from.x} y1={from.y} x2={to.x} y2={to.y} stroke="#fff" strokeWidth={3} strokeLinecap="round"
          style={{ strokeDasharray: len, strokeDashoffset: len, animation: `tr-draw ${ms * 0.55}ms ease-out forwards` }} />
        <circle cx={to.x} cy={to.y} r={14} fill={color} opacity={0}
          style={{ animation: `tr-flash ${ms * 0.45}ms ease-out ${ms * 0.5}ms forwards` }} />
      </g>
    </svg>
  )
}

function DefenseDice({ rolls, c, cellSize, pace }) {
  const top = c.y - cellSize / 2
  const above = top >= 26
  return (
    <div style={{
      position: 'absolute', left: c.x, top: above ? top - 3 : top + 3,
      transform: `translate(-50%, ${above ? '-100%' : '0'})`,
      display: 'flex', gap: 3, padding: 3, borderRadius: 5,
      background: 'rgba(0,0,0,0.6)', pointerEvents: 'none', whiteSpace: 'nowrap',
    }}>
      {rolls.map((r, i) => {
        const elemental = r.type === 'Elemental'
        return (
          <div key={i} title={`${r.type} defense: rolled ${r.roll}, needed ${r.target}+`} style={{
            width: 20, height: 20, borderRadius: 4,
            background: elemental ? '#2d6cdf' : '#f5f0e1',
            color: elemental ? '#fff' : '#222',
            fontSize: 13, fontWeight: 800, display: 'flex', alignItems: 'center', justifyContent: 'center',
            border: r.blocked ? '2px solid #3ddc84' : '2px solid #ff3b3b',
            boxShadow: r.blocked ? 'none' : '0 0 6px #ff3b3b',
            opacity: 0, animation: `tr-pop ${260 * pace}ms ease-out ${i * 70 * pace}ms forwards`,
          }}>{r.roll}</div>
        )
      })}
    </div>
  )
}

function Float({ c, cellSize, heal, amount, pace }) {
  const ms = STEP_MS.hp * pace
  return (
    <>
      <div style={{
        position: 'absolute', left: c.x - cellSize / 2, top: c.y - cellSize / 2, width: cellSize, height: cellSize,
        background: heal ? '#3ddc84' : '#ff2d2d', opacity: 0, pointerEvents: 'none',
        animation: `tr-flash ${ms * 0.6}ms ease-out forwards`,
      }} />
      <div style={{
        position: 'absolute', left: c.x, top: c.y, fontSize: 22, fontWeight: 900,
        color: heal ? '#5dff9d' : '#ff4d4d', textShadow: '0 0 3px #000, 0 0 3px #000',
        pointerEvents: 'none', animation: `tr-rise ${ms}ms ease-out forwards`,
      }}>{heal ? '+' : '-'}{amount}</div>
    </>
  )
}
