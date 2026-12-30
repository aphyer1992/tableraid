// What the tooltips and the How to Play guide say about figures, abilities, conditions and
// items. All numbers come from the server (api/serializers.py, api/reference.py).

const PHYSICAL = '#e8b27a'
const ELEMENTAL = '#8ec9ff'
const DIM = '#999'

const DISPLAY_NAMES = { LAVA: 'Lava', ICEFALL: 'Fallen Ice' }
export const displayName = (name) => DISPLAY_NAMES[name] ?? name

// Each point of damage is blocked on a d6 roll of `def` or more
export function blockChance(def) {
  return Math.max(0, Math.min(6, 7 - def)) / 6
}

export function defenseLabel(def) {
  return def > 6 ? 'none' : `${Math.max(1, def)}+`
}

function defenseText(def) {
  const pct = Math.round(blockChance(def) * 100)
  return def > 6 ? "can't block" : `blocks ${pct}%`
}

export function damageParts(physical, elemental) {
  return [
    physical > 0 && <span key="p" style={{ color: PHYSICAL }}>{physical} Physical</span>,
    elemental > 0 && <span key="e" style={{ color: ELEMENTAL }}>{elemental} Elemental</span>,
  ].filter(Boolean).flatMap((part, i) => (i ? [' + ', part] : [part]))
}

function Title({ children, side }) {
  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, fontWeight: 700, fontSize: 13, color: '#f1c40f', marginBottom: 2 }}>
      <span>{children}</span>
      {side && <span style={{ color: '#ddd', whiteSpace: 'nowrap' }}>{side}</span>}
    </div>
  )
}

const Note = ({ children, color = '#ddd' }) => <div style={{ marginTop: 4, color }}>{children}</div>

export function StatLines({ stats }) {
  const { physical_def, elemental_def, move, base_move, attack } = stats
  return (
    <div>
      <div>Physical defense <strong style={{ color: PHYSICAL }}>{defenseLabel(physical_def)}</strong>
        <span style={{ color: DIM }}> ({defenseText(physical_def)})</span></div>
      <div>Elemental defense <strong style={{ color: ELEMENTAL }}>{defenseLabel(elemental_def)}</strong>
        <span style={{ color: DIM }}> ({defenseText(elemental_def)})</span></div>
      <div>Attack {attack
        ? <><strong>{damageParts(attack.physical, attack.elemental)}</strong>, {attack.range > 1 ? `Range ${attack.range}` : 'adjacent'}</>
        : <span style={{ color: DIM }}>none</span>}
        {attack?.note && <span style={{ color: DIM }}> ({attack.note.replace(/\.$/, '')})</span>}
      </div>
      <div>Move <strong>{move}</strong>{move !== base_move && <span style={{ color: DIM }}> (normally {base_move})</span>}</div>
    </div>
  )
}

function EffectLines({ effects }) {
  return (effects || []).map(e => (
    <Note key={e.key}>
      <strong>{e.icon} {e.name}{e.quantity != null ? ` ${e.quantity}` : ''}</strong>
      <span style={{ color: '#bbb' }}>: {e.description}</span>
    </Note>
  ))
}

function priorityNote(figure) {
  const priority = figure.stats?.targeting_priority ?? 0
  if (figure.type !== 'hero' || !priority) return null
  return priority > 0
    ? 'Taunting: enemies pick them over other heroes who are equally close.'
    : 'Hard to notice: enemies pick other heroes who are equally close.'
}

// One figure on the board. notes: what the encounter says about it (figure_notes)
export function FigureInfo({ figure, notes = [] }) {
  const priority = priorityNote(figure)
  return (
    <div>
      <Title side={figure.stats && `${figure.current_health}/${figure.max_health} HP`}>{displayName(figure.name)}</Title>
      {figure.archetype && figure.archetype !== figure.name && <div style={{ color: DIM }}>{figure.archetype}</div>}
      {figure.stats && <StatLines stats={figure.stats} />}
      {figure.hazard_damage > 0 && notes.length === 0 && (
        <div>A hero takes {damageParts(0, figure.hazard_damage)} damage each time they move onto a square like
          this. Standing still on it doesn't hurt.</div>
      )}
      {priority && <Note>{priority}</Note>}
      {notes.map((n, i) => <Note key={i}>{n}</Note>)}
      <EffectLines effects={figure.effects_display} />
    </div>
  )
}

