// Plays back the ordered animation steps the server returns with each action
// (see combat_trace.py / api/serializers.py serialize_trace_step).
//
// Every step carries the board + hero panel as they stood right after that
// moment, so playback is just "show step i's board, with step i's overlay
// (dice / streak / slide / banner) on top", then move on. No game logic here.

import { useState, useEffect, useLayoutEffect, useCallback, useRef } from 'react'
import { iconFor, teamColor } from './components/Cell.jsx'

// Default pace: 1 = normal, 0.5 = twice as fast. usePlayback(pace) overrides it.
const PACE = 1

const STEP_MS = {
  banner: 1100,
  attack: 420,
  line: 420,
  defense: 1000,
  defense_reroll: 1900, // a die re-rolled by an item (Glacial Bulwark): old face, spin, new face
  hp: 650,
  heal: 650,
  spawn: 450,
  aoe: 600,
}
// An AOE with several waves (Sa'el's Frost Breath) starts one every WAVE_GAP_MS, each
// taking WAVE_MS to cross, so all of them are in view together.
const WAVE_MS = 750
const WAVE_GAP_MS = 250
const MOVE_MS_PER_SQUARE = 115
// A flyover (Vari'el's Deep Breath) crosses one row in this long; each burst lasts BURST_MS.
const FLY_MS_PER_ROW = 80
const BURST_MS = 450
const flyMs = (step) => (Math.min(step.rows ?? 0, step.map?.view_window?.rows ?? Infinity) + 2 * (step.width ?? 1)) * FLY_MS_PER_ROW

function partDuration(step) {
  if (step.kind === 'move') return Math.max(1, step.path.length - 1) * MOVE_MS_PER_SQUARE + 80
  if (step.kind === 'flyover') return flyMs(step) + BURST_MS
  if (step.kind === 'aoe') return step.waves > 1 ? WAVE_MS + (step.waves - 1) * WAVE_GAP_MS : STEP_MS.aoe
  if (step.kind === 'defense' && hasReroll(step.rolls)) return STEP_MS.defense_reroll
  return STEP_MS[step.kind] ?? 300
}

const hasReroll = (rolls) => (rolls || []).some(r => r.rerolled_from != null)

// A beat = one or more parts shown at once over one board.
function beatDuration(beat, pace) {
  return Math.max(...beat.parts.map(partDuration)) * pace
}

// Within a simultaneous group, play every attack at once, then every set of
// dice, then every HP change, then any knockback moves, then anything else.
const GROUP_RANK = { flyover: 0, aoe: 0, line: 0, attack: 0, defense: 1, hp: 2, heal: 2, move: 3 }

// Who a group part is about: the figure it changes, or an attack's target.
const partFigureId = (p) => p.figure?.id ?? p.target?.id

// Within a simultaneous group the engine resolves one target at a time (hero A
// is hit, procs, is knocked back; then hero B ...), but we want to play every
// target's step at once: all attacks, then all dice, then all HP changes, then
// all slides, then whatever follows (a second set of dice, collision damage...).
// Each part gets a slot = wave * 10 + rank, the earliest slot after the previous
// part about the same figure, so each figure's own story stays in order.
// Everyone's first slide (e.g. the knockbacks) also shares one slot, so a hero
// without a Biting Cold proc isn't knocked back before the others' procs resolve.
function slotParts(parts, firstMoveSlot = 0) {
  const last = new Map()
  const moved = new Set()
  return parts.map(p => {
    const rank = GROUP_RANK[p.kind] ?? 4
    const id = partFigureId(p)
    if (id == null) return rank
    let slot = rank
    while (last.has(id) && slot <= last.get(id)) slot += 10
    if (p.kind === 'move' && !moved.has(id)) {
      moved.add(id)
      slot = Math.max(slot, firstMoveSlot)
    }
    last.set(id, slot)
    return slot
  })
}

function groupSlots(parts) {
  const slots = slotParts(parts)
  const seen = new Set()
  let firstMoveSlot = 0
  parts.forEach((p, i) => {
    const id = partFigureId(p)
    if (p.kind !== 'move' || id == null || seen.has(id)) return
    seen.add(id)
    firstMoveSlot = Math.max(firstMoveSlot, slots[i])
  })
  return slotParts(parts, firstMoveSlot)
}

