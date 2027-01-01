import { useState } from 'react'
import { canActivateHero } from '../heroRules.js'
import { tip } from './Tooltip.jsx'
import { teamColor } from './Cell.jsx'
import { AbilityInfo, HeroInfo, ItemLines, damageParts } from './Info.jsx'

// duo: in a two-player fight, what the server says about both players (see duo.js), else null
export default function HeroPanel({ heroes, phase, pending, dispatch, loading, undoAvailable, duo }) {
  const isHeroTurn = phase === 'hero_turn'
  const own = duo ? heroes.filter(h => h.team === duo.seat) : heroes
  const others = duo ? heroes.filter(h => h.team !== duo.seat) : []
  // What takes both players shows who has asked for it
  const asked = (vote) => (duo?.votes[vote].includes(duo.seat) ? 'you' : duo?.votes[vote].length ? 'them' : null)
  const label = (vote, text) => ({ you: `${text}: waiting…`, them: `${text} (they're ready)` })[asked(vote)] ?? text

  return (
    <div style={{ padding: '4px 6px' }}>
      {duo && <GroupTitle color={teamColor(duo.seat, duo.seat)}>Your heroes</GroupTitle>}
      {own.map(hero => (
        <HeroCard
          key={hero.name}
          hero={hero}
          isHeroTurn={isHeroTurn}
          pending={pending}
          dispatch={dispatch}
          loading={loading}
        />
      ))}

      {phase === 'placement' && (
        <button
          onClick={() => dispatch('undo')}
          disabled={loading || !undoAvailable}
          title="Take back the last hero you placed [Backspace]"
          style={{ width: '100%', marginTop: 6, background: '#8e5a00', color: '#fff', padding: '5px 0', fontSize: 12, opacity: undoAvailable ? 1 : 0.5 }}
        >
          Undo placement
        </button>
      )}

      {isHeroTurn && !pending && (
        <div style={{ display: 'flex', gap: 4, marginTop: 6 }}>
          <button
            onClick={() => dispatch('undo')}
            disabled={loading || !undoAvailable}
            title="Undo last action [Backspace]"
            style={{ flex: 1, background: '#8e5a00', color: '#fff', padding: '5px 0', fontSize: 12, opacity: undoAvailable ? 1 : 0.5 }}
          >
            Undo
          </button>
          <button
            onClick={() => dispatch('end_turn')}
            disabled={loading}
            title={asked('end_turn') === 'you' ? 'Waiting for the other player. Click to take it back.' : 'End turn [Shift+Enter]'}
            style={{ flex: 1, background: '#c0392b', color: '#fff', padding: '5px 0', fontSize: 12 }}
          >
            {label('end_turn', 'End Turn')}
          </button>
          <button
            onClick={() => dispatch('restart_round')}
            disabled={loading}
            title="Restart round [Shift+Backspace]"
            style={{ flex: 1, background: '#555', color: '#fff', padding: '5px 0', fontSize: 12 }}
          >
            {label('restart_round', 'Restart')}
          </button>
        </div>
      )}

      {duo && <GroupTitle color={teamColor(1 - duo.seat, duo.seat)}>{duo.names[1 - duo.seat] || 'The other player'}'s heroes</GroupTitle>}
      {others.map(hero => (
        <HeroCard key={hero.name} hero={hero} isHeroTurn={false} pending={null} dispatch={dispatch} loading />
      ))}
    </div>
  )
}

const GroupTitle = ({ color, children }) => (
  <div style={{ background: color, color: '#fff', borderRadius: 3, fontSize: 11, fontWeight: 700, padding: '2px 6px', margin: '8px 0 4px' }}>{children}</div>
)

// Items that hold a charge, keyed by the active_effects entry that tracks it.
// The badge glows while charged and goes dim once the charge is spent.
const ITEM_CHARGES = {
  gb_charges: {
    name: 'Glacial Bulwark',
    icon: '🛡️',
    charged: 'Charged: your next failed Physical defense roll is re-rolled.',
    spent: 'Spent: recharges when this hero next activates.',
  },
}

function ItemChargeBadges({ effects }) {
  const badges = Object.entries(ITEM_CHARGES).filter(([k]) => k in effects)
  if (!badges.length) return null
  return badges.map(([k, item]) => {
    const charged = effects[k] > 0
    return (
      <span key={k} title={`${item.name} — ${charged ? item.charged : item.spent}`} style={{
        fontSize: 10, padding: '0 4px', borderRadius: 3, whiteSpace: 'nowrap', lineHeight: '14px',
        border: charged ? '1px solid #6fd3ff' : '1px solid #444',
        background: charged ? 'rgba(111,211,255,0.18)' : 'transparent',
        boxShadow: charged ? '0 0 5px #39a7ff' : 'none',
        color: charged ? '#bfe9ff' : '#666',
        filter: charged ? 'none' : 'grayscale(1)',
      }}>{item.icon}{charged ? '❄' : ''}</span>
    )
  })
}

function HeroCard({ hero, isHeroTurn, pending, dispatch, loading }) {
  const isDead = hero.is_dead ?? hero.current_health <= 0
  const canAct = isHeroTurn && !pending && !loading && !isDead
  const activationCost = hero.activation_cost ?? 0
  const hpPct = hero.max_health > 0 ? (hero.current_health / hero.max_health) * 100 : 0
  const hpColor = hpPct > 60 ? '#4caf50' : hpPct > 30 ? '#ff9800' : '#f44336'

  const conditionText = Object.entries(hero.conditions)
    .map(([k, v]) => `${k[0]}${v}`)
    .join(' ')

  // Extra effects to show in card header (e.g. combo_points)
  const EXTRA_EFFECT_ICONS = { combo_points: '⚡', uncontrolled_power: '🔮' }
  const extraEffects = Object.entries(hero.active_effects)
    .filter(([k, v]) => EXTRA_EFFECT_ICONS[k] && v > 0)
    .map(([k, v]) => `${EXTRA_EFFECT_ICONS[k]}${v}`)
    .join(' ')

  return (
    <div style={{
      background: '#0f3460',
      border: hero.activated && !isDead ? '1px solid #f1c40f' : '1px solid #1a5276',
      boxShadow: hero.activated && !isDead ? '0 0 6px rgba(241,196,15,0.45)' : 'none',
      borderRadius: 5,
      padding: '5px 6px',
      marginBottom: 5,
      opacity: isDead || (hero.can_activate === false && !hero.activated) ? 0.5 : 1,
      filter: isDead ? 'grayscale(1)' : 'none',
    }}>
      {/* Row 1: name · hp · energy · extras */}
      <div {...tip(() => <HeroInfo hero={hero} />)} style={{ display: 'flex', alignItems: 'center', gap: 4, marginBottom: 2 }}>
        <span style={{ fontWeight: 700, fontSize: 12, minWidth: 52 }}>{hero.name}{isDead && ' 💀'}</span>
        {!hero.name.includes(hero.archetype) && <span style={{ fontSize: 11, color: '#aaa' }}>{hero.archetype}</span>}
        <span style={{ fontSize: 11, color: hpColor, whiteSpace: 'nowrap' }}>
          {hero.current_health}/{hero.max_health}
        </span>
        <div style={{ flex: 1, height: 3, background: '#333', borderRadius: 2 }}>
          <div style={{ width: `${hpPct}%`, height: '100%', background: hpColor, borderRadius: 2 }} />
        </div>
        <EnergyPips current={hero.current_energy} max={hero.max_energy} />
        {extraEffects && <span style={{ fontSize: 11, color: '#ffd700' }}>{extraEffects}</span>}
        <ItemChargeBadges effects={hero.active_effects} />
        {conditionText && <span style={{ fontSize: 10, color: '#aaa' }}>{conditionText}</span>}
      </div>

      {/* Row 2: action buttons */}
      <div style={{ display: 'flex', gap: 3, marginBottom: 4 }}>
        {isDead ? (
          <button disabled style={{ flex: 1, background: '#333', color: '#888', fontSize: 11, padding: '2px 0' }}>
            Dead
          </button>
        ) : !hero.activated ? (
          <span {...tip(() => <ActivateInfo hero={hero} cost={activationCost} isHeroTurn={isHeroTurn} />)} style={{ flex: 1, display: 'flex' }}>
            <button
              onClick={() => dispatch('activate', { hero: hero.name })}
              disabled={!canAct || !canActivateHero(hero)}
              style={{ flex: 1, background: '#2471a3', color: '#fff', fontSize: 11, padding: '2px 0' }}
            >
              Activate ({activationCost}⚡)
            </button>
          </span>
        ) : (
          <>
            <span {...tip(() => <MoveInfo hero={hero} />)} style={{ flex: 1, display: 'flex' }}>
              <button
                onClick={() => dispatch('move', { hero: hero.name })}
                disabled={!canAct || !hero.move_available}
                style={{ flex: 1, background: hero.move_available ? '#1e8449' : '#333', color: '#fff', fontSize: 11, padding: '2px 0' }}
              >
                Move
              </button>
            </span>
            <span {...tip(() => <AttackInfo hero={hero} />)} style={{ flex: 1, display: 'flex' }}>
              <button
                onClick={() => dispatch('attack', { hero: hero.name })}
                disabled={!canAct || !hero.attack_available}
                style={{ flex: 1, background: hero.attack_available ? '#922b21' : '#333', color: '#fff', fontSize: 11, padding: '2px 0' }}
              >
                Atk
              </button>
            </span>
          </>
        )}
      </div>

      {/* Row 3: ability pills */}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 3 }}>
        {hero.abilities.map((ability, idx) => (
          <AbilityPill
            key={ability.name}
            ability={ability}
            idx={idx}
            hero={hero}
            canAct={canAct}
            isHeroTurn={isHeroTurn}
            dispatch={dispatch}
          />
        ))}
      </div>

      {/* Row 4: items in use */}
      {hero.items?.length > 0 && (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '1px 8px', marginTop: 4, fontSize: 10, lineHeight: '14px', color: '#d9bd7c' }}>
          {hero.items.map((item, i) => (
            <span key={i} {...tip(<ItemLines items={[item]} />)} style={{ cursor: 'help' }}>◆ {item.name}</span>
          ))}
        </div>
      )}
    </div>
  )
}

