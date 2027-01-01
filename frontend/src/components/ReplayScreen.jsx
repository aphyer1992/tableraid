// Watch a recorded fight: a logs/*.jsonl game log or a playtest_runs/*.json
// playtester game. The server re-runs the fight action by action (api/replay.py)
// and each action comes back with the same animation steps a live game shows.
// A replay can be saved as a small file to send to someone, who opens it here.

import { useState, useEffect, useCallback, useRef } from 'react'
import { api } from '../api.js'
import { usePlayback } from '../playback.jsx'
import GameBoard from './GameBoard.jsx'
import HeroPanel from './HeroPanel.jsx'
import BossPanel from './BossPanel.jsx'
import SidePanel from './SidePanel.jsx'
import DamageMeter from './DamageMeter.jsx'

const SPEEDS = [0.5, 1, 2, 4]
const MAX_FILE_BYTES = 5_000_000  // same as MAX_SHARED_CHARS in api/replay.py
const noop = () => {}
const EMPTY = new Set()

// load: opens one particular replay (as api.replayLoad does) instead of showing the list
export default function ReplayScreen({ onBack, backLabel = 'Logs', load = null }) {
  const [logs, setLogs] = useState(null)
  const [perPlayer, setPerPlayer] = useState(0)
  const [meta, setMeta] = useState(null)
  const [frame, setFrame] = useState(null)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(1)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const busyRef = useRef(false)
  const fileInputRef = useRef(null)
  const playback = usePlayback(1 / speed)

  useEffect(() => {
    if (load) { open(load); return }
    api.replayLogs().then(r => { setLogs(r.logs); setPerPlayer(r.per_player) }).catch(e => setError(e.message))
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const call = useCallback(async (fn, animate) => {
    if (busyRef.current) return null
    busyRef.current = true
    setBusy(true)
    setError(null)
    try {
      const f = await fn()
      setFrame(f)
      if (animate) playback.start(f)
      else playback.skip()
      return f
    } catch (e) {
      setError(e.message)
      setPlaying(false)
      return null
    } finally {
      busyRef.current = false
      setBusy(false)
    }
  }, [playback.start, playback.skip]) // eslint-disable-line react-hooks/exhaustive-deps

  // getReplay: api.replayLoad or api.replayImport
  const open = async (getReplay) => {
    setError(null)
    setBusy(true)
    try {
      const r = await getReplay()
      setMeta(r.meta)
      setFrame(r.frame)
      playback.skip()
      setPlaying(false)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const openFile = (e) => {
    const file = e.target.files[0]
    e.target.value = ''  // so picking the same file again still counts as a change
    if (!file) return
    open(async () => {
      if (file.size > MAX_FILE_BYTES) throw new Error('This file is too big to be a Tableraid replay.')
      return api.replayImport(await file.text())
    })
  }

  const saveFile = async (logFile) => {
    setError(null)
    try {
      const { name, text } = await api.replayExport(logFile)
      const url = URL.createObjectURL(new Blob([text], { type: 'application/octet-stream' }))
      const a = document.createElement('a')
      a.href = url
      a.download = name
      a.click()
      setTimeout(() => URL.revokeObjectURL(url), 10_000)
    } catch (e) {
      setError(e.message)
    }
  }

  const stepOnce = useCallback(() => call(() => api.replayStep(), true), [call])
  const seek = useCallback((index) => call(() => api.replaySeek(index), false), [call])

  // Autoplay: once the current action's animation finishes, fetch the next one.
  const lastHadSteps = (frame?.steps?.length ?? 0) > 0
  useEffect(() => {
    if (!playing || busy || playback.active || !frame) return
    if (frame.done) { setPlaying(false); return }
    const t = setTimeout(stepOnce, (lastHadSteps ? 350 : 120) / speed)
    return () => clearTimeout(t)
  }, [playing, busy, playback.active, frame, stepOnce, speed, lastHadSteps])

  // Keys (when no animation is playing; during one, Space skips it):
  // Space play/pause, Right next action, Left back one action.
  useEffect(() => {
    if (!meta) return
    const onKey = (e) => {
      if (e.target.tagName === 'SELECT' || e.target.tagName === 'INPUT') return
      if (e.key === ' ') { e.preventDefault(); setPlaying(p => !p) }
      else if (e.key === 'ArrowRight') { e.preventDefault(); setPlaying(false); stepOnce() }
      else if (e.key === 'ArrowLeft' && frame) { e.preventDefault(); setPlaying(false); seek(frame.position - 1) }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [meta, frame, stepOnce, seek])

  if (!meta && load) {
    return (
      <div style={{ minHeight: 'calc(100vh - var(--site-bar-height, 0px))', boxSizing: 'border-box', background: '#0f0f1a', color: '#eee', padding: 32 }}>
        <button onClick={onBack} style={{ background: '#333', color: '#ccc', marginBottom: 16 }}>← {backLabel}</button>
        {error ? <div style={{ color: '#f66' }}>{error}</div> : <div style={{ color: '#aaa' }}>Loading…</div>}
      </div>
    )
  }

  // ---------------------------------------------------------------- picker
  if (!meta) {
    return (
      <div style={{ minHeight: 'calc(100vh - var(--site-bar-height, 0px))', background: '#0f0f1a', color: '#eee', padding: 32 }}>
        <div style={{ maxWidth: 820, margin: '0 auto' }}>
          <button onClick={onBack} style={{ background: '#333', color: '#ccc', marginBottom: 16 }}>← Back</button>
          <h2 style={{ marginBottom: 6 }}>Watch a replay</h2>
          <p style={{ color: '#888', fontSize: 13, marginBottom: 16 }}>
            {perPlayer ? `The last ${perPlayer} fights played in this browser.` : <>
              Fights from <code>logs/</code> and playtester games from <code>playtest_runs/</code>.
              Logs recorded before replays were added have no dice seed and can't be replayed.
            </>}
          </p>
          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 12, marginBottom: 16 }}>
            <button onClick={() => fileInputRef.current.click()} disabled={busy}
              style={{ background: '#1e6b3a', color: '#fff', padding: '8px 16px' }}>
              Open Replay File
            </button>
            <input ref={fileInputRef} type="file" onChange={openFile} style={{ display: 'none' }} />
            <span style={{ color: '#888', fontSize: 13 }}>
              To share a fight, click Save File next to it and send the file. They open it here.
            </span>
          </div>
          {/* Sticky: the button that failed may be far down the list */}
          {error && (
            <div style={{ position: 'sticky', top: 0, zIndex: 1, background: '#7f1d1d', padding: '6px 12px', marginBottom: 12, fontSize: 13 }}>
              {error}
            </div>
          )}
          {busy && <div style={{ color: '#aaa', marginBottom: 12 }}>Loading…</div>}
          {!logs ? <div>Loading logs…</div> : logs.length === 0 ? <div>No fights recorded yet.</div> : (
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
              <thead>
                <tr style={{ color: '#888', textAlign: 'left' }}>
                  <th style={{ padding: 6 }}>Fight</th><th>Party</th><th>Result</th><th>Rounds</th><th />
                </tr>
              </thead>
              <tbody>
                {logs.map(l => (
                  <tr key={l.file} style={{ borderTop: '1px solid #222', opacity: l.replayable ? 1 : 0.45 }}>
                    <td style={{ padding: 6 }}>
                      <div style={{ fontWeight: 700 }}>{l.encounter}</div>
                      <div style={{ color: '#777', fontSize: 11 }}>
                        {l.source === 'playtest' ? 'playtester · ' : ''}{l.file.replace('playtest:', '')}
                      </div>
                    </td>
                    <td style={{ color: '#aaa' }}>{(l.party || []).join(', ')}</td>
                    <td style={{ color: l.result === 'victory' ? '#5d5' : l.result ? '#e66' : '#888' }}>{l.result || '—'}</td>
                    <td>{l.rounds ?? '—'}</td>
                    <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                      {l.replayable && (
                        <button disabled={busy} onClick={() => saveFile(l.file)}
                          style={{ background: '#333', color: '#ccc', marginRight: 6 }}>
                          Save File
                        </button>
                      )}
                      <button disabled={!l.replayable || busy} onClick={() => open(() => api.replayLoad(l.file))}
                        style={{ background: '#2471a3', color: '#fff' }}>
                        {l.replayable ? 'Watch' : 'No seed'}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    )
  }

  // ---------------------------------------------------------------- viewer
  const fight = playback.view(frame?.state)
  const position = frame?.position ?? 0
  const currentRound = fight?.map?.current_round
  const btn = { background: '#333', color: '#eee', padding: '4px 10px' }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: 'calc(100vh - var(--site-bar-height, 0px))', overflow: 'hidden' }}>
      <div style={{ background: '#0a0a14', borderBottom: '1px solid #333', padding: '6px 12px', display: 'flex', gap: 8, alignItems: 'center', fontSize: 13, flexWrap: 'wrap' }}>
        <button onClick={() => { if (load) { onBack(); return } setMeta(null); setFrame(null); setPlaying(false); playback.skip() }} style={btn}>← {backLabel}</button>
        <strong style={{ color: '#f1c40f', marginRight: 8 }}>Replay: {meta.encounter}</strong>
        {meta.file && <button onClick={() => saveFile(meta.file)} style={btn} title="Save this replay to send to someone">Save File</button>}
        <button onClick={() => { setPlaying(false); seek(0) }} disabled={busy} style={btn} title="Restart">⏮</button>
        <button onClick={() => { setPlaying(false); seek(position - 1) }} disabled={busy || position === 0} style={btn} title="Back one action (←)">◀</button>
        <button onClick={() => setPlaying(p => !p)} disabled={frame?.done} style={{ ...btn, background: playing ? '#7f5d1d' : '#1d6f3a', minWidth: 70 }} title="Space">
          {playing ? '⏸ Pause' : '▶ Play'}
        </button>
        <button onClick={() => { setPlaying(false); stepOnce() }} disabled={busy || frame?.done} style={btn} title="Next action (→)">▶|</button>
        <span style={{ color: '#888', marginLeft: 8 }}>Speed</span>
        {SPEEDS.map(s => (
          <button key={s} onClick={() => setSpeed(s)} style={{ ...btn, background: s === speed ? '#2471a3' : '#333', padding: '4px 8px' }}>{s}×</button>
        ))}
        <span style={{ color: '#888', marginLeft: 8 }}>Round</span>
        <select value="" onChange={e => { setPlaying(false); seek(Number(e.target.value)) }} disabled={busy}
          style={{ background: '#222', color: '#eee', border: '1px solid #444' }}>
          <option value="">{currentRound ?? '—'}</option>
          {meta.round_starts.map(r => <option key={r.index} value={r.index}>jump to round {r.round}</option>)}
        </select>
        <span style={{ color: '#aaa', marginLeft: 'auto' }}>
          {position}/{frame?.total} · {frame?.action ?? 'start'}{busy ? ' …' : ''}
        </span>
      </div>
      {frame?.diverged_at != null && (
        <div style={{ background: '#5d4a1a', padding: '4px 12px', fontSize: 12 }}>
          The replay stopped matching the log at action {frame.diverged_at + 1}, probably because the game code
          changed since it was recorded. Everything after that point may differ from what actually happened.
        </div>
      )}
      {(error || frame?.error) && (
        <div style={{ background: '#7f1d1d', padding: '4px 12px', fontSize: 12 }}>
          {error || `That action was rejected in the replay: ${frame.error}`}
        </div>
      )}
      <div style={{ display: 'flex', flex: 1, overflow: 'hidden' }}>
        <SidePanel side="left">
          <HeroPanel heroes={fight?.heroes} phase={fight?.phase} pending={null} dispatch={noop} loading={true} undoAvailable={false} />
        </SidePanel>
        <div style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
          <div style={{ flex: 1, overflowY: 'auto', display: 'flex', alignItems: 'safe center', justifyContent: 'safe center', padding: 16 }}>
            {fight?.map && (
              <GameBoard
                mapData={fight.map}
                figureNotes={fight.figure_notes}
                playback={playback}
                validCoords={EMPTY}
                pendingType={null}
                onCellClick={noop}
                cursorPos={null}
              />
            )}
          </div>
          <div style={{ height: 90, overflowY: 'auto', background: '#0f0f1a', padding: '4px 12px', fontSize: 12, borderTop: '1px solid #333' }}>
            {(frame?.state?.log || []).slice().reverse().map((msg, i) => (
              <div key={i} style={{ color: '#aaa', lineHeight: 1.6 }}>{msg}</div>
            ))}
          </div>
        </div>
        <SidePanel side="right">
          <BossPanel encounter={fight?.encounter} bossDisplay={fight?.boss_display} phase={fight?.phase} pending={null} dispatch={noop} loading={true} mapRound={currentRound} />
        </SidePanel>
      </div>
      {fight?.phase !== 'placement' && <DamageMeter meter={fight?.meter} round={currentRound} />}
    </div>
  )
}
