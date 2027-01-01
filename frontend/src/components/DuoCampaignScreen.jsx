import { useState } from 'react'
import { api } from '../api.js'
import { inviteLink } from '../duo.js'
import CampaignSetupScreen from './CampaignSetupScreen.jsx'
import { RunTrack, RUN_STATUS_TEXT, HubPanel, CurrentItems, LootNote } from './CampaignScreen.jsx'
import { CopyLink, otherPlayer } from './DuoScreens.jsx'
import { HelpButton, EncyclopediaButton } from './Guide.jsx'
import { SLOT_LABEL } from './Info.jsx'
import { SubmitScore } from './Leaderboard.jsx'

const panel = { background: '#16213e', padding: 24, borderRadius: 8, width: 520 }
// The other player's name inside a sentence
const midSentence = (name) => name.replace(/^The other player$/, 'the other player')
const small = { background: '#2c3e50', color: '#ddd', fontSize: 12, padding: '3px 10px', borderRadius: 3 }

// A two-player campaign between its fights (server: api/duo_campaign.py): picking a roster, the hub
// and the loot. `duo` is from useDuo.
export default function DuoCampaignScreen({ meta, duo, onHome, onLeaderboard }) {
  const { room, campaign } = duo
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(false)
  const mine = campaign.roster.filter(r => r.seat === room.seat)
  const theirs = campaign.roster.filter(r => r.seat !== room.seat)
  const other = otherPlayer(room)

  const send = async (request) => {
    setError(null)
    setLoading(true)
    try {
      await duo.ask(request)
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }
  const act = (action, extra) => send(seat => api.duoCampaign(seat, action, extra))
  const status = <OtherPlayer duo={duo} other={other} hasRoster={theirs.length > 0} send={send} loading={loading} />

  if (!mine.length) {
    return (
      <CampaignSetupScreen meta={meta} title="Two-Player Campaign: Build Your Roster" minHeroes={campaign.party_size}
        onStart={(archetypes, names) => act('roster', { archetypes, names })} onBack={onHome} error={error} loading={loading}>
        <p style={{ fontSize: 12, color: '#888', margin: '-8px 0 12px' }}>
          The other player picks their own. You each bring {campaign.party_size} heroes to the first fight.
        </p>
        <div style={{ marginBottom: 16 }}>{status}</div>
      </CampaignSetupScreen>
    )
  }

  // The hub's own actions, as HubPanel asks for them
  const onHubAction = (name, payload) => {
    if (name === 'select_party') act('party', payload)
    else if (name === 'add_hero') act('recruit', { archetypes: [payload.archetype], name: payload.name })
    else act(name, payload) // rename, equip
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', minHeight: 'calc(100vh - var(--site-bar-height, 0px))', gap: 16, padding: 24, background: '#0f0f1a', color: '#eee' }}>
      <h1 style={{ fontSize: 28, letterSpacing: 3, margin: 0 }}>TABLERAID — Two-Player Campaign</h1>
      <div style={{ display: 'flex', gap: 16, alignItems: 'center' }}>
        <button onClick={onHome} style={{ background: 'none', color: '#888', fontSize: 12, padding: 0 }}>← Main menu</button>
        <HelpButton tab="campaign" label="How campaigns work" />
        <EncyclopediaButton mode="duo" />
      </div>
      <div style={{ fontSize: 14, color: '#aaa' }}>
        Week <strong style={{ color: '#f1c40f', fontSize: 18 }}>{campaign.week}</strong>
      </div>
      {campaign.runs.map(run => <RunTrack key={run.mode} run={run} />)}
      <div style={{ width: 520 }}>{status}</div>

      {campaign.phase === 'hub' && (
        <>
          <HubPanel
            roster={mine}
            weekParty={campaign.week_party.filter(id => mine.some(r => r.hero_id === id))}
            maxParty={campaign.party_size}
            exactParty
            runs={campaign.runs}
            onAction={onHubAction}
            availableHeroes={meta.heroes}
            heroClasses={meta.hero_classes || []}
            loading={loading}
          >
            <Ballots campaign={campaign} seat={room.seat} otherName={other.name}
              hasParty={campaign.week_party.filter(id => mine.some(r => r.hero_id === id)).length === campaign.party_size}
              onChoose={ballot => act('ballot', { ballot })} loading={loading} />
          </HubPanel>
          {theirs.length > 0 && (
            <div style={{ width: 520 }}>
              <CurrentItems title={`${other.name}'s roster`} heroes={theirs} pendingLoot={[]} />
            </div>
          )}
        </>
      )}

      {campaign.phase === 'loot' && (
        <DuoLootPanel campaign={campaign} seat={room.seat} otherName={other.name} mine={mine} theirs={theirs}
          onTake={(item_id, hero_id) => act('take', { item_id, hero_id })} onPass={() => act('pass')} loading={loading} />
      )}

      {campaign.phase === 'finished' && (
        <div style={{ textAlign: 'center' }}>
          <div style={{ fontSize: 24, color: '#27ae60', marginBottom: 8 }}>Campaign Won! The Heart of Corruption is destroyed.</div>
          <div style={{ fontSize: 16, color: '#f1c40f' }}>Final Score: Week {campaign.week}</div>
        </div>
      )}

      <SubmitScore board="duo" code={room.code} kills={campaign.first_kills} verified={campaign.verified}
        defaultName={room.names.every(Boolean) ? room.names.join(' & ') : ''}
        submit={name => api.duoSubmitScore(duo.seat, name)} onView={onLeaderboard} />

      {error && <div style={{ color: '#f66', fontSize: 13 }}>{error}</div>}

      <div style={{ width: 520, background: '#0a0a14', borderRadius: 4, padding: '8px 12px', fontSize: 12, maxHeight: 100, overflowY: 'auto', border: '1px solid #222' }}>
        {campaign.log.slice().reverse().map((m, i) => <div key={i} style={{ color: '#aaa', lineHeight: 1.6 }}>{m}</div>)}
      </div>
      <div style={{ color: '#888', fontSize: 12, display: 'flex', gap: 8, alignItems: 'center' }}>
        This campaign is kept under its link. Open it again to carry on.
        <CopyLink code={room.code} />
      </div>
    </div>
  )
}

function OtherPlayer({ duo, other, hasRoster, send, loading }) {
  const box = { background: '#0f1a2e', borderRadius: 4, padding: 10, fontSize: 13 }
  if (duo.offline) return <div style={{ ...box, color: '#f66' }}>Connection lost. Reconnecting…</div>
  if (!other.taken) {
    return (
      <div style={box}>
        <div style={{ marginBottom: 6 }}>Send this link to the other player:</div>
        <div style={{ display: 'flex', gap: 6 }}>
          <input readOnly value={inviteLink(duo.room.code)} onFocus={e => e.target.select()}
            style={{ flex: 1, minWidth: 0, background: '#0f3460', color: '#eee', border: '1px solid #333', borderRadius: 3, padding: '3px 6px', fontSize: 12 }} />
          <CopyLink code={duo.room.code} />
        </div>
      </div>
    )
  }
  return (
    <div style={{ ...box, display: 'flex', alignItems: 'center', gap: 8 }}>
      <span style={{ flex: 1 }}>
        <span style={{ color: other.online ? '#4caf50' : '#f44336' }}>●</span>{' '}
        {other.name} {!other.online ? 'is offline.' : hasRoster ? 'is here.' : 'is picking their heroes.'}
      </span>
      {!other.online && (
        <button onClick={() => send(api.duoFreeSeat)} disabled={loading} style={small}
          title="Whoever opens the link next takes over their heroes">Let someone else take over</button>
      )}
    </div>
  )
}

// What to do next: happens once both players have chosen the same thing
function Ballots({ campaign, seat, otherName, hasParty, onChoose, loading }) {
  const run = campaign.runs[0]
  const next = run.fights[run.next_index]
  const mine = campaign.ballots[seat]
  const theirs = campaign.ballots[1 - seat]
  const options = [
    { id: 'fight', label: run.status === 'open' ? `Fight ${next.name}` : RUN_STATUS_TEXT[run.status], enabled: hasParty && run.status === 'open', color: '#922b21' },
    run.farm_rolls != null && {
      id: 'farm', label: `Farm ${next.name} (${run.farm_rolls} items)`, enabled: hasParty, color: '#7d6608',
      title: "Skip the fight: it counts as beaten again this week, with your best kill's loot",
    },
    { id: 'end_week', label: 'End Week →', enabled: true, color: '#2c3e50', title: 'Next week starts again from the first fight' },
  ].filter(Boolean)
  const theirChoice = options.find(o => o.id === theirs)
  return (
    <div style={{ marginTop: 12 }}>
      <div style={{ display: 'flex', gap: 8 }}>
        {options.map(o => {
          const chosen = mine === o.id
          const enabled = chosen || (o.enabled && !loading)
          return (
            <button key={o.id} onClick={() => onChoose(chosen ? null : o.id)} disabled={!enabled} title={o.title}
              style={{
                flex: 1, background: enabled ? o.color : '#333', color: '#fff', borderRadius: 4, padding: '9px 4px', fontSize: 12,
                border: chosen ? '2px solid #f1c40f' : theirs === o.id ? '2px dashed #f1c40f' : '2px solid transparent', opacity: enabled ? 1 : 0.5,
              }}>
              {o.label}
            </button>
          )
        })}
      </div>
      <div style={{ fontSize: 12, color: theirChoice ? '#f1c40f' : '#888', marginTop: 8, textAlign: 'center' }}>
        {theirChoice ? `${otherName} chose: ${theirChoice.label}. Choose it too to go ahead.`
          : mine ? `Waiting for ${midSentence(otherName)} to choose the same. Click again to take it back.`
            : !hasParty ? `Select ${campaign.party_size} heroes and click Confirm Party before fighting.`
              : 'It happens once you both choose the same.'}
      </div>
    </div>
  )
}

// The players take turns: give one of the items to one of your heroes, or pass
function DuoLootPanel({ campaign, seat, otherName, mine, theirs, onTake, onPass, loading }) {
  const crafted = campaign.loot_source === 'crafted'
  // Boss loot goes to the heroes who won it; crafted items to anyone
  const eligible = (heroes) => (crafted ? heroes : heroes.filter(r => campaign.week_party.includes(r.hero_id)))
  const heroes = eligible(mine)
  const [chosen, setChosen] = useState({}) // item id → hero id
  const myTurn = campaign.loot_turn === seat
  const items = campaign.pending_loot
  return (
    <div style={panel}>
      <h3 style={{ margin: '0 0 4px', fontSize: 15, color: '#f1c40f' }}>{crafted ? `New Week — Crafted Item${items.length === 1 ? '' : 's'}` : 'Victory! — Share the Loot'}</h3>
      <p style={{ fontSize: 13, color: myTurn ? '#eee' : '#aaa', margin: '0 0 16px' }}>
        {myTurn
          ? <><strong style={{ color: '#4caf50' }}>Your turn.</strong> Give an item to one of your heroes, or pass.
            {campaign.loot_passed && ` ${otherName} passed, so if you pass too, ${items.length > 1 ? 'everything left' : 'it'} is thrown away.`}</>
          : <>Waiting for {midSentence(otherName)} to take an item or pass.{campaign.loot_passed && ' You passed.'}</>}
      </p>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 14, marginBottom: 16 }}>
        {items.map((item, i) => {
          const hero = heroes.find(r => r.hero_id === chosen[item.id]) ?? heroes[0]
          return (
            <div key={i} style={{ background: '#0f1a2e', borderRadius: 4, border: '1px solid #2c3e50', padding: '10px 14px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', marginBottom: 4 }}>
                <span style={{ fontWeight: 700, color: '#f1c40f', fontSize: 14 }}>{item.name}</span>
                <span style={{ fontSize: 11, color: '#999' }}>{SLOT_LABEL[item.slot] || item.slot}</span>
              </div>
              <div style={{ fontSize: 12, color: '#aaa' }}>{item.description}</div>
              {myTurn && (
                <>
                  <div style={{ display: 'flex', gap: 8, marginTop: 10 }}>
                    <select value={hero?.hero_id} onChange={e => setChosen({ ...chosen, [item.id]: e.target.value })} disabled={loading}
                      aria-label={`Hero for ${item.name}`}
                      style={{ flex: 1, padding: '4px 8px', background: '#0f3460', color: '#eee', border: '1px solid #333', borderRadius: 4, fontSize: 13 }}>
                      {heroes.map(r => <option key={r.hero_id} value={r.hero_id}>{r.display_name}</option>)}
                    </select>
                    <button onClick={() => onTake(item.id, hero.hero_id)} disabled={loading}
                      style={{ background: '#27ae60', color: '#fff', borderRadius: 4, padding: '4px 18px', fontSize: 13 }}>Equip</button>
                  </div>
                  <LootNote item={item} hero={hero} alsoNew={[]} />
                </>
              )}
            </div>
          )
        })}
      </div>
      {myTurn && (
        <button onClick={onPass} disabled={loading}
          style={{ width: '100%', background: campaign.loot_passed ? '#7f1d1d' : '#444', color: '#fff', borderRadius: 4, padding: '9px 0', fontSize: 13, marginBottom: 16 }}>
          {campaign.loot_passed ? `Pass and throw away ${items.length > 1 ? "what's left" : 'the item'}` : 'Pass'}
        </button>
      )}
      <CurrentItems title="Your heroes' items" heroes={heroes} pendingLoot={items} />
      <CurrentItems title={`${otherName}'s heroes' items`} heroes={eligible(theirs)} pendingLoot={items} />
    </div>
  )
}
