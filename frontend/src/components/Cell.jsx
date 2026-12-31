import { useState } from 'react'
import { tip } from './Tooltip.jsx'
import { CellInfo } from './Info.jsx'

// Hero classes are core engine content (not encounter-specific), so it's fine
// for their icon to be a static lookup here. Everything encounter-owned
// (bosses, minions, terrain, markers) instead sends its own `icon` field -
// see Figure's `icon` param and api/serializers.py's serialize_figure.
const HERO_ICONS = {
  'Warrior': 'warrior',
  'Paladin': 'paladin',
  'Rogue': 'rogue',
  'Ranger': 'ranger',
  'Mage': 'mage',
  'Priest': 'priest',
  'Shaman': 'shaman',
  'Warlock': 'warlock',
  'Voidwalker': 'voidwalker',
  'Arcanist': 'arcanist',
  'Druid': 'druid',
  'Huntress': 'huntress',
}

// In a two-player fight: this page's own heroes, and the other player's
export const teamColor = (team, seat) => (team === seat ? '#1f66c7' : '#17803a')

// By class, since a hero can be called anything
export const iconFor = (f) => f.icon || HERO_ICONS[f.archetype]

const TYPE_COLORS = {
  hero: '#1b4f8a',
  boss: '#8a1b1b',
  minion: '#4a1b8a',
  obstacle: '#555',
  marker: 'transparent',
}

const VALID_COLORS = {
  placement: 'rgba(100,180,255,0.55)',
  hero_move: 'rgba(80,220,100,0.55)',
  hero_attack: 'rgba(240,60,60,0.55)',
  choose_friendly_target: 'rgba(80,220,100,0.55)',
  bounce: 'rgba(255,220,100,0.45)',
  default: 'rgba(100,180,255,0.45)',
}

