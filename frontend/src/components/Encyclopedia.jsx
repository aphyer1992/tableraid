// The encyclopedia: every boss's cards, on each difficulty, and what it can drop. It is a page
// of the guide window (Guide.jsx). Everything shown comes from /api/meta (api/reference.py).

import { useState } from 'react'
import { SLOT_LABEL } from './Info.jsx'

const CRAFTED = 'crafted'
const MODE_LABELS = { normal: 'Normal', heroic: 'Heroic', duo: 'Two players' }

export default function Encyclopedia({ meta, target }) {
  const [shown, setShown] = useState(target?.boss ?? meta.bosses[0].id) // a boss id, or CRAFTED
  const [mode, setMode] = useState(target?.mode ?? 'normal')
  const boss = meta.bosses.find(b => b.id === shown)
  const itemById = Object.fromEntries(meta.items.map(it => [it.id, it]))
  return (
    <>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, margin: '14px 0' }}>
        {[...meta.bosses, { id: CRAFTED, name: 'Crafted items' }].map(b => (
          <Choice key={b.id} chosen={b.id === shown} onClick={() => setShown(b.id)}>{b.name}</Choice>
        ))}
      </div>
      {boss
        ? <Boss boss={boss} mode={boss.cards[mode] ? mode : Object.keys(boss.cards)[0]} setMode={setMode}
            itemById={itemById} lootRolls={meta.rules.base_loot_rolls} />
        : <>
            <Note>You get one of these at random at the end of every week in a campaign, win or lose.</Note>
            <ItemList items={meta.craftable_items.map(id => itemById[id])} />
          </>}
    </>
  )
}

function Boss({ boss, mode, setMode, itemById, lootRolls }) {
  const modes = Object.keys(boss.cards)
  const sections = boss.cards[mode]
  return (
    <>
      <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
        <h2 style={{ fontSize: 20, margin: 0, marginRight: 'auto' }}>{boss.name}</h2>
        {modes.length > 1 && modes.map(m => (
          <Choice key={m} chosen={m === mode} onClick={() => setMode(m)}>{MODE_LABELS[m]}</Choice>
        ))}
      </div>
      {boss.unfinished && <Note>This fight is still being made, so its cards and loot will change.</Note>}
      {!boss.in_campaign && <Note>Not part of the campaign. You can play it {boss.tutorial ? 'from Tutorial on the home screen' : 'as a Single Encounter'}.</Note>}

      {sections.length === 0 && <><Heading>Cards</Heading><Note>None yet.</Note></>}
      {sections.map(section => (
        <section key={section.title}>
          <Heading>{section.title}</Heading>
          {section.note && <Note>{section.note}</Note>}
          <div style={grid}>
            {section.cards.map(card => (
              <div key={card.name} style={{ background: '#f8f4e3', color: '#222', border: '2px solid #c8a96b', borderRadius: 6, padding: 10, fontSize: 12, lineHeight: 1.5 }}>
                <div style={{ fontWeight: 700, fontSize: 13, marginBottom: 4 }}>
                  {card.name}{card.copies > 1 && ` (${card.copies} copies)`}
                </div>
                {card.text}
              </div>
            ))}
          </div>
        </section>
      ))}

      <Heading>Loot</Heading>
      {boss.loot.length > 0
        ? <>
            <Note>A win in the campaign gives {lootRolls} of these at random, or more if you fight on in overtime.</Note>
            <ItemList items={boss.loot.map(id => itemById[id])} />
          </>
        : <Note>{boss.in_campaign ? 'None yet.' : 'None.'}</Note>}
    </>
  )
}

function ItemList({ items }) {
  return (
    <div style={grid}>
      {items.map(it => (
        <div key={it.id} style={{ background: '#0f1a2e', border: '1px solid #6e4b1f', borderRadius: 6, padding: 10, fontSize: 12, lineHeight: 1.5 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, marginBottom: 4 }}>
            <strong style={{ color: '#f1c40f', fontSize: 13 }}>{it.name}</strong>
            <span style={{ color: '#999', whiteSpace: 'nowrap' }}>{SLOT_LABEL[it.slot]}</span>
          </div>
          {it.description}
        </div>
      ))}
    </div>
  )
}

const grid = { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(230px, 1fr))', gap: 10, alignItems: 'start' }

const Heading = ({ children }) => <h3 style={{ color: '#f1c40f', fontSize: 16, margin: '18px 0 4px' }}>{children}</h3>
const Note = ({ children }) => <p style={{ margin: '0 0 8px', fontSize: 13, color: '#aaa' }}>{children}</p>

function Choice({ chosen, onClick, children }) {
  return (
    <button onClick={onClick} aria-pressed={chosen} style={{
      background: chosen ? '#c8a96b' : '#22304f', color: chosen ? '#111' : '#ddd', padding: '4px 10px', fontSize: 12,
    }}>{children}</button>
  )
}
