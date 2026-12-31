import { useState } from 'react'
import { api } from '../api.js'
import { codeInAddress, inviteLink } from '../duo.js'
import { PartyBuilder } from './SetupScreen.jsx'
import { HelpButton, EncyclopediaButton } from './Guide.jsx'

const page = {
  display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
  minHeight: 'calc(100vh - var(--site-bar-height, 0px))', gap: 24, padding: 40,
}
const box = { background: '#16213e', padding: 24, borderRadius: 8, width: 460 }
const backLink = { background: 'none', color: '#888', border: 'none', cursor: 'pointer', fontSize: 12, padding: 0, marginBottom: 12 }
const button = (background) => ({ background, color: '#fff', width: '100%', padding: '10px 0', fontSize: 15 })
const small = { background: '#2c3e50', color: '#ddd', fontSize: 12, padding: '3px 10px', borderRadius: 3 }

export function CopyLink({ code, label = 'Copy link' }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(inviteLink(code))
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      window.prompt('Copy this link:', inviteLink(code))
    }
  }
  return <button onClick={copy} style={small}>{copied ? 'Copied' : label}</button>
}

// What the other player is doing, in a few words
export function otherPlayer(room) {
  const other = 1 - room.seat
  return {
    name: room.names[other] || 'The other player',
    taken: room.taken[other],
    online: room.online[other],
    ready: room.ready[other],
  }
}

// Before the fight: joining, and both players picking their parties
export function DuoLobby({ meta, duo, onBack }) {
  const { status, room } = duo
  if (status !== 'in') {
    return (
      <div style={page}>
        <div style={box}>
          <button onClick={onBack} style={backLink}>← Back</button>
          {status === 'choose' ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
              <p style={{ fontSize: 14 }}>You've already joined this two-player game in this browser.</p>
              <button onClick={() => duo.comeBack(codeInAddress())} style={button('#27ae60')}>Go back to my heroes</button>
              <button onClick={() => duo.join(codeInAddress(), null)} style={button('#2471a3')}>Join as the other player</button>
            </div>
          ) : (
            <p style={{ fontSize: 14, color: duo.error ? '#f66' : '#aaa' }}>{duo.error || 'Joining…'}</p>
          )}
        </div>
      </div>
    )
  }
  const size = meta.encounters.find(e => e.id === room.encounter).duo_party_size
  return <PartyLobby key={`${room.code} ${size}`} meta={meta} duo={duo} onBack={onBack} />
}

