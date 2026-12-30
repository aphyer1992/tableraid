import { useState } from 'react'
import { tip } from './Tooltip.jsx'
import { HeroClassInfo, ItemLines, SLOT_LABEL, itemsConflict } from './Info.jsx'
import { HelpButton, EncyclopediaButton } from './Guide.jsx'

const selectStyle = {
  padding: '4px 8px', background: '#0f3460', color: '#eee',
  border: '1px solid #333', borderRadius: 4, fontSize: 13,
}

// tutorial: list the tutorial fights, which Single Encounter leaves out
export default function SetupScreen({ meta, tutorial = false, onStart, onBack, error, loading }) {
  const encounters = meta.encounters.filter(e => e.tutorial === tutorial)
  const maxSlots = Math.max(...encounters.map(e => e.party_size))
  const [encounter, setEncounter] = useState(encounters[0]?.id || '')
  const [encounterMode, setEncounterMode] = useState('normal')
  // Party is an ordered list of class names (may repeat), long enough for the biggest fight
  // listed. Only the first partySize of them are shown and sent.
  const [party, setParty] = useState(
    Array.from({ length: maxSlots }, (_, i) => encounters[0].suggested_party[i] ?? meta.heroes[i % meta.heroes.length])
  )
  // Items equipped on each party slot: a list of item ids per slot
  const [loadout, setLoadout] = useState(() => Array.from({ length: maxSlots }, () => []))

  const [names, setNames] = useState(() => Array.from({ length: maxSlots }, () => ''))

  const chosen = encounters.find(e => e.id === encounter)
  const modes = chosen?.modes || ['normal']
  const partySize = chosen?.party_size ?? maxSlots

  const chooseEncounter = (id) => {
    setEncounter(id)
    const nextModes = encounters.find(e => e.id === id)?.modes || ['normal']
    if (!nextModes.includes(encounterMode)) setEncounterMode(nextModes[0])
  }

  return (
    <div style={{
      display: 'flex', flexDirection: 'column', alignItems: 'center',
      justifyContent: 'center', minHeight: 'calc(100vh - var(--site-bar-height, 0px))', gap: 24, padding: 40,
    }}>
      <h1 style={{ fontSize: 36, letterSpacing: 2 }}>TABLERAID</h1>

      <div style={{ background: '#16213e', padding: 24, borderRadius: 8, width: 560 }}>
        {onBack && (
          <button
            onClick={onBack}
            style={{ background: 'none', color: '#888', border: 'none', cursor: 'pointer', fontSize: 12, padding: 0, marginBottom: 12 }}
          >
            ← Back
          </button>
        )}
        <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 16 }}>
          <h2 style={{ fontSize: 18 }}>{tutorial ? 'Tutorial' : 'New Game'}</h2>
          <div style={{ display: 'flex', gap: 6 }}>
            <HelpButton tab="heroes" label="Meet the heroes" />
            <EncyclopediaButton boss={encounter} mode={encounterMode} />
          </div>
        </div>

        {/* Encounter picker */}
        <label style={{ display: 'block', marginBottom: 16 }}>
          <span style={{ fontSize: 13, color: '#aaa', display: 'block', marginBottom: 4 }}>Encounter</span>
          <select
            value={encounter}
            onChange={e => chooseEncounter(e.target.value)}
            style={{ width: '100%', padding: '6px 8px', background: '#0f3460', color: '#eee', border: '1px solid #333', borderRadius: 4 }}
          >
            {encounters.filter(e => !e.experimental).map(enc => (
              <option key={enc.id} value={enc.id}>{enc.name}</option>
            ))}
            {encounters.some(e => e.experimental) && (
              <optgroup label="Experimental (not in the campaign)">
                {encounters.filter(e => e.experimental).map(enc => (
                  <option key={enc.id} value={enc.id}>{enc.name}</option>
                ))}
              </optgroup>
            )}
          </select>
        </label>

        {/* Difficulty */}
        <div style={{ marginBottom: 16 }}>
          <span style={{ fontSize: 13, color: '#aaa', display: 'block', marginBottom: 4 }}>Difficulty</span>
          <div style={{ display: 'flex', gap: 6 }}>
            {['normal', 'heroic'].map(m => {
              const available = modes.includes(m)
              const active = encounterMode === m
              return (
                <button
                  key={m}
                  onClick={() => available && setEncounterMode(m)}
                  disabled={!available}
                  title={available ? '' : 'This encounter has no ' + m + ' mode'}
                  style={{
                    flex: 1, padding: '6px 0', fontSize: 13, borderRadius: 4, cursor: available ? 'pointer' : 'default',
                    background: active ? (m === 'heroic' ? '#a04000' : '#1a5276') : '#0f1a2e',
                    color: available ? '#eee' : '#555',
                    border: active ? '1px solid #f1c40f' : '1px solid #2c3e50',
                  }}
                >
                  {m === 'heroic' ? 'Heroic' : 'Normal'}
                </button>
              )
            })}
          </div>
        </div>

        <PartyBuilder meta={meta} size={partySize} party={party} setParty={setParty} loadout={loadout} setLoadout={setLoadout}
          names={names} setNames={setNames} />

        {error && (
          <div style={{ color: '#f66', fontSize: 13, marginBottom: 12 }}>{error}</div>
        )}

        <button
          onClick={() => onStart(encounter, party.slice(0, partySize), encounterMode, loadout.slice(0, partySize), names.slice(0, partySize))}
          disabled={loading || !encounter}
          style={{ background: '#27ae60', color: '#fff', width: '100%', padding: '10px 0', fontSize: 15 }}
        >
          {loading ? 'Starting…' : 'Start Game'}
        </button>
      </div>
    </div>
  )
}