export default function Cell({ x, y, figures, isValid, pendingType, specialColor, cellSize, onClick, onMouseDown, onMouseUp, isCursor, attackHeroName, onCellAttack, moveHeroName, onCellMove, zoneColor, icons, moveCostInfo, figureNotes, seat = 0, tips = [] }) {
  // Determine background
  let bg = '#222'
  if (specialColor) bg = specialColor

  // Pick the figure with the highest rendering_priority to display.
  // Markers have priority -1; normal figures have 0+. If a cell has only a
  // marker (e.g. the Blizzard), it still gets shown.
  const mainFigure = figures.length > 0
    ? figures.reduce((best, f) =>
        (f.rendering_priority ?? 0) >= (best.rendering_priority ?? 0) ? f : best
      )
    : null

  // Terrain figures that share the cell with the main figure (e.g. hero standing in lava)
  const terrainFigures = mainFigure && (mainFigure.size ?? 1) === 1
    ? figures.filter(f => f !== mainFigure && iconFor(f))
    : []

  // Background: marker cell_color bleeds through even when a hero/boss is on top
  const markerWithColor = figures.find(f => f.type === 'marker' && f.cell_color)
  // Two players: the square shows whose hero is on it, and a marker there frames it instead
  const teamHero = figures.find(f => f.team != null)
  if (teamHero) bg = teamColor(teamHero.team, seat)
  else if (markerWithColor) bg = markerWithColor.cell_color
  else if (mainFigure?.cell_color) bg = mainFigure.cell_color
  else if (mainFigure) bg = TYPE_COLORS[mainFigure.type] || bg

  let overlayColor = null
  if (isValid) {
    overlayColor = VALID_COLORS[pendingType] || VALID_COLORS.default
  }

  // A figure bigger than a square is in every cell it covers; the bottom-left one draws it
  const across = mainFigure?.size ?? 1
  const drawsFigure = mainFigure && (across === 1 || (mainFigure.position.x === x && mainFigure.position.y === y))

  const effects = (drawsFigure && mainFigure.effects_display) || []
  const rightEffects = effects.filter(e => e.position === 'right')
  const leftEffects = effects.filter(e => e.position === 'left')

  const style = {
    width: cellSize,
    height: cellSize,
    border: '1px solid #444',
    position: 'relative',
    cursor: isValid ? 'pointer' : 'default',
    flexShrink: 0,
    background: bg,
    boxShadow: teamHero && markerWithColor ? `inset 0 0 0 3px ${markerWithColor.cell_color}` : 'none',
    userSelect: 'none',
    outline: isCursor ? '2px solid rgba(255,255,255,0.85)' : 'none',
    outlineOffset: '-2px',
  }

  return (
    <div {...tip((figures.length > 0 || tips.length > 0) && (() => <CellInfo figures={figures} figureNotes={figureNotes} tips={tips} />))}
      style={style} onClick={isValid ? onClick : undefined} onMouseDown={onMouseDown} onMouseUp={onMouseUp}>
      {/* Encounter-provided danger zone — faint tint on all hit squares */}
      {zoneColor && (
        <div style={{
          position: 'absolute', inset: 0,
          background: zoneColor,
          pointerEvents: 'none',
          zIndex: 1,
        }} />
      )}

      {/* Encounter-provided preview icons (e.g. a hazard's next-move warning) */}
      {icons && icons.length > 0 && (
        <div style={{
          position: 'absolute', inset: 0,
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          pointerEvents: 'none',
          zIndex: 2,
        }}>
          {icons.map((icon, i) => (
            <img
              key={i}
              src={`/images/${icon.image}.png`}
              alt=""
              style={{
                width: 36, height: 36,
                borderRadius: '50%',
                opacity: icon.opacity,
                position: i > 0 ? 'absolute' : 'relative',
              }}
            />
          ))}
        </div>
      )}

      {/* Valid-choice overlay */}
      {overlayColor && (
        <div style={{
          position: 'absolute', inset: 0,
          // Framed rather than tinted when a player's hero is here, to keep the square's own color
          ...(teamHero ? { boxShadow: `inset 0 0 0 3px ${overlayColor.replace(/[\d.]+\)$/, '1)')}` } : { background: overlayColor }),
          pointerEvents: 'none',
          zIndex: across > 1 ? 4 : 'auto',
        }} />
      )}

      {/* Move cost / hazard preview (any choice that moves a hero: moves, Vanish, fleeing) */}
      {isValid && moveCostInfo && (
        <div style={{
          position: 'absolute', top: 1, left: 1,
          fontSize: 9, lineHeight: 1.1, fontWeight: 700,
          color: '#fff', textShadow: '0 0 2px #000, 0 0 2px #000',
          pointerEvents: 'none', zIndex: 5,
        }}>
          {moveCostInfo.move_cost}
          {moveCostInfo.hazard_damage > 0 && (
            <span style={{ color: '#ff8080' }}> ⚠{moveCostInfo.hazard_damage}</span>
          )}
        </div>
      )}

      {/* Figure info */}
      {drawsFigure && (
        <div style={{
          position: 'absolute', left: 0, bottom: 0, width: across * cellSize - 2, height: across * cellSize - 2,
          zIndex: across > 1 ? 3 : 'auto',
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          flexDirection: 'column',
          color: '#fff',
          fontSize: 11,
          fontWeight: 700,
          lineHeight: 1.2,
          textAlign: 'center',
          pointerEvents: 'none',
        }}>
          {mainFigure.fixed_representation
            ? <span style={{ fontSize: 14 }}>{mainFigure.fixed_representation}</span>
            : iconFor(mainFigure)
            ? <>
                <img
                  src={`/images/${iconFor(mainFigure)}.png`}
                  alt={mainFigure.name}
                  style={{
                    width: terrainFigures.length ? 36 : 50 * across,
                    height: terrainFigures.length ? 36 : 50 * across,
                    borderRadius: '50%',
                    display: 'block',
                    position: 'relative',
                    zIndex: 2,
                  }}
                />
                {terrainFigures.length > 0 && <div style={{ display: 'flex', marginTop: -6, position: 'relative', zIndex: 1 }}>{terrainFigures.map(terrain => (
                  <img
                    key={terrain.id}
                    src={`/images/${iconFor(terrain)}.png`}
                    alt={terrain.name}
                    style={{
                      width: 18,
                      height: 18,
                      borderRadius: '50%',
                      display: 'block',
                      opacity: 0.9,
                      border: '1px solid rgba(255,255,255,0.35)',
                    }}
                  />
                ))}</div>}
                {mainFigure.show_health && mainFigure.max_health > 0 && (
                  <HealthBar current={mainFigure.current_health} max={mainFigure.max_health} />
                )}
              </>
            : <>
                <span>{mainFigure.name.slice(0, 3)}</span>
                {mainFigure.show_health && mainFigure.max_health > 0 && (
                  <HealthBar current={mainFigure.current_health} max={mainFigure.max_health} />
                )}
              </>
          }
        </div>
      )}

      {/* Right effects (conditions like Burn, Bleed) */}
      {rightEffects.map((eff, i) => (
        <span key={eff.key} style={{
          position: 'absolute',
          right: 1,
          bottom: 1 + i * 13,
          fontSize: 10,
          color: eff.color,
          pointerEvents: 'none',
          lineHeight: 1,
        }}>
          {eff.icon}{eff.quantity != null ? eff.quantity : ''}
        </span>
      ))}

      {/* Left effects (Shielded, Regen, combo) */}
      {leftEffects.map((eff, i) => (
        <span key={eff.key} style={{
          position: 'absolute',
          left: 1,
          bottom: 1 + i * 13,
          fontSize: 10,
          color: eff.color,
          pointerEvents: 'none',
          lineHeight: 1,
        }}>
          {eff.icon}{eff.quantity != null ? eff.quantity : ''}
        </span>
      ))}

      {/* Move icon for activated heroes */}
      {moveHeroName && (
        <button
          onMouseDown={e => e.stopPropagation()}
          onClick={e => { e.stopPropagation(); onCellMove?.() }}
          style={{
            position: 'absolute', top: 2, left: 2,
            fontSize: 9, padding: '1px 3px', lineHeight: 1,
            background: 'rgba(30,100,30,0.85)', color: '#fff',
            borderRadius: 2, cursor: 'pointer', zIndex: 10,
            border: 'none',
          }}
          title={`Move ${moveHeroName}`}
        >↗</button>
      )}

      {/* Attack icon for activated heroes */}
      {attackHeroName && (
        <button
          onMouseDown={e => e.stopPropagation()}
          onClick={e => { e.stopPropagation(); onCellAttack?.() }}
          style={{
            position: 'absolute', top: 2, right: 2,
            fontSize: 9, padding: '1px 3px', lineHeight: 1,
            background: 'rgba(150,30,30,0.85)', color: '#fff',
            borderRadius: 2, cursor: 'pointer', zIndex: 10,
            border: 'none',
          }}
          title={`Attack with ${attackHeroName}`}
        >⚔</button>
      )}
    </div>
  )
}

function HealthBar({ current, max }) {
  const [hovered, setHovered] = useState(false)
  const pct = max > 0 ? Math.max(0, (current / max) * 100) : 0  // bosses in overtime go negative
  const color = pct > 60 ? '#4caf50' : pct > 30 ? '#ff9800' : '#f44336'
  return (
    <div
      style={{ position: 'relative', width: '80%', height: 5, background: '#333', borderRadius: 2, marginTop: 2, cursor: 'default', pointerEvents: 'auto' }}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
    >
      <div style={{ width: `${pct}%`, height: '100%', background: color, borderRadius: 2 }} />
      {hovered && (
        <div style={{
          position: 'absolute',
          bottom: 8,
          left: '50%',
          transform: 'translateX(-50%)',
          background: 'rgba(0,0,0,0.85)',
          color: '#fff',
          fontSize: 10,
          fontWeight: 700,
          padding: '2px 5px',
          borderRadius: 3,
          whiteSpace: 'nowrap',
          pointerEvents: 'none',
          zIndex: 20,
        }}>
          {current}/{max}
        </div>
      )}
    </div>
  )
}
