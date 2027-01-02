// The How to Play guide: a window over whatever is on screen, so opening it mid-fight
// changes nothing. <GuideHost /> is mounted once, in main.jsx; anything can call openGuide().
// Numbers come from /api/meta (api/reference.py), so balance changes show up by themselves.

import { useState, useEffect, useRef } from 'react'
import { api } from '../api.js'
import Encyclopedia from './Encyclopedia.jsx'
import { HeroClassInfo, blockChance, defenseLabel } from './Info.jsx'

let setOpenPage = () => {}

// target: what the encyclopedia opens at, { boss, mode }
export function openGuide(tab = 'basics', target = null) {
  setOpenPage({ tab, target })
}

const smallButton = { background: 'none', color: '#f1c40f', border: '1px solid #c8a96b', fontSize: 11, padding: '2px 8px' }

export function HelpButton({ tab, label = 'How to play' }) {
  return (
    <button onClick={() => openGuide(tab)} title="Open the guide [?]" style={smallButton}>{label}</button>
  )
}

export function EncyclopediaButton({ boss, mode, label = 'Encyclopedia' }) {
  return (
    <button onClick={() => openGuide('encyclopedia', { boss, mode })} title="Every boss's cards and loot" style={smallButton}>{label}</button>
  )
}

const TABS = [
  { id: 'basics', label: 'Quick start', Page: Basics },
  { id: 'fight', label: 'Fights in detail', Page: Fight },
  { id: 'heroes', label: 'Heroes', Page: Heroes },
  { id: 'campaign', label: 'Campaign', Page: Campaign },
  { id: 'controls', label: 'Controls', Page: Controls },
  { id: 'encyclopedia', label: 'Encyclopedia', Page: Encyclopedia },
]