// What to call a hero; left blank, it goes by its class
export const NameInput = ({ value, onChange, label = 'Name', ...rest }) => (
  <input value={value} onChange={e => onChange(e.target.value)} placeholder="Name (optional)" aria-label={label}
    maxLength={16} style={{ ...selectStyle, width: 130, fontSize: 12 }} {...rest} />
)

// One class dropdown per slot, and the items each one uses. Shared with the two-player lobby.
export function PartyBuilder({ meta, size, party, setParty, loadout, setLoadout, names, setNames }) {
  const allItems = meta.items || []
  const itemById = Object.fromEntries(allItems.map(it => [it.id, it]))

  const setSlot = (idx, name) => {
    const next = [...party]
    next[idx] = name
    setParty(next)
  }

  // One item per slot: a new one replaces whatever it conflicts with
  const addItem = (idx, itemId) => {
    if (!itemId) return
    setLoadout(prev => prev.map((ids, i) => (
      i === idx ? [...ids.filter(id => !itemsConflict(itemById[id], itemById[itemId])), itemId] : ids)))
  }

  const removeItem = (idx, pos) => {
    setLoadout(prev => prev.map((ids, i) => (i === idx ? ids.filter((_, p) => p !== pos) : ids)))
  }

  return (
    <div style={{ marginBottom: 16 }}>
      <span style={{ fontSize: 13, color: '#aaa', display: 'block', marginBottom: 8 }}>
        Party ({size} heroes) and items
      </span>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        {party.slice(0, size).map((heroName, idx) => (
          <div key={idx} style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <div {...tip(() => <HeroClassInfo heroClass={meta.hero_classes?.find(h => h.name === heroName)} />)}
              style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span style={{ fontSize: 12, color: '#666', width: 16, textAlign: 'right' }}>{idx + 1}</span>
              <select
                value={heroName}
                onChange={e => setSlot(idx, e.target.value)}
                style={{ ...selectStyle, flex: 1 }}
              >
                {meta.heroes.map(name => (
                  <option key={name} value={name}>{name}</option>
                ))}
              </select>
              <NameInput value={names[idx]} label={`Name for hero ${idx + 1}`}
                onChange={name => setNames(names.map((n, i) => (i === idx ? name : n)))} />
              {allItems.length > 0 && (
                <select
                  value=""
                  onChange={e => addItem(idx, e.target.value)}
                  style={{ ...selectStyle, width: 150, fontSize: 12 }}
                >
                  <option value="">+ Equip item…</option>
                  {allItems.map(it => (
                    <option key={it.id} value={it.id} title={it.description}>
                      {it.name} ({SLOT_LABEL[it.slot] || it.slot})
                    </option>
                  ))}
                </select>
              )}
            </div>
            {loadout[idx].length > 0 && (
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, marginLeft: 24 }}>
                {loadout[idx].map((itemId, pos) => (
                  <span
                    key={pos}
                    {...tip(itemById[itemId] && <ItemLines items={[itemById[itemId]]} />)}
                    style={{ fontSize: 11, background: '#2c1a0e', color: '#f1c40f', border: '1px solid #6e4b1f', borderRadius: 3, padding: '1px 6px' }}
                  >
                    {itemById[itemId]?.name || itemId}
                    <button
                      onClick={() => removeItem(idx, pos)}
                      style={{ background: 'none', border: 'none', color: '#aaa', cursor: 'pointer', fontSize: 11, padding: '0 0 0 4px' }}
                    >
                      ×
                    </button>
                  </span>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}