function ActivateInfo({ hero, cost, isHeroTurn }) {
  return (
    <div>
      {hero.owner
        ? <>Activates for free, together with {hero.owner}.</>
        : <>Lets {hero.name} move, attack and use abilities this turn. Costs <strong>{cost} energy</strong>: the first
          hero you activate each turn is free, and each one after that costs 1 more than the last.</>}
      {isHeroTurn && !hero.owner && hero.activation_blocker &&
        <div style={{ marginTop: 4, color: '#ff9d8a' }}>{hero.activation_blocker}.</div>}
    </div>
  )
}

function MoveInfo({ hero }) {
  return hero.move_available
    ? <>Move up to <strong>{hero.stats?.move}</strong> spaces. Every second diagonal step costs 2. You can also drag the hero on the board.</>
    : <>{hero.name} has already used their Move this turn.</>
}

function AttackInfo({ hero }) {
  if (!hero.attack_available) return <>{hero.name} has already used their Attack this turn.</>
  const attack = hero.stats?.attack
  return attack
    ? <>Basic attack: {damageParts(attack.physical, attack.elemental)} damage to {attack.range > 1 ? `an enemy within Range ${attack.range}` : 'an adjacent enemy'}. Free.</>
    : <>Basic attack.</>
}

function EnergyPips({ current, max }) {
  return (
    <div style={{ display: 'flex', gap: 2, alignItems: 'center' }}>
      {Array.from({ length: max }, (_, i) => (
        <div key={i} style={{
          width: 6, height: 6,
          borderRadius: '50%',
          background: i < current ? '#f1c40f' : '#444',
          flexShrink: 0,
        }} />
      ))}
    </div>
  )
}