export function GuideHost() {
  const [page, setPage] = useState(null) // { tab, target }, null = closed
  const [meta, setMeta] = useState(null)
  const [error, setError] = useState(null)
  const pageRef = useRef(null)
  const isOpen = page !== null
  const tab = page?.tab
  const setTab = (id) => setPage({ tab: id })
  const close = () => setPage(null)

  useEffect(() => {
    setOpenPage = setPage
    return () => { setOpenPage = () => {} }
  }, [])

  useEffect(() => {
    if (!isOpen || meta) return
    setError(null)
    api.getMeta().then(setMeta).catch(e => setError(e.message))
  }, [isOpen, meta])

  // While it's open the fight behind it must not see any keys (Escape cancels a move there).
  useEffect(() => {
    const onKey = (e) => {
      if (isOpen) {
        e.stopImmediatePropagation()
        if (e.key === 'Escape' || e.key === '?') close()
      } else if (e.key === '?' && !['INPUT', 'SELECT', 'TEXTAREA'].includes(e.target.tagName)) {
        setTab('basics')
      }
    }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
  }, [isOpen])

  // Start each page at its top, with the arrow keys scrolling it; give the keys back on closing
  useEffect(() => {
    if (!tab) return
    pageRef.current?.scrollTo(0, 0)
    pageRef.current?.focus()
  }, [tab, meta])

  if (!isOpen) return null
  const { Page } = TABS.find(t => t.id === tab) ?? TABS[0]
  return (
    <div onClick={close} style={{
      position: 'fixed', inset: 0, top: 'var(--site-bar-height, 0px)', zIndex: 900,
      background: 'rgba(0,0,0,0.7)', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16,
    }}>
      <div role="dialog" aria-modal="true" aria-label="How to play" onClick={e => e.stopPropagation()} style={{
        width: 'min(820px, 100%)', height: 'min(760px, 100%)', display: 'flex', flexDirection: 'column',
        background: '#16213e', color: '#ddd', border: '1px solid #c8a96b', borderRadius: 8, overflow: 'hidden',
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap', padding: '10px 14px', background: '#0f1a2e', borderBottom: '1px solid #333' }}>
          {TABS.map(t => (
            <button key={t.id} onClick={() => setTab(t.id)} aria-pressed={t.id === tab} style={{
              background: t.id === tab ? '#c8a96b' : '#22304f', color: t.id === tab ? '#111' : '#ddd', padding: '6px 12px',
            }}>{t.label}</button>
          ))}
          <button onClick={close} style={{ marginLeft: 'auto', background: '#444', color: '#fff', padding: '6px 12px' }}>Close</button>
        </div>
        <div ref={pageRef} tabIndex={-1} style={{ flex: 1, overflowY: 'auto', padding: '6px 24px 24px', fontSize: 14, lineHeight: 1.6, outline: 'none' }}>
          {meta ? <Page meta={meta} goTo={setTab} target={page.target} />
            : <p style={{ marginTop: 16 }}>{error ? `The guide couldn't load: ${error}` : 'Loading…'}</p>}
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Building blocks
// ---------------------------------------------------------------------------

const H = ({ children }) => <h3 style={{ color: '#f1c40f', fontSize: 16, margin: '18px 0 4px' }}>{children}</h3>
const P = ({ children }) => <p style={{ margin: '0 0 8px' }}>{children}</p>
const List = ({ children, ordered }) => {
  const Tag = ordered ? 'ol' : 'ul'
  return <Tag style={{ margin: '0 0 8px', paddingLeft: 22 }}>{children}</Tag>
}
const Key = ({ children }) => (
  <kbd style={{ background: '#0b1020', border: '1px solid #555', borderRadius: 3, padding: '1px 6px', fontSize: 12, whiteSpace: 'nowrap' }}>{children}</kbd>
)
const cell = { padding: '4px 12px 4px 0', borderBottom: '1px solid #2c3e50', verticalAlign: 'top', textAlign: 'left' }

// ---------------------------------------------------------------------------
// Pages
// ---------------------------------------------------------------------------

function Basics({ meta, goTo }) {
  const { max_energy, max_party_size } = meta.rules
  return (
    <>
      <H>The goal</H>
      <P>You lead a party of up to {max_party_size} heroes against a raid boss. You take a turn with your heroes, then the
        enemies take theirs, until the boss is dead or all your heroes are.</P>

      <H>Your turn</H>
      <List ordered>
        <li><strong>Read the enemy's card</strong> on the right. It shows what the boss will do next, so you can prepare for it.
          All cards lists everything else in its deck.</li>
        <li><strong>Activate a hero.</strong> That hero can now move once, attack once and use abilities, in any order.</li>
        <li><strong>Activate more heroes if you need them,</strong> one after another or all at once.</li>
        <li><strong>End Turn.</strong> The enemies act and the next round begins.</li>
      </List>

      <H>Energy is what you're really managing</H>
      <P>Each hero has their own energy: the yellow dots, up to {max_energy}. They get 1 back each round. It pays for two things:</P>
      <List>
        <li><strong>Activating.</strong> The first hero you activate each turn is free, the second pays 1 energy, the third 2, and so on.</li>
        <li><strong>Abilities.</strong> Most cost energy (⚡). Some use up the hero's Move or Attack for the turn instead, or as well.</li>
      </List>
      <P>So you usually don't want everyone to act every turn. Activate the heroes who matter this round and let the others save up.
        A hero sitting at full energy wastes the point they would have got back, so take turns.</P>

      <H>Damage and defense</H>
      <P>Every point of damage is rolled for separately. The target rolls a six-sided die for each one and blocks it if the roll is at least their
        defense. <strong>A lower defense number is better:</strong> 3+ blocks far more than 6+. There are two kinds of damage, Physical and
        Elemental, each with its own defense, so pick the kind your target is worse at blocking.</P>

      <H>Point at things</H>
      <P>Rest the mouse on any enemy, hero, ability or marked square to see what it is, its defenses and attack, and what it does. On
        an ability you can't use, it also says why. Press <Key>?</Key> to open this guide at any time.</P>

      <H>For your first fight</H>
      <List>
        <li>Choose Tutorial on the home screen to fight Mr. Smite with 4 heroes. After that, try a Single Encounter against Sa'el on Normal.</li>
        <li>Bring a Warrior or Paladin to take hits and a Priest to heal.</li>
        <li>Enemies go for whoever is easiest to reach. Keep your sturdy hero closest and the others further back.</li>
        <li>Undo takes back your last action or the last hero you placed, and Restart takes back the whole turn. Use them to try things out.</li>
      </List>
      <P><button onClick={() => goTo('fight')} style={{ background: '#2471a3', color: '#fff', marginTop: 8 }}>Next: fights in detail</button></P>
    </>
  )
}

function Fight({ meta }) {
  const { milestone_step } = meta.rules
  return (
    <>
      <H>What happens in a round</H>
      <List ordered>
        <li><strong>Hero turn starts.</strong> Every hero gets 1 energy back.</li>
        <li><strong>You act.</strong> Each hero can activate once, and use each ability once. A few abilities can be used without activating.</li>
        <li><strong>You end the turn.</strong> Then minions and hazards act and the boss plays the card you were shown. Point at an
          enemy to see when it acts.</li>
      </List>

      <H>Moving</H>
      <List>
        <li>Straight steps cost 1. Diagonal steps cost 1, then 2, then 1, and so on.</li>
        <li>Heroes can walk through each other but not through enemies or obstacles. You can't slip diagonally between two blocked squares.</li>
        <li>While you choose where to move, each square shows what it costs, and ⚠ shows the damage you'd risk on the way there.</li>
      </List>

      <H>Attacking</H>
      <List>
        <li>Range is counted like movement, but nothing gets in the way: heroes can shoot past allies, enemies and obstacles.</li>
        <li>An ability marked X lets you choose how much energy to put in. The more you spend, the bigger the effect.</li>
        <li>In an ability's cost, M means it uses the hero's Move and A means it uses their Attack.</li>
      </List>

      <H>Defense rolls</H>
      <P>Each point of damage that isn't blocked costs 1 HP. What 6 points of damage do on average:</P>
      <table style={{ borderCollapse: 'collapse', marginBottom: 8 }}>
        <thead><tr><th style={cell}>Defense</th><th style={cell}>Blocks on</th><th style={cell}>6 damage costs about</th></tr></thead>
        <tbody>
          {[2, 3, 4, 5, 6, 7].map(d => (
            <tr key={d}>
              <td style={cell}>{defenseLabel(d)}</td>
              <td style={cell}>{d > 6 ? 'never' : d === 6 ? '6' : `${d} to 6`}</td>
              <td style={cell}>{Math.round(6 * (1 - blockChance(d)))} HP</td>
            </tr>
          ))}
        </tbody>
      </table>
      <P>"+1 defense" always means better, so 5+ becomes 4+. Bonuses add up, but 2+ is the best there is: a roll of 1 always fails.</P>

      <H>Who enemies attack</H>
      <P>Most enemies go for the hero they can reach with the least movement. If several are equally close, a hero who is taunting is
        picked first and one who has vanished last; otherwise it's random. Taunting does not pull an enemy away from someone closer.</P>

      <H>Being knocked back</H>
      <P>A knocked back hero is pushed straight away from the attacker. For each space they can't move because of a wall, an obstacle or another
        figure, they take 1 Physical damage. Don't stand with your back to something solid.</P>

      <H>Conditions</H>
      <P>The number next to the icon is how many counters are left. The icon is shown on the figure's square.</P>
      <table style={{ borderCollapse: 'collapse', marginBottom: 8 }}>
        <tbody>
          {meta.conditions.map(c => (
            <tr key={c.key}><td style={{ ...cell, whiteSpace: 'nowrap' }}>{c.icon} <strong>{c.name}</strong></td><td style={cell}>{c.description}</td></tr>
          ))}
        </tbody>
      </table>

      <H>Winning, losing and overtime</H>
      <P>You win when the boss reaches 0 HP and lose when all your heroes are dead. Once you've won, you can end the fight or keep fighting to
        deal more damage. Every {milestone_step} damage beyond the boss's health is a new milestone, and in a campaign each one is worth more loot.
        The win is already safe: dying or resigning in overtime doesn't take it away.</P>
    </>
  )
}

function Heroes({ meta }) {
  return (
    <>
      <P><span style={{ display: 'block', marginTop: 14 }}>A party can have several heroes of the same class. Every party needs someone who can take hits and
        some way to heal.</span></P>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(320px, 1fr))', gap: 12 }}>
        {meta.hero_classes.map(h => (
          <div key={h.name} style={{ background: '#0f1a2e', border: '1px solid #2c3e50', borderRadius: 6, padding: '10px 12px', fontSize: 12, lineHeight: 1.45, display: 'flex', gap: 10 }}>
            <img src={`/images/${h.name.toLowerCase()}.png`} alt="" style={{ width: 48, height: 48, borderRadius: '50%', flexShrink: 0 }} />
            <div style={{ flex: 1 }}>
              <HeroClassInfo heroClass={h} />
              {h.pet && <div style={{ borderTop: '1px solid #333', marginTop: 8, paddingTop: 8 }}><HeroClassInfo heroClass={h.pet} /></div>}
            </div>
          </div>
        ))}
      </div>
    </>
  )
}

const linkStyle = { background: 'none', border: 'none', padding: 0, font: 'inherit', color: '#f1c40f', textDecoration: 'underline' }

function Campaign({ meta, goTo }) {
  const { base_loot_rolls, milestone_step, max_party_size, duo_base_loot_rolls, duo_milestone_percent, duo_crafted_per_week } = meta.rules
  const duoFights = meta.campaign_fights.slice(0, meta.campaign_fights.findIndex(f => !f.duo_built))
  const itemName = Object.fromEntries(meta.items.map(i => [i.id, i.name]))
  const final = meta.campaign_fights.find(f => f.final)
  const unbuilt = meta.campaign_fights.filter(f => !f.built)
  return (
    <>
      <H>The goal</H>
      <P>A campaign is one dungeon, played over many weeks. Each week your heroes fight through it from the start, collecting
        gear that makes them stronger the next time.{final && <> You win by beating {final.name}, the last fight, which only exists on Heroic.</>} Your
        score is the week you win in, so lower is better.</P>

      <H>The dungeon</H>
      <List ordered>
        {meta.campaign_fights.map(f => (
          <li key={f.id}>{f.name}{f.modes.length === 1 && <span style={{ color: '#e67e22' }}> (Heroic only)</span>}
            {!f.built && <span style={{ color: '#999' }}> (still being made)</span>}</li>
        ))}
      </List>
      {unbuilt.length > 0 && <P><strong>For now, a run stops at {unbuilt[0].name}</strong>, so a campaign can't be won yet.</P>}

      <H>A week</H>
      <List>
        <li>You get two runs a week: one on Normal and one on Heroic, which is much harder. Each starts at the first fight and keeps its own
          progress.</li>
        <li>Pick up to {max_party_size} heroes from your roster and press Confirm Party. You can change the party between fights, and
          recruit or rename heroes whenever you're at the campaign screen.</li>
        <li>Win, and that run moves on to the next fight. Lose or resign, and that run is over until next week. The other run isn't affected.</li>
        <li>Heroes who die are back for the next fight. Everyone starts each fight with full health and energy.</li>
        <li>The week ends when both runs are over, or when you press End Week. Both runs then go back to the first fight.</li>
      </List>

      <H>Loot</H>
      <List>
        <li>Beating a boss gives {base_loot_rolls} items, plus 1 for every {milestone_step} damage you deal beyond its health by fighting on in overtime.</li>
        <li>You choose who gets each item, from the heroes who won that fight. An item stays with its hero.</li>
        <li>A hero uses one item per slot (head, armor, ring and so on), and a two-handed weapon fills both hands. A new item replaces
          the one in its slot. The old one stays in their pack, and you can click it on the campaign screen to switch back.</li>
        <li><button onClick={() => goTo('encyclopedia')} style={linkStyle}>The encyclopedia</button> lists what each boss can drop.</li>
        <li>At the end of every week, win or lose, you also get one crafted item for anyone on your roster:{' '}
          {meta.craftable_items.map(id => itemName[id]).join(' or ')}.</li>
      </List>

      <H>Farming</H>
      <P>Once you've beaten a boss, you can Farm it in later weeks instead of fighting it again. It counts as beaten, and gives as many items as
        your best win against it on that difficulty. Beating a boss by a lot once therefore pays off every week after.</P>

      <H>Leaderboard</H>
      <P>Once you've beaten a boss, you can submit your campaign to the leaderboard from the campaign screen, and update it after each new boss.
        Campaigns are ranked by:</P>
      <List ordered>
        <li>The furthest boss beaten, on any difficulty.</li>
        <li>The week you first beat that boss. Earlier is better.</li>
        <li>The week you first beat the boss before it, then the one before that, and so on.</li>
        <li>The damage you dealt in overtime in that first win, starting from the furthest boss. More is better.</li>
      </List>
      <P>One-player and two-player campaigns have separate leaderboards. Anyone can watch the fights behind a score: the first win against each boss.
        A campaign imported from a save only counts if the save was exported from this site and hasn't been edited.</P>

      <H>Two players</H>
      <P>A two-player campaign is played with a friend, who joins with a link. These rules are different:</P>
      <List>
        <li>You each have your own roster, and bring the same number of heroes to every fight. A fight starts, and the week ends, when you both choose it.</li>
        <li>There is one run a week, through the fights that have a two-player version. For now that's {duoFights.map(f => f.name).join(' and ')}.</li>
        <li>A boss gives {duo_base_loot_rolls} items, plus 1 for every extra {duo_milestone_percent}% of its health you deal in overtime. {duo_crafted_per_week} items are crafted at the end of each week.</li>
        <li>You take turns with the loot: give any one item to one of your heroes, or pass. If you both pass in a row, what's left is
          thrown away. Who goes first is random the first time, and then alternates.</li>
        <li>The campaign is kept under its link. Open it again, or use Continue on the main menu, to carry on.</li>
      </List>

      <H>Keeping your campaign</H>
      <P>If you're signed in, it's saved to your account. If you're a guest, it lasts until you close the tab, so use Export Save at the
        bottom of the campaign screen to keep a copy.</P>
    </>
  )
}

function Controls() {
  const rows = [
    ['Activate a hero', 'Activate button', <><Key>Enter</Key> with the cursor on them</>],
    ['Move', 'Drag the hero, or Move / ↗, then click a square', <Key>M</Key>],
    ['Basic attack', 'Atk / ⚔, then click a target', <Key>A</Key>],
    ['Use an ability', 'Click it', 'The letter or number in [brackets]'],
    ['Choose X for an ability', 'The number box next to it', <><Key>+</Key> <Key>−</Key> or a number, then <Key>Enter</Key></>],
    ['Cancel a choice', 'Cancel', <Key>Esc</Key>],
    ['Undo the last action or hero placement', 'Undo', <Key>Backspace</Key>],
    ['Restart the turn', 'Restart', <><Key>Shift</Key> + <Key>Backspace</Key></>],
    ['End your turn', 'End Turn', <><Key>Shift</Key> + <Key>Enter</Key></>],
    ['Move the cursor', '', 'Arrow keys'],
    ['Pick the square under the cursor', 'Click it', <Key>Enter</Key>],
    ['Jump to the next hero who can act', '', <Key>Tab</Key>],
    ['Skip the animations', 'Click the board', <Key>Space</Key>],
    ['Open or close this guide', 'How to play', <Key>?</Key>],
  ]
  return (
    <>
      <P><span style={{ display: 'block', marginTop: 14 }}>Everything works with the mouse. The keyboard is quicker once you know it: move the white cursor onto a hero, then press a key.</span></P>
      <table style={{ borderCollapse: 'collapse', width: '100%' }}>
        <thead><tr><th style={cell}>To do this</th><th style={cell}>Mouse</th><th style={cell}>Keyboard</th></tr></thead>
        <tbody>{rows.map(([what, mouse, key]) => <tr key={what}><td style={cell}>{what}</td><td style={cell}>{mouse}</td><td style={cell}>{key}</td></tr>)}</tbody>
      </table>
    </>
  )
}