// The board as it stands once every part up to `slot` has happened. The engine
// snapshots don't give us that directly (it moved hero A before hitting hero B),
// so each figure is taken from its own snapshot: the one of its part in this
// slot if it has one, else the last one before its next part (so a hero killed
// by its last part is gone afterwards), else the final board.
function compositeBoard(subs, slots, slot, before, latest) {
  const sourceFor = new Map() // figure id -> snapshot {map, heroes}
  const nameToId = new Map()
  subs.forEach((p, i) => {
    const id = partFigureId(p)
    if (id == null) return
    const name = p.figure?.name ?? p.target?.name
    if (name) nameToId.set(name, id)
    if (slots[i] === slot) sourceFor.set(id, p)
    else if (slots[i] > slot && !sourceFor.has(id)) sourceFor.set(id, i > 0 ? subs[i - 1] : before)
  })
  const snapFor = (id) => sourceFor.get(id) ?? latest
  const cells = latest.map.cells.map(row => row.map(cell => ({ ...cell, figures: [] })))
  const seen = new Set([latest.map, ...[...sourceFor.values()].map(s => s.map)])
  for (const m of seen) {
    for (const row of m.cells) for (const cell of row) for (const f of cell.figures) {
      if (snapFor(f.id).map !== m) continue
      const target = cells[cell.y]?.[cell.x]
      if (target) target.figures.push(f)
    }
  }
  const heroes = latest.heroes.map(h => {
    const id = nameToId.get(h.name)
    const src = id == null ? latest : snapFor(id)
    return src.heroes.find(x => x.name === h.name) ?? h
  })
  return { map: { ...latest.map, cells }, heroes }
}

