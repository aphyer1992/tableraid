import { useState, useEffect } from 'react'
import { api } from '../api.js'
import { lastCampaign } from '../duo.js'

const MAX_NAME = 40 // as in api/leaderboard.py
const BOARDS = [{ id: 'solo', label: 'One Player' }, { id: 'duo', label: 'Two Players' }]
const MODE_LABEL = { normal: 'Normal', heroic: 'Heroic' }
const shortName = (name) => name.split(',')[0]
const overtimeText = (kill) => (kill.overtime == null ? 'overtime not recorded' : `+${kill.overtime} HP overtime`)

// The campaigns players submitted, best first (server: api/leaderboard.py)
export default function LeaderboardScreen({ board, onBoard, onWatch, onBack }) {
  const [boards, setBoards] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    api.leaderboard(lastCampaign()).then(setBoards).catch(e => setError(e.message))
  }, [])

  const rows = boards?.[board]
  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', minHeight: 'calc(100vh - var(--site-bar-height, 0px))', boxSizing: 'border-box', gap: 16, padding: 24, background: '#0f0f1a', color: '#eee' }}>
      <h1 style={{ fontSize: 28, letterSpacing: 3, margin: 0 }}>TABLERAID — Leaderboard</h1>
      <button onClick={onBack} style={{ background: 'none', color: '#888', fontSize: 12, padding: 0 }}>← Back</button>
      <div style={{ display: 'flex', gap: 8 }}>
        {BOARDS.map(b => (
          <button key={b.id} onClick={() => onBoard(b.id)} aria-pressed={board === b.id}
            style={{ background: board === b.id ? '#2471a3' : '#2c3e50', color: '#fff', padding: '7px 20px', fontSize: 13, borderRadius: 4 }}>
            {b.label}
          </button>
        ))}
      </div>
      <div style={{ fontSize: 12, color: '#999', maxWidth: 720, textAlign: 'center' }}>
        Ranked by furthest boss beaten, then the earliest week it fell, then the weeks of the bosses before it, then damage dealt in overtime.
      </div>
      {error && <div style={{ color: '#f66', fontSize: 13 }}>{error}</div>}
      {!boards && !error && <div style={{ color: '#888', fontSize: 13 }}>Loading...</div>}
      {rows?.length === 0 && (
        <div style={{ color: '#aaa', fontSize: 14, marginTop: 24 }}>No campaigns yet. Beat a boss in a campaign, then submit it from the campaign screen.</div>
      )}
      {rows?.length > 0 && (
        <table style={{ borderCollapse: 'collapse', width: '100%', maxWidth: 860, fontSize: 13, background: '#16213e', borderRadius: 8 }}>
          <thead>
            <tr style={{ color: '#aaa', textAlign: 'left', fontSize: 12 }}>
              {['#', 'Player', 'Bosses, latest first'].map(h => <th key={h} style={{ padding: '10px 14px', fontWeight: 400 }}>{h}</th>)}
            </tr>
          </thead>
          <tbody>
            {rows.map(row => (
              <tr key={row.id} style={{ borderTop: '1px solid #2c3e50', background: row.yours ? '#1a3a5c' : undefined, verticalAlign: 'top' }}>
                <td style={{ padding: '10px 14px', color: '#f1c40f', fontWeight: 700 }}>{row.rank}</td>
                <td style={{ padding: '10px 14px', maxWidth: 260, overflowWrap: 'anywhere' }}>
                  <strong>{row.name}</strong>{row.yours && <span style={{ color: '#f1c40f', fontSize: 11 }}> (you)</span>}
                  <div style={{ color: '#999', fontSize: 11, marginTop: 3 }}>{row.heroes.join(', ')}</div>
                </td>
                <td style={{ padding: '10px 14px' }}>
                  {row.kills.slice().reverse().map(k => <Kill key={k.id} kill={k} onWatch={() => onWatch(row.id, k.id)} />)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}

function Kill({ kill, onWatch }) {
  return (
    <div style={{ lineHeight: 1.6, display: 'flex', alignItems: 'center', gap: 10 }}>
      <span style={{ flex: 1 }}>
      <strong>{shortName(kill.name)}</strong> in Week <strong style={{ color: '#f1c40f' }}>{kill.week}</strong>
      <span style={{ color: '#999' }}>{MODE_LABEL[kill.mode] && ` · ${MODE_LABEL[kill.mode]}`} · {overtimeText(kill)}</span>
      </span>
      {kill.replay && <button onClick={onWatch} aria-label={`Watch the ${shortName(kill.name)} fight`}
        style={{ background: '#2471a3', color: '#fff', fontSize: 11, padding: '1px 10px', borderRadius: 3 }}>▶ Watch</button>}
    </div>
  )
}

const submitPanel = { width: 520, boxSizing: 'border-box', background: '#16213e', border: '1px solid #6e4b1f', borderRadius: 8, padding: '12px 16px', fontSize: 13 }

// On a campaign's screen once it has beaten a boss. accountName: a signed-in player's, which they go
// by. submit(name) answers with the boards, as api.leaderboard does.
export function SubmitScore({ board, code = null, kills, verified, accountName = null, defaultName = '', submit, onView }) {
  const [boards, setBoards] = useState(null)
  const [typedName, setTypedName] = useState(null) // null until they type one
  const [sending, setSending] = useState(false)
  const [error, setError] = useState(null)
  const hasKills = kills.length > 0

  useEffect(() => {
    if (hasKills && verified) api.leaderboard(code).then(setBoards).catch(e => setError(e.message))
  }, [hasKills, verified, code])

  if (!hasKills) return null
  if (!verified) {
    return (
      <div style={{ ...submitPanel, color: '#aaa' }}>
        This campaign can't go on the leaderboard, because it was imported from a save that wasn't exported by this site, or was edited.
        You can still play it.
      </div>
    )
  }
  const row = boards?.[board].find(r => r.yours)
  // A boss's first kill never changes, so there's something new only after beating another boss
  const upToDate = row && row.kills.length >= kills.length
  const latest = kills[kills.length - 1]
  const name = typedName ?? row?.name ?? defaultName

  const send = async () => {
    setError(null)
    setSending(true)
    try {
      setBoards(await submit(name))
    } catch (e) {
      setError(e.message)
    } finally {
      setSending(false)
    }
  }

  return (
    <div style={submitPanel}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 8 }}>
        <span style={{ flex: 1 }}>
          {upToDate
            ? <>This campaign is <strong style={{ color: '#f1c40f' }}>#{row.rank}</strong> on the leaderboard.</>
            : <>{row ? 'Update your leaderboard score' : 'Submit to the leaderboard'}: {shortName(latest.name)} beaten in Week {latest.week}</>}
        </span>
        <button onClick={onView} style={{ background: 'none', color: '#f1c40f', fontSize: 12, padding: 0, textDecoration: 'underline' }}>View leaderboard</button>
      </div>
      {boards && !upToDate && kills.some(k => k.replay) && (
        <div style={{ color: '#999', fontSize: 12, marginTop: 4 }}>Anyone can watch the fights of a submitted campaign.</div>
      )}
      {boards && !upToDate && (
        <div style={{ display: 'flex', gap: 8, marginTop: 10, alignItems: 'center' }}>
          {accountName != null
            ? <span style={{ flex: 1, color: '#aaa' }}>as <strong style={{ color: '#eee' }}>{accountName}</strong></span>
            : <input value={name} onChange={e => setTypedName(e.target.value)} maxLength={MAX_NAME} disabled={sending}
                placeholder={board === 'duo' ? 'Name for your team' : 'Your name'} aria-label="Name on the leaderboard"
                style={{ flex: 1, minWidth: 0, background: '#0f3460', color: '#eee', border: '1px solid #333', borderRadius: 4, padding: '5px 8px', fontSize: 13 }} />}
          <button onClick={send} disabled={sending || (accountName == null && !name.trim())}
            style={{ background: '#1e6b3a', color: '#fff', borderRadius: 4, padding: '6px 18px', fontSize: 13 }}>{row ? 'Update' : 'Submit'}</button>
        </div>
      )}
      {error && <div style={{ color: '#f66', marginTop: 8 }}>{error}</div>}
    </div>
  )
}