function PartyLobby({ meta, duo, onBack }) {
  const { room } = duo
  const encounter = meta.encounters.find(e => e.id === room.encounter)
  const bosses = meta.encounters.filter(e => e.duo)
  const size = encounter.duo_party_size
  const saved = room.parties[room.seat]
  const [party, setParty] = useState(() => saved?.heroes ?? Array.from({ length: size }, (_, i) => meta.heroes[i % meta.heroes.length]))
  const [loadout, setLoadout] = useState(() => saved?.items ?? Array.from({ length: size }, () => []))
  const [names, setNames] = useState(() => saved?.names ?? Array.from({ length: size }, () => ''))
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const other = otherPlayer(room)
  const ready = room.ready[room.seat]

  const send = async (request) => {
    setError(null)
    setBusy(true)
    try {
      await duo.ask(request)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div style={page}>
      <h1 style={{ fontSize: 36, letterSpacing: 2 }}>TABLERAID</h1>
      <div style={{ ...box, width: 560 }}>
        <button onClick={onBack} style={backLink}>← Back</button>
        <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 12 }}>
          <h2 style={{ fontSize: 18 }}>Two Players: {encounter.name}</h2>
          <div style={{ display: 'flex', gap: 6 }}>
            <HelpButton tab="heroes" label="Meet the heroes" />
            <EncyclopediaButton boss={room.encounter} mode="duo" />
          </div>
        </div>
        <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, marginBottom: 12 }}>
          Boss
          <select value={room.encounter} disabled={busy} onChange={e => { const id = e.target.value; send(seat => api.duoEncounter(seat, id)) }}
            style={{ flex: 1, background: '#0f3460', color: '#eee', border: '1px solid #333', borderRadius: 3, padding: '4px 6px', fontSize: 13 }}>
            {bosses.map(b => <option key={b.id} value={b.id}>{b.name}</option>)}
          </select>
        </label>
        <p style={{ fontSize: 13, color: '#aaa', lineHeight: 1.5, marginBottom: 12 }}>
          You each bring {size} heroes and act at the same time. Activation costs count separately for each of you, and
          the turn ends when you have both pressed End Turn.
        </p>

        <div style={{ background: '#0f1a2e', borderRadius: 4, padding: 10, marginBottom: 16, fontSize: 13 }}>
          {other.taken ? (
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span style={{ flex: 1 }}>
                {other.name} {!other.online ? 'has joined, but is offline.' : other.ready ? 'is ready.' : 'is picking heroes.'}
              </span>
              {!other.online && <button onClick={() => send(api.duoFreeSeat)} disabled={busy} style={small}>Invite someone else</button>}
            </div>
          ) : (
            <>
              <div style={{ marginBottom: 6 }}>Send this link to the other player:</div>
              <div style={{ display: 'flex', gap: 6 }}>
                <input readOnly value={inviteLink(room.code)} onFocus={e => e.target.select()}
                  style={{ flex: 1, minWidth: 0, background: '#0f3460', color: '#eee', border: '1px solid #333', borderRadius: 3, padding: '3px 6px', fontSize: 12 }} />
                <CopyLink code={room.code} />
              </div>
            </>
          )}
        </div>

        <fieldset disabled={ready || busy} style={{ border: 'none', padding: 0, margin: 0, opacity: ready ? 0.6 : 1 }}>
          <PartyBuilder meta={meta} size={size} party={party} setParty={setParty} loadout={loadout} setLoadout={setLoadout}
            names={names} setNames={setNames} />
        </fieldset>

        {error && <div style={{ color: '#f66', fontSize: 13, marginBottom: 12 }}>{error}</div>}
        <button
          onClick={() => send(seat => api.duoParty(seat, party, loadout, names, !ready))}
          disabled={busy}
          style={button(ready ? '#555' : '#27ae60')}
        >
          {ready ? 'Waiting for the other player. Click to change your party' : 'Ready'}
        </button>
      </div>
    </div>
  )
}

// Along the top during the fight: how the other player is doing, and what they're asking for
export function DuoHeader({ duo, phase, onBack, onError }) {
  const { room } = duo
  const other = otherPlayer(room)
  const theirs = (vote) => room.votes[vote]?.includes(1 - room.seat)
  const asks = [
    theirs('restart_round') && 'wants to restart the round. Press Restart to agree.',
    theirs('resign') && 'wants to resign the fight. Press Resign Fight to agree.',
    theirs('end_turn') && 'is ready to end the turn.',
    theirs('end_fight') && 'wants to end the fight.',
    theirs('continue_fight') && 'wants to keep fighting.',
  ].filter(Boolean)
  const send = (request) => duo.ask(request).catch(e => onError(e.message))

  return (
    <div style={{ background: '#0a0a14', borderBottom: '1px solid #333', padding: '4px 16px', display: 'flex', gap: 12, alignItems: 'center', fontSize: 13 }}>
      {duo.offline ? <span style={{ color: '#f66' }}>Connection lost. Reconnecting…</span> : (
        <span style={{ color: '#aaa' }}>
          <span style={{ color: other.online ? '#4caf50' : '#f44336' }}>●</span>{' '}
          {!other.taken ? 'Waiting for someone to join with your link.'
            : `${other.name} ${other.online ? asks.join(' Also ') || 'is playing.' : 'is offline.'}`}
        </span>
      )}
      <span style={{ flex: 1 }} />
      {phase === 'game_over' && <button onClick={() => send(api.duoLeaveFight)} style={{ ...small, background: '#1e6b3a' }}>{duo.campaign ? 'Back to the campaign' : 'Fight again'}</button>}
      {!other.taken ? <CopyLink code={room.code} label="Copy invite link" />
        : !other.online && !duo.offline && <button onClick={() => send(api.duoFreeSeat)} style={small}
          title="Their heroes stay in the fight. Whoever opens the link next takes them over.">Let someone else take over</button>}
      <button onClick={onBack} style={small}>Leave</button>
    </div>
  )
}