function toBeats(steps) {
  const beats = []
  let before = null // the board just before the current step
  for (const st of steps) {
    if (st.kind !== 'group') {
      beats.push({ parts: [st], map: st.map, heroes: st.heroes })
      before = st
      continue
    }
    const subs = st.steps
    const slots = groupSlots(subs)
    const start = before ?? subs[0]
    // An area attack is drawn as one expanding ring (a line attack as one streak
    // to the line's far end), not a streak per target.
    const aoeSources = new Set(subs.filter(p => (p.kind === 'aoe' || p.kind === 'line') && p.source).map(p => p.source.id))
    for (const slot of [...new Set(slots)].sort((a, b) => a - b)) {
      const parts = subs
        .filter((p, i) => slots[i] === slot)
        .filter(p => !(p.kind === 'attack' && p.source && aoeSources.has(p.source.id)))
        .map(p => (p.kind === 'heal' && p.source && aoeSources.has(p.source.id) ? { ...p, source: null } : p))
      if (!parts.length) continue
      beats.push({ parts, ...compositeBoard(subs, slots, slot, start, st) })
    }
    before = st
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

  // Add to what's playing. A background one (the other player's action, in a two-player fight)
  // waits its turn and leaves the board usable; any other pushes the background ones aside.
  const add = useCallback((steps, background) => {
    const beats = toBeats(steps || []).map(b => ({ ...b, background }))
    if (!beats.length) return
    setPb(p => {
      if (!p) return { steps: beats, index: 0 }
      const waiting = p.steps.slice(p.index + 1).filter(b => background || !b.background)
      const next = { steps: [...p.steps.slice(0, p.index + 1), ...waiting, ...beats], index: p.index }
      return !background && p.steps[p.index].background ? { ...next, index: p.index + 1 } : next
    })
  }, [])

  // Advance one step at a time.
  const step = pb ? pb.steps[pb.index] : null
  useEffect(() => {
    if (!step) return
    const t = setTimeout(() => {
      setPb(p => (p && p.index + 1 < p.steps.length ? { ...p, index: p.index + 1 } : null))
    }, beatDuration(step, pace))
    return () => clearTimeout(t)
  }, [step, pace])

  // While playing, swallow keyboard input (capture phase, so the game's own
  // hotkeys never see it); Space / Enter / Escape skip to the end.
  const active = step !== null && !step.background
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

  // Overlay the step's board onto the live fight state; no pending interaction
  // while playing, so nothing on the board is clickable (unless it's in the background).
  const view = useCallback(
    (fight) => (!fight || !step ? fight
      : step.background ? { ...fight, map: step.map }
        : { ...fight, map: step.map, heroes: step.heroes, pending_interaction: null }),
    [step],
  )

  return {
    active,
    step,
    index: pb?.index ?? 0,
    pace,
    start,
    add,
    skip,
    view,
    hiddenFigureIds: new Set((step?.parts || []).filter(p => p.kind === 'move' && p.figure).map(p => p.figure.id)),
  }
}

// ---------------------------------------------------------------------------
// Overlay
// ---------------------------------------------------------------------------

const KEYFRAMES = `
@keyframes tr-draw { to { stroke-dashoffset: 0; } }
@keyframes tr-fade-late { 0%, 70% { opacity: 1; } 100% { opacity: 0; } }
@keyframes tr-pop { 0% { transform: scale(0.2) rotate(-90deg); opacity: 0; } 70% { transform: scale(1.15) rotate(8deg); opacity: 1; } 100% { transform: scale(1) rotate(0); opacity: 1; } }
@keyframes tr-rise { 0% { transform: translate(-50%, -30%); opacity: 0; } 20% { opacity: 1; } 100% { transform: translate(-50%, -140%); opacity: 0; } }
@keyframes tr-flash { 0% { opacity: 0.65; } 100% { opacity: 0; } }
@keyframes tr-ring { 0% { transform: translate(-50%, -50%) scale(0.2); opacity: 1; } 100% { transform: translate(-50%, -50%) scale(1.3); opacity: 0; } }
@keyframes tr-aoe { 0% { transform: scale(0.05); opacity: 1; } 80% { opacity: 0.9; } 100% { transform: scale(1); opacity: 0; } }
@keyframes tr-aoe-fill { 0% { transform: scale(0.05); opacity: 0.25; } 100% { transform: scale(1); opacity: 0; } }
@keyframes tr-reroll-spin-out { 0% { opacity: 1; transform: rotate(0) scale(1); } 100% { opacity: 0; transform: rotate(360deg) scale(0.4); } }
@keyframes tr-reroll-spin-in { 0% { opacity: 0; transform: rotate(-360deg) scale(0.4); } 70% { opacity: 1; transform: rotate(10deg) scale(1.2); } 100% { opacity: 1; transform: rotate(0) scale(1); } }
@keyframes tr-reroll-label { 0% { opacity: 0; transform: translate(-50%, 4px); } 20%, 85% { opacity: 1; transform: translate(-50%, 0); } 100% { opacity: 0; transform: translate(-50%, 0); } }
@keyframes tr-burst { 0% { transform: translate(-50%, -50%) scale(0.15); opacity: 1; } 100% { transform: translate(-50%, -50%) scale(1); opacity: 0; } }
@keyframes tr-banner { 0% { opacity: 0; transform: translate(-50%, -8px); } 15%, 80% { opacity: 1; transform: translate(-50%, 0); } 100% { opacity: 0; } }
`

function findFigure(map, id) {
  for (const row of map.cells) for (const cell of row) for (const f of cell.figures) if (f.id === id) return f
  return null
}

export function PlaybackOverlay({ step, width, height, cellSize, onSkip, pace = PACE, seat = 0 }) {
  const center = (p) => ({ x: (p.x + 0.5) * cellSize, y: (height - 1 - p.y + 0.5) * cellSize })
  const W = width * cellSize
  const H = height * cellSize

  return (
    <div
      onClick={onSkip}
      title="Click (or press Space) to skip"
      style={{ position: 'absolute', left: 0, top: 0, width: W, height: H, zIndex: 50, cursor: 'pointer', overflow: 'visible', pointerEvents: step.background ? 'none' : 'auto' }}
    >
      <style>{KEYFRAMES}</style>
      {step.parts.map((part, i) => (
        <Part key={i} part={part} map={step.map} center={center} cellSize={cellSize} W={W} H={H} pace={pace} seat={seat} />
      ))}
      {!step.background && <div style={{
        position: 'absolute', right: 4, bottom: 2, fontSize: 10, color: 'rgba(255,255,255,0.55)',
        textShadow: '0 0 2px #000', pointerEvents: 'none',
      }}>Space / click to skip</div>}
    </div>
  )
}

function Part({ part, map, center, cellSize, W, H, pace, seat }) {
  const pos = part.figure?.position
  switch (part.kind) {
    case 'move':
      return <MoveToken step={part} map={map} center={center} cellSize={cellSize} pace={pace} seat={seat} />
    case 'attack':
      return part.source?.position && part.target?.position ? (
        <AttackStreak from={center(part.source.position)} to={center(part.target.position)}
          color={part.color} W={W} H={H} pace={pace} />
      ) : null
    case 'line':
      return part.source?.position && part.to ? (
        <AttackStreak from={center(part.source.position)} to={center(part.to)}
          color={part.color} W={W} H={H} pace={pace} />
      ) : null
    case 'flyover':
      return <Flyover step={part} cellSize={cellSize} H={H} pace={pace} />
    case 'aoe':
      return part.origin ? (
        <>
          {Array.from({ length: part.waves ?? 1 }, (_, i) => (
            <AoeRing key={i} c={center(part.origin)} radius={part.radius} cellSize={cellSize} W={W} H={H}
              color={part.color} pace={pace} delay={part.waves > 1 ? i * WAVE_GAP_MS : null}
              toward={part.toward ? center(part.toward) : null} halfAngle={part.half_angle} />
          ))}
        </>
      ) : null
    case 'defense':
      return pos ? <DefenseDice rolls={part.rolls} c={center(pos)} cellSize={cellSize} pace={pace} /> : null
    case 'hp':
      return pos ? <Float c={center(pos)} cellSize={cellSize} heal={false} amount={part.amount} pace={pace} /> : null
    case 'heal':
      // A heal from another figure (Healing Word, Healing Light) draws a line from the
      // healer; area heals drop it in favour of their ring (see toBeats).
      return pos ? (
        <>
          {part.source?.position && (part.source.position.x !== pos.x || part.source.position.y !== pos.y) && (
            <AttackStreak from={center(part.source.position)} to={center(pos)} color={part.color} W={W} H={H} pace={pace} />
          )}
          <Float c={center(pos)} cellSize={cellSize} heal amount={part.amount} pace={pace} color={part.color} />
        </>
      ) : null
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

function MoveToken({ step, map, center, cellSize, pace, seat }) {
  const ref = useRef(null)
  const fig = findFigure(step.map || map, step.figure?.id) || {}
  const icon = fig.name && iconFor(fig)
  const across = fig.size ?? 1 // a 2x2 figure's path is that of its bottom-left square
  const size = across * cellSize - 10
  const team = fig.team == null ? null : teamColor(fig.team, seat) // two players: slides with its square
  const pts = step.path.map(p => center({ x: p.x + (across - 1) / 2, y: p.y + (across - 1) / 2 }))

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
      borderRadius: team ? 0 : '50%', boxShadow: `${team ? `0 0 0 5px ${team}, ` : ''}0 0 10px rgba(255,255,255,0.5)`,
      background: team || fig.cell_color || '#333', display: 'flex', alignItems: 'center', justifyContent: 'center',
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

// A large flyer that isn't on the board (Vari'el) sweeps the length of it over
// her columns, from the edge she lined up on to the other, and a fire-nova
// burst goes off on each square of the breath as she passes over its row
// (bigger and brighter where the breath hits harder). On a tall board shown in
// a scrolling window (Blazing Ramparts) she crosses just the part in view.
function Flyover({ step, cellSize, H, pace }) {
  const ref = useRef(null)
  const [view, setView] = useState(null) // [top, bottom] of the visible part of the board, in px
  const size = (step.width ?? 1) * cellSize
  const fromTop = step.side !== 'bottom'
  const [viewTop, viewBottom] = view ?? [0, H]
  const startTop = fromTop ? viewTop - size : viewBottom
  const endTop = fromTop ? viewBottom : viewTop - size
  const ms = (viewBottom - viewTop + 2 * size) / cellSize * FLY_MS_PER_ROW * pace
  const color = step.color || '#ff3b2f'

  // After layout effects, so the board has already scrolled to its window.
  useEffect(() => {
    let el = ref.current?.parentElement
    while (el && !/(auto|scroll)/.test(getComputedStyle(el).overflowY)) el = el.parentElement
    if (!el) return setView([0, H])
    const top = Math.max(0, el.scrollTop - 2) // the board's 2px border
    setView([top, Math.min(H, top + el.clientHeight)])
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  useLayoutEffect(() => {
    const el = ref.current
    if (!el || !view) return
    const anim = el.animate(
      [{ transform: `translateY(${startTop}px)` }, { transform: `translateY(${endTop}px)` }],
      { duration: ms, easing: 'linear', fill: 'forwards' },
    )
    return () => anim.cancel()
  }, [view]) // eslint-disable-line react-hooks/exhaustive-deps

  if (!view) return <div ref={ref} />
  const maxDmg = Math.max(1, ...(step.columns || []).map(c => c.damage))
  const bursts = []
  for (const { x, damage } of step.columns || []) {
    const k = damage / maxDmg
    for (let y = 0; y < (step.rows ?? 0); y++) {
      const cy = H - (y + 0.5) * cellSize
      // When her middle passes this row's middle.
      if (cy < viewTop - cellSize || cy > viewBottom + cellSize) continue // out of view
      const at = ((cy - size / 2 - startTop) / (endTop - startTop)) * ms
      const d = cellSize * (0.7 + 0.7 * k)
      bursts.push(
        <div key={`${x},${y}`} style={{
          position: 'absolute', left: (x + 0.5) * cellSize, top: cy, width: d, height: d,
          borderRadius: '50%', pointerEvents: 'none', opacity: 0,
          border: `3px solid ${color}`, boxShadow: `0 0 ${6 + 8 * k}px ${color}`,
          background: `radial-gradient(circle, rgba(255,235,140,${0.5 + 0.4 * k}) 0%, ${color} 45%, transparent 72%)`,
          animation: `tr-burst ${BURST_MS * pace}ms ease-out ${Math.max(0, at)}ms forwards`,
        }} />,
      )
    }
  }

  return (
    <>
      {bursts}
      <div ref={ref} style={{
        position: 'absolute', left: (step.left ?? 0) * cellSize, top: 0, width: size, height: size,
        transform: `translateY(${startTop}px)`, pointerEvents: 'none', zIndex: 2,
        filter: `drop-shadow(0 0 10px ${color})`,
      }}>
        {step.image
          ? <img src={`/images/${step.image}.png`} alt={step.label || ''}
              style={{ width: '100%', height: '100%', objectFit: 'cover', borderRadius: 8 }} />
          : <span style={{ color: '#fff', fontWeight: 700 }}>{step.label}</span>}
      </div>
    </>
  )
}

// Expanding ring from the attacker out to the AOE's range (to the board's far
// corner when the range is unlimited), fading out as it arrives.
// `delay`: ms before it starts, for one of an attack's several waves.
// With `toward` + `halfAngle` (a cone attack) only that arc of the ring is drawn.
function AoeRing({ c, radius, cellSize, W, H, color = '#c77dff', pace, delay = null, toward = null, halfAngle = 45 }) {
  const far = Math.max(Math.hypot(c.x, c.y), Math.hypot(W - c.x, c.y), Math.hypot(c.x, H - c.y), Math.hypot(W - c.x, H - c.y))
  let r = radius == null ? far + 10 : (radius + 0.5) * cellSize
  const timing = delay == null ? `${STEP_MS.aoe * pace}ms ease-out forwards`
    : `${WAVE_MS * pace}ms linear ${delay * pace}ms both` // both: tiny until its turn
  if (toward) {
    const dir = Math.atan2(toward.y - c.y, toward.x - c.x)
    const h = (halfAngle * Math.PI) / 180
    if (radius == null) { // only as far as the board goes in this direction
      const edge = (a) => Math.min(
        Math.cos(a) > 1e-9 ? (W - c.x) / Math.cos(a) : Math.cos(a) < -1e-9 ? -c.x / Math.cos(a) : Infinity,
        Math.sin(a) > 1e-9 ? (H - c.y) / Math.sin(a) : Math.sin(a) < -1e-9 ? -c.y / Math.sin(a) : Infinity)
      const corners = [[0, 0], [W, 0], [0, H], [W, H]].map(([x, y]) => Math.atan2(y - c.y, x - c.x))
        .filter(a => Math.cos(a - dir) >= Math.cos(h))
      r = Math.max(...[dir - h, dir + h, ...corners].map(edge))
    }
    const pt = (a) => `${c.x + r * Math.cos(a)} ${c.y + r * Math.sin(a)}`
    const large = 2 * h > Math.PI ? 1 : 0
    const arc = `M ${pt(dir - h)} A ${r} ${r} 0 ${large} 1 ${pt(dir + h)}`
    const sector = `M ${c.x} ${c.y} L ${pt(dir - h)} A ${r} ${r} 0 ${large} 1 ${pt(dir + h)} Z`
    const grow = { transformOrigin: `${c.x}px ${c.y}px` }
    return (
      <svg width={W} height={H} style={{ position: 'absolute', left: 0, top: 0, pointerEvents: 'none', overflow: 'hidden' }}>
        <path d={arc} fill="none" stroke={color} strokeWidth={6} strokeLinecap="round"
          style={{ ...grow, filter: `drop-shadow(0 0 6px ${color})`, animation: `tr-aoe ${timing}` }} />
        <path d={sector} fill={color} style={{ ...grow, animation: `tr-aoe-fill ${timing}` }} />
      </svg>
    )
  }
  return (
    <svg width={W} height={H} style={{ position: 'absolute', left: 0, top: 0, pointerEvents: 'none', overflow: 'hidden' }}>
      <circle cx={c.x} cy={c.y} r={r} fill="none" stroke={color} strokeWidth={6}
        style={{ transformOrigin: `${c.x}px ${c.y}px`, filter: `drop-shadow(0 0 6px ${color})`,
                 animation: `tr-aoe ${timing}` }} />
      <circle cx={c.x} cy={c.y} r={r} fill={color}
        style={{ transformOrigin: `${c.x}px ${c.y}px`, animation: `tr-aoe-fill ${timing}` }} />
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
  const rerollSources = [...new Set(rolls.filter(r => r.rerolled_from != null).map(r => r.reroll_source).filter(Boolean))]
  return (
    <div style={{
      position: 'absolute', left: c.x, top: above ? top - 3 : top + 3,
      transform: `translate(-50%, ${above ? '-100%' : '0'})`,
      display: 'flex', gap: 3, padding: 3, borderRadius: 5,
      background: 'rgba(0,0,0,0.6)', pointerEvents: 'none', whiteSpace: 'nowrap',
    }}>
      {rerollSources.length > 0 && (
        // e.g. "❄ Glacial Bulwark: re-roll!" over the dice, once the old die has been shown
        <div style={{
          position: 'absolute', left: '50%', [above ? 'bottom' : 'top']: '100%', marginBottom: 2, marginTop: 2,
          fontSize: 11, fontWeight: 800, color: '#bfe9ff', textShadow: '0 0 4px #39a7ff, 0 0 2px #000',
          opacity: 0, animation: `tr-reroll-label ${(STEP_MS.defense_reroll - 300) * pace}ms ease ${450 * pace}ms forwards`,
        }}>❄ {rerollSources.join(', ')}: re-roll!</div>
      )}
      {rolls.map((r, i) => (r.rerolled_from != null
        ? <RerolledDie key={i} r={r} i={i} pace={pace} />
        : <Die key={i} r={r} value={r.roll} blocked={r.blocked}
            style={{ opacity: 0, animation: `tr-pop ${260 * pace}ms ease-out ${i * 70 * pace}ms forwards` }} />
      ))}
    </div>
  )
}

function Die({ r, value, blocked, style, title }) {
  const elemental = r.type === 'Elemental'
  return (
    <div title={title ?? `${r.type} defense: rolled ${value}, needed ${r.target}+`} style={{
      width: 20, height: 20, borderRadius: 4,
      background: elemental ? '#2d6cdf' : '#f5f0e1',
      color: elemental ? '#fff' : '#222',
      fontSize: 13, fontWeight: 800, display: 'flex', alignItems: 'center', justifyContent: 'center',
      border: blocked ? '2px solid #3ddc84' : '2px solid #ff3b3b',
      boxShadow: blocked ? 'none' : '0 0 6px #ff3b3b',
      ...style,
    }}>{value}</div>
  )
}

// A die an item re-rolled: the original (failed) face pops in, spins away, and
// the new face spins in with an icy glow.
function RerolledDie({ r, i, pace }) {
  const pop = 260 * pace
  const delay = i * 70 * pace
  const hold = 650 * pace   // how long the original face stays up
  const spin = 380 * pace
  const title = `${r.type} defense: rolled ${r.rerolled_from}, re-rolled by ${r.reroll_source || 'an item'} to ${r.roll}, needed ${r.target}+`
  return (
    <div style={{ position: 'relative', width: 20, height: 20 }}>
      <div style={{ position: 'absolute', inset: 0, opacity: 0,
        animation: `tr-pop ${pop}ms ease-out ${delay}ms forwards, tr-reroll-spin-out ${spin}ms ease-in ${delay + hold}ms forwards` }}>
        <Die r={r} value={r.rerolled_from} blocked={false} title={title} />
      </div>
      <div style={{ position: 'absolute', inset: 0, opacity: 0,
        animation: `tr-reroll-spin-in ${spin * 1.3}ms ease-out ${delay + hold + spin * 0.6}ms forwards` }}>
        <Die r={r} value={r.roll} blocked={r.blocked} title={title}
          style={{ boxShadow: `0 0 8px #6fd3ff, 0 0 3px #fff${r.blocked ? '' : ', 0 0 6px #ff3b3b'}` }} />
      </div>
    </div>
  )
}

function Float({ c, cellSize, heal, amount, pace, color }) {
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