// Everything on one square: its figures, then what the encounter says about the square
export function CellInfo({ figures, figureNotes, tips }) {
  const shown = [...figures].sort((a, b) => (b.rendering_priority ?? 0) - (a.rendering_priority ?? 0))
  const unique = shown.filter((f, i) => f.stats || shown.findIndex(o => o.name === f.name) === i)
  const sections = [
    ...unique.map(f => <FigureInfo key={f.id} figure={f} notes={figureNotes?.[f.id]} />),
    ...tips.map(t => <div key={t}>{t}</div>),
  ]
  return sections.map((s, i) => (
    <div key={i} style={i ? { borderTop: '1px solid #333', marginTop: 6, paddingTop: 6 } : undefined}>{s}</div>
  ))
}

export function abilityCost(ability) {
  if (ability.passive) return 'passive'
  const energy = ability.effective_cost ?? ability.energy_cost
  const parts = [
    ability.variable_cost ? 'X energy' : energy > 0 && `${energy} energy`,
    ability.move_cost && 'your Move',
    ability.attack_cost && 'your Attack',
  ].filter(Boolean)
  return parts.join(' + ') || 'free'
}

export function AbilityInfo({ ability, isHeroTurn = false }) {
  const blocker = isHeroTurn && !ability.passive && ability.cast_blocker
  return (
    <div>
      <Title>{ability.name}</Title>
      <div style={{ color: '#c9a3e6' }}>
        {ability.passive ? 'Always on' : `Cost: ${abilityCost(ability)}`}
        {ability.variable_cost ? ' (you choose X)' : ''}{ability.usable_off_turn ? ' · usable without activating' : ''}
      </div>
      <Note>{ability.description}</Note>
      {blocker && <Note color="#ff9d8a">{blocker}.</Note>}
    </div>
  )
}

export const SLOT_LABEL = {
  head: 'Head', armor: 'Armor', gloves: 'Gloves', boots: 'Boots',
  main_hand: 'Main Hand', off_hand: 'Off Hand', both_hands: 'Both Hands',
  amulet: 'Amulet', ring: 'Ring', cloak: 'Cloak', potion: 'Potion',
}

// A hero uses one item per slot: can't use both of these at once
export const itemsConflict = (a, b) => a.occupies.some(slot => b.occupies.includes(slot))

export function ItemLines({ items }) {
  return items.map((it, i) => (
    <Note key={i}><strong style={{ color: '#f1c40f' }}>{it.name}</strong><span style={{ color: '#bbb' }}>: {it.description}</span></Note>
  ))
}

// A hero in the fight (hero panel)
export function HeroInfo({ hero }) {
  return (
    <div>
      <Title side={`${hero.current_health}/${hero.max_health} HP`}>{hero.name}</Title>
      {hero.archetype !== hero.name && <div style={{ color: DIM }}>{hero.archetype}</div>}
      {hero.stats && <StatLines stats={hero.stats} />}
      {hero.max_energy > 0 && <div>Energy <strong>{hero.current_energy}/{hero.max_energy}</strong></div>}
      {hero.owner && <Note>Acts for free when {hero.owner} activates.</Note>}
      {hero.items?.length > 0 && <ItemLines items={hero.items} />}
    </div>
  )
}

// A hero class, from meta.hero_classes. withAbilities: also list what they can do
export function HeroClassInfo({ heroClass, withAbilities = true, items = [] }) {
  if (!heroClass) return null
  return (
    <div>
      <Title side={`${heroClass.max_health} HP`}>{heroClass.name}</Title>
      <StatLines stats={heroClass.stats} />
      {withAbilities && heroClass.abilities.map(a => (
        <Note key={a.name}><strong>{a.name}</strong> <span style={{ color: '#c9a3e6' }}>({abilityCost(a)})</span>
          <span style={{ color: '#bbb' }}>: {a.description}</span></Note>
      ))}
      <ItemLines items={items} />
    </div>
  )
}