function AbilityPill({ ability, idx, hero, canAct, isHeroTurn, dispatch }) {
  const minX = ability.min_x ?? ability.energy_cost
  const maxX = ability.max_x ?? hero.current_energy
  const costDelta = ability.effective_cost - ability.energy_cost  // e.g. -1 under Mana Storm
  const [energy, setEnergy] = useState(minX)  // for X-cost abilities this is X, not energy paid
  const castable = ability.is_castable && canAct

  const info = tip(() => <AbilityInfo ability={ability} isHeroTurn={isHeroTurn} />)

  if (ability.passive) {
    return (
      <span {...info} style={{
        fontSize: 10, padding: '1px 5px', borderRadius: 3,
        background: '#222', color: '#888', fontStyle: 'italic',
      }}>
        {ability.name}
      </span>
    )
  }

  const flags = [ability.move_cost && 'M', ability.attack_cost && 'A'].filter(Boolean).join('')
  const costLabel = ability.variable_cost
    ? 'X⚡'
    : ability.effective_cost > 0 ? `${ability.effective_cost}⚡` : ''
  const hotkeyLabel = ability.hotkey ? `[${ability.hotkey}] ` : ''
  const label = `${hotkeyLabel}${ability.name}${costLabel ? ' ' + costLabel : ''}${flags ? ' ' + flags : ''}`

  const handleCast = () => {
    dispatch('cast_ability', {
      hero: hero.name,
      ability_index: idx,
      energy: ability.variable_cost ? Math.min(Math.max(energy, minX), maxX) : ability.effective_cost,
    })
  }

  return (
    <div {...info} style={{ display: 'flex', alignItems: 'center', gap: 2 }}>
      {ability.variable_cost && castable && (
        <select
          value={energy}
          onChange={e => setEnergy(Number(e.target.value))}
          onClick={e => e.stopPropagation()}
          style={{
            fontSize: 10, minWidth: 32, padding: '1px 2px',
            background: '#0f3460', color: '#eee', border: '1px solid #333', borderRadius: 3,
          }}
        >
          {Array.from(
            { length: Math.max(0, maxX - minX + 1) },
            (_, i) => minX + i
          ).map(v => {
            const cost = Math.max(0, v + costDelta)
            return <option key={v} value={v}>{cost === v ? v : `${v} (${cost}⚡)`}</option>
          })}
        </select>
      )}
      <button
        onClick={handleCast}
        disabled={!castable}
        style={{
          fontSize: 10,
          padding: '2px 5px',
          background: ability.used ? '#2a2a2a' : castable ? '#6c3483' : '#2a2a2a',
          color: castable ? '#eee' : '#aaa',
          opacity: castable ? 1 : 0.7, // still readable: players plan around what they can't use yet
          borderRadius: 3,
          whiteSpace: 'nowrap',
        }}
      >
        {label}
      </button>
    </div>
  )
}
