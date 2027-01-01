import { useState } from 'react'
import { api } from '../api.js'
import { tip } from './Tooltip.jsx'
import { HeroClassInfo, ItemLines, SLOT_LABEL, itemsConflict } from './Info.jsx'
import { HelpButton, EncyclopediaButton } from './Guide.jsx'
import { NameInput } from './SetupScreen.jsx'
import { SubmitScore } from './Leaderboard.jsx'

export default function CampaignScreen({ campaignState, onAction, onFightStart, onHome, onLeaderboard, playerName, availableHeroes, heroClasses, error, loading }) {
  const { campaign } = campaignState
  const { week, runs, phase, roster, week_party, log } = campaign

  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', minHeight: 'calc(100vh - var(--site-bar-height, 0px))', gap: 16, padding: 24, background: '#0f0f1a', color: '#eee' }}>
      <h1 style={{ fontSize: 28, letterSpacing: 3, margin: 0 }}>TABLERAID — Campaign</h1>
      <div style={{ display: 'flex', gap: 16, alignItems: 'center' }}>
        <button onClick={onHome} style={{ background: 'none', color: '#888', fontSize: 12, padding: 0 }}>← Main menu</button>
        <HelpButton tab="campaign" label="How campaigns work" />
        <EncyclopediaButton />
      </div>

      {/* Week + boss progress */}
      <div style={{ fontSize: 14, color: '#aaa' }}>
        Week <strong style={{ color: '#f1c40f', fontSize: 18 }}>{week}</strong>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        {(runs || []).map(run => <RunTrack key={run.mode} run={run} />)}
      </div>

      {phase === 'hub' && (
        <HubPanel
          roster={roster}
          weekParty={week_party}
          maxParty={campaign.max_party_size}
          runs={runs || []}
          onAction={onAction}
          onFightStart={onFightStart}
          availableHeroes={availableHeroes || []}
          heroClasses={heroClasses || []}
          loading={loading}
        />
      )}

      {phase === 'loot' && (
        <LootPanel
          key={`${campaign.loot_source}-${week}-${(campaign.pending_loot || []).map(it => it.id).join(',')}`}
          roster={roster}
          weekParty={week_party}
          pendingLoot={campaign.pending_loot || []}
          crafted={campaign.loot_source === 'crafted'}
          onAssign={(assignments) => onAction('loot_assign', { assignments })}
          loading={loading}
        />
      )}

      {phase === 'finished' && (
        <div style={{ textAlign: 'center', marginTop: 16 }}>
          <div style={{ fontSize: 24, color: '#27ae60', marginBottom: 8 }}>Campaign Won! The Heart of Corruption is destroyed.</div>
          <div style={{ fontSize: 16, color: '#f1c40f' }}>Final Score: Week {week}</div>
          <div style={{ fontSize: 13, color: '#aaa', marginTop: 8 }}>Lower is better. Well played!</div>
        </div>
      )}

      <SubmitScore board="solo" kills={campaign.first_kills} verified={campaign.verified} accountName={playerName}
        submit={api.campaignSubmitScore} onView={onLeaderboard} />

      {error && <div style={{ color: '#f66', fontSize: 13 }}>{error}</div>}

      {/* Log */}
      <div style={{ width: 520, background: '#0a0a14', borderRadius: 4, padding: '8px 12px', fontSize: 12, maxHeight: 100, overflowY: 'auto', border: '1px solid #222' }}>
        {(log || []).slice().reverse().map((m, i) => (
          <div key={i} style={{ color: '#aaa', lineHeight: 1.6 }}>{m}</div>
        ))}
      </div>

      <SaveLoadPanel loading={loading} signedIn={playerName != null} />
    </div>
  )
}

export const RUN_STATUS_TEXT = {
  open: '',
  wiped: 'Run over this week',
  cleared: 'Cleared this week',
  unbuilt: 'Next fight not built yet',
}

export function RunTrack({ run }) {
  const heroic = run.mode === 'heroic'
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
      <span style={{ width: 60, fontSize: 12, fontWeight: 700, color: heroic ? '#e67e22' : '#5dade2', textAlign: 'right' }}>
        {run.mode === 'duo' ? 'This week' : heroic ? 'Heroic' : 'Normal'}
      </span>
      {run.fights.map(f => {
        const done = f.state === 'done'
        const next = f.state === 'next' && run.status !== 'wiped'
        return (
          <div
            key={f.id}
            title={[
              !f.built && 'Not implemented yet',
              f.final && `${run.mode === 'duo' ? '' : 'Heroic only. '}No loot: beating it wins the campaign.`,
            ].filter(Boolean).join(' ')}
            style={{
              padding: '5px 10px', borderRadius: 4, fontSize: 12,
              background: done ? '#1e8449' : next ? '#922b21' : '#2c3e50',
              color: done ? '#adffa9' : f.built ? '#fff' : '#777',
              border: next ? '1px solid #e74c3c' : f.final ? '1px solid #8e44ad' : '1px solid transparent',
              fontStyle: f.built ? 'normal' : 'italic',
            }}
          >
            {f.name}{done ? ' ✓' : ''}
            {f.best_rolls != null && <span style={{ fontSize: 10, color: '#c8a96b', marginLeft: 4 }} title="Best kill: loot rolls (farming repeats this)">⚒{f.best_rolls}</span>}
          </div>
        )
      })}
      <span style={{ fontSize: 11, color: run.status === 'wiped' ? '#e74c3c' : '#888', marginLeft: 4 }}>
        {RUN_STATUS_TEXT[run.status]}
      </span>
    </div>
  )
}

const renameButton = { background: '#2c3e50', color: '#ccc', fontSize: 11, padding: '2px 8px', borderRadius: 3 }

// exactParty: only a full party will do. children: buttons to show instead of the ones that
// start a fight, farm or end the week (the two-player campaign has its own).
export function HubPanel({ roster, weekParty, maxParty, exactParty = false, runs, onAction, onFightStart, availableHeroes, heroClasses, loading, children }) {
  const [selectedIds, setSelectedIds] = useState(new Set(weekParty))
  const [recruitName, setRecruitName] = useState('')
  const [renaming, setRenaming] = useState(null) // { hero_id, name } while typing a new name
  const [recruitArchetype, setRecruitArchetype] = useState(availableHeroes[0] || '')

  const toggle = (id) => setSelectedIds(prev => {
    const next = new Set(prev)
    if (next.has(id)) next.delete(id)
    else if (next.size < maxParty) next.add(id)
    return next
  })

  const saveName = () => {
    onAction('rename', renaming)
    setRenaming(null)
  }

  const partyConfirmed = exactParty ? weekParty.length === maxParty : weekParty.length > 0
  const canConfirm = exactParty ? selectedIds.size === maxParty : selectedIds.size > 0
  const selectionChanged = selectedIds.size !== weekParty.length ||
    [...selectedIds].some(id => !weekParty.includes(id))

  return (
    <div style={{ background: '#16213e', padding: 24, borderRadius: 8, width: 520 }}>
      <h3 style={{ margin: '0 0 12px', fontSize: 15 }}>Roster — click to select {exactParty ? '' : 'up to '}{maxParty} heroes for {exactParty ? 'the next fight' : 'this week'}</h3>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginBottom: 16 }}>
        {roster.map(r => {
          const selected = selectedIds.has(r.hero_id)
          return (
            <div
              key={r.hero_id}
              onClick={() => toggle(r.hero_id)}
              style={{
                padding: '7px 12px',
                background: selected ? '#1a3a5c' : '#0f1a2e',
                border: selected ? '1px solid #f1c40f' : '1px solid #2c3e50',
                borderRadius: 4, cursor: 'pointer',
              }}
            >
              <div
                {...tip(() => <HeroClassInfo heroClass={heroClasses.find(h => h.name === r.archetype)} items={r.loot.filter(it => it.active)} />)}
                style={{ display: 'flex', alignItems: 'center', gap: 12 }}
              >
                {renaming?.hero_id === r.hero_id ? (
                  <span onClick={e => e.stopPropagation()} style={{ display: 'flex', gap: 6 }}>
                    <NameInput value={renaming.name} autoFocus placeholder={r.archetype} label={`New name for ${r.display_name}`}
                      onChange={name => setRenaming({ ...renaming, name })}
                      onKeyDown={e => {
                        if (e.key === 'Enter') saveName()
                        if (e.key === 'Escape') setRenaming(null)
                      }} />
                    <button onClick={saveName} disabled={loading} style={renameButton}>Save</button>
                    <button onClick={() => setRenaming(null)} style={renameButton}>Cancel</button>
                  </span>
                ) : (
                  <span style={{ fontWeight: 700, minWidth: 90, color: selected ? '#f1c40f' : '#eee' }}>{r.display_name}</span>
                )}
                <span style={{ fontSize: 11, color: '#666' }}>({r.archetype})</span>
                {renaming?.hero_id !== r.hero_id && (
                  <button
                    onClick={e => { e.stopPropagation(); setRenaming({ hero_id: r.hero_id, name: r.display_name }) }}
                    style={{ ...renameButton, marginLeft: 'auto' }}
                  >
                    Rename
                  </button>
                )}
              </div>
              <HeroItems hero={r} loading={loading} onEquip={(item) => onAction('equip', { hero_id: r.hero_id, item_id: item.id })} />
            </div>
          )
        })}
      </div>

      {/* Recruit a new hero */}
      {availableHeroes.length > 0 && (
        <div style={{ display: 'flex', gap: 8, marginBottom: 12, alignItems: 'center' }}>
          <select
            value={recruitArchetype}
            onChange={e => setRecruitArchetype(e.target.value)}
            disabled={loading}
            {...tip(() => <HeroClassInfo heroClass={heroClasses.find(h => h.name === recruitArchetype)} />)}
            style={{ flex: 1, padding: '5px 8px', background: '#0f3460', color: '#eee', border: '1px solid #333', borderRadius: 4, fontSize: 13 }}
          >
            {availableHeroes.map(h => <option key={h} value={h}>{h}</option>)}
          </select>
          <NameInput value={recruitName} onChange={setRecruitName} label="Name for the new hero" disabled={loading} />
          <button
            onClick={() => { onAction('add_hero', { archetype: recruitArchetype, name: recruitName }); setRecruitName('') }}
            disabled={loading}
            style={{ background: '#1a5276', color: '#fff', border: 'none', borderRadius: 4, padding: '6px 14px', fontSize: 13, cursor: 'pointer', opacity: loading ? 0.5 : 1, whiteSpace: 'nowrap' }}
          >
            + Recruit
          </button>
        </div>
      )}

      <div style={{ display: 'flex', gap: 8 }}>
        <button
          onClick={() => onAction('select_party', { hero_ids: [...selectedIds] })}
          disabled={loading || !canConfirm || !selectionChanged}
          style={{
            flex: 1, background: selectionChanged && canConfirm ? '#2471a3' : '#333',
            color: '#fff', border: 'none', borderRadius: 4, padding: '9px 0', fontSize: 13, cursor: 'pointer',
            opacity: (loading || !canConfirm || !selectionChanged) ? 0.5 : 1,
          }}
        >
          Confirm Party ({selectedIds.size}/{maxParty})
        </button>
      </div>
      {children ?? <>
      <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
        {runs.map(run => {
          const nextFight = run.fights[run.next_index]
          const canFight = partyConfirmed && run.status === 'open'
          const heroic = run.mode === 'heroic'
          return (
            <button
              key={run.mode}
              onClick={() => onFightStart(run.mode)}
              disabled={loading || !canFight}
              title={RUN_STATUS_TEXT[run.status]}
              style={{
                flex: 1, background: canFight ? (heroic ? '#a04000' : '#922b21') : '#333',
                color: '#fff', border: canFight ? '1px solid #e74c3c' : '1px solid transparent',
                borderRadius: 4, padding: '9px 4px', fontSize: 12, cursor: 'pointer',
                opacity: (loading || !canFight) ? 0.5 : 1,
              }}
            >
              {heroic ? 'Heroic' : 'Normal'}: {run.status === 'open' || run.status === 'unbuilt'
                ? nextFight?.name : RUN_STATUS_TEXT[run.status]}
            </button>
          )
        })}
      </div>
      {runs.some(run => run.farm_rolls != null && run.status === 'open') && (
        <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
          {runs.map(run => {
            const canFarm = partyConfirmed && run.status === 'open' && run.farm_rolls != null
            const nextFight = run.fights[run.next_index]
            return (
              <button
                key={run.mode}
                onClick={() => onAction('farm', { mode: run.mode })}
                disabled={loading || !canFarm}
                title="Skip the fight: it counts as beaten again this week, with your best kill's loot rolls"
                style={{
                  flex: 1, background: canFarm ? '#4a3b0a' : '#222', color: canFarm ? '#f1c40f' : '#555',
                  border: canFarm ? '1px solid #c8a96b' : '1px solid transparent',
                  borderRadius: 4, padding: '6px 4px', fontSize: 12, cursor: 'pointer',
                  opacity: (loading || !canFarm) ? 0.5 : 1, visibility: run.farm_rolls != null ? 'visible' : 'hidden',
                }}
              >
                Farm {nextFight?.name} ({run.farm_rolls} rolls)
              </button>
            )
          })}
        </div>
      )}
      <button
        onClick={() => {
          if (window.confirm('End this week now? Both runs reset to the first fight next week.')) onAction('end_week')
        }}
        disabled={loading}
        style={{ width: '100%', marginTop: 8, background: '#2c3e50', color: '#ccc', border: '1px solid #444', borderRadius: 4, padding: '7px 0', fontSize: 12, cursor: 'pointer', opacity: loading ? 0.5 : 1 }}
      >
        End Week {'→'}
      </button>
      </>}
      {!partyConfirmed && (
        <div style={{ fontSize: 11, color: '#666', marginTop: 8, textAlign: 'center' }}>
          Select heroes and click Confirm Party before fighting
        </div>
      )}
    </div>
  )
}

// What a hero is using (gold), and the spare items in their pack, which can be switched to
function HeroItems({ hero, loading, onEquip }) {
  const used = hero.loot.filter(it => it.active)
  const spare = hero.loot.filter((it, i) => !it.active
    && !used.some(u => u.id === it.id) && hero.loot.findIndex(o => o.id === it.id) === i) // extra copies do nothing
  if (!hero.loot.length) return null
  const chip = { fontSize: 11, borderRadius: 3, padding: '1px 6px' }
  return (
    <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 4, marginTop: 5 }}>
      {used.map(it => (
        <span key={it.id} {...tip(<ItemLines items={[it]} />)}
          style={{ ...chip, background: '#2c1a0e', color: '#f1c40f', border: '1px solid #6e4b1f' }}>{it.name}</span>
      ))}
      {spare.map(it => (
        <span key={it.id} {...tip(<><ItemLines items={[it]} /><SwapNote item={it} used={used} /></>)}>
          <button
            onClick={e => { e.stopPropagation(); onEquip(it) }}
            disabled={loading}
            style={{ ...chip, background: 'none', color: '#999', border: '1px dashed #666' }}
          >⇄ {it.name}</button>
        </span>
      ))}
    </div>
  )
}

const names = (items) => items.map(it => it.name).join(' and ')

function SwapNote({ item, used }) {
  return (
    <div style={{ marginTop: 6, color: '#999' }}>
      In their pack, not in use. Click to use it instead of {names(used.filter(u => itemsConflict(u, item)))}.
    </div>
  )
}

// What giving this hero the item means for what they're using now. alsoNew: the other items
// they're being given on this screen, in order
export function LootNote({ item, hero, alsoNew }) {
  if (!hero) return null
  const later = alsoNew.filter(it => itemsConflict(it, item))
  const replaced = hero.loot.filter(it => it.active && itemsConflict(it, item))
  let text
  if (hero.loot.some(it => it.id === item.id)) text = `${hero.display_name} already has one. A second copy adds nothing.`
  else if (later.length) text = `Goes in ${hero.display_name}'s pack: ${names(later)}, also new, uses the same slot.`
  else if (replaced.length) text = `Replaces ${names(replaced)}, which stays in ${hero.display_name}'s pack. You can swap them on the campaign screen.`
  else return null
  return <div style={{ fontSize: 11, color: '#e67e22', marginTop: 6 }}>{text}</div>
}

// Sent as the hero_id of an item the player throws away (matches DISCARD in api/campaign_session.py)
const DISCARD = 'discard'

// What each hero has already, with anything that has dropped again in gold
export function CurrentItems({ title, heroes, pendingLoot }) {
  const pendingIds = new Set(pendingLoot.map(item => item.id))
  return (
    <div style={{ background: '#0a0a14', borderRadius: 4, border: '1px solid #222', padding: '8px 12px', marginBottom: 16 }}>
      <div style={{ fontSize: 12, color: '#aaa', marginBottom: 6 }}>{title}</div>
      {heroes.map(r => (
        <div key={r.hero_id} style={{ display: 'flex', gap: 8, fontSize: 12, lineHeight: 1.7 }}>
          <span style={{ fontWeight: 700, minWidth: 90, color: '#eee' }}>{r.display_name}</span>
          <span style={{ color: r.loot.length ? '#ccc' : '#555' }}>
            {r.loot.length === 0 ? 'No items' : r.loot.map((it, i) => (
              <span key={i} {...tip(<ItemLines items={[it]} />)}>
                {i > 0 && ', '}
                <span style={{ color: pendingIds.has(it.id) ? '#f1c40f' : it.active ? '#ccc' : '#777' }}>
                  {it.name}{it.active ? '' : ' (in pack)'}
                </span>
              </span>
            ))}
          </span>
        </div>
      ))}
    </div>
  )
}

function LootPanel({ roster, weekParty, pendingLoot, crafted, onAssign, loading }) {
  // Boss loot goes to the party that won it; the weekly crafted item to anyone on the roster
  const partyRoster = crafted ? roster : roster.filter(r => weekParty.includes(r.hero_id))
  // assignment: item.id → hero_id
  const [assignments, setAssignments] = useState(() => {
    const init = {}
    pendingLoot.forEach(item => { init[item.id] = partyRoster[0]?.hero_id || '' })
    return init
  })

  const countOwned = (rosterEntry, itemId) =>
    rosterEntry ? rosterEntry.loot.filter(it => it.id === itemId).length : 0

  const handleConfirm = () => {
    const payload = pendingLoot.map(item => ({ item_id: item.id, hero_id: assignments[item.id] }))
    onAssign(payload)
  }

  return (
    <div style={{ background: '#16213e', padding: 24, borderRadius: 8, width: 520 }}>
      <h3 style={{ margin: '0 0 4px', fontSize: 15, color: '#f1c40f' }}>
        {crafted ? 'New Week — Crafted Item' : 'Victory! — Assign Loot'}
      </h3>
      <p style={{ fontSize: 13, color: '#aaa', margin: '0 0 16px' }}>
        {crafted
          ? 'Your crafters made something from the spoils of the week. Choose which hero receives it.'
          : 'Choose which hero receives each item.'}
      </p>
      <CurrentItems title={crafted ? "Roster's current items" : "Party's current items"} heroes={partyRoster} pendingLoot={pendingLoot} />
      <div style={{ display: 'flex', flexDirection: 'column', gap: 14, marginBottom: 20 }}>
        {pendingLoot.map((item, i) => (
          <div key={item.id} style={{ background: '#0f1a2e', borderRadius: 4, border: '1px solid #2c3e50', padding: '10px 14px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', marginBottom: 4 }}>
              <span style={{ fontWeight: 700, color: '#f1c40f', fontSize: 14 }}>{item.name}</span>
              <span style={{ fontSize: 11, color: '#555' }}>{SLOT_LABEL[item.slot] || item.slot}</span>
            </div>
            <div style={{ fontSize: 12, color: '#888', marginBottom: 10 }}>{item.description}</div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span style={{ fontSize: 12, color: '#aaa' }}>Assign to:</span>
              <select
                value={assignments[item.id] || ''}
                onChange={e => setAssignments(prev => ({ ...prev, [item.id]: e.target.value }))}
                disabled={loading}
                style={{ flex: 1, padding: '4px 8px', background: '#0f3460', color: '#eee', border: '1px solid #333', borderRadius: 4, fontSize: 13 }}
              >
                {partyRoster.map(r => {
                  const owned = countOwned(r, item.id)
                  return (
                    <option key={r.hero_id} value={r.hero_id}>
                      {r.display_name}{owned > 0 ? ` (already has ${owned > 1 ? owned + ' ' : 'one'})` : ''}
                    </option>
                  )
                })}
                <option value={DISCARD}>Discard (nobody gets it)</option>
              </select>
            </div>
            <LootNote
              item={item}
              hero={partyRoster.find(r => r.hero_id === assignments[item.id])}
              alsoNew={pendingLoot.slice(i + 1).filter(it => assignments[it.id] === assignments[item.id])}
            />
          </div>
        ))}
      </div>
      <button
        onClick={handleConfirm}
        disabled={loading || pendingLoot.some(item => !assignments[item.id])}
        style={{ width: '100%', background: '#27ae60', color: '#fff', border: 'none', borderRadius: 4, padding: '10px 0', fontSize: 14, cursor: 'pointer', opacity: loading ? 0.6 : 1 }}
      >
        Confirm &amp; Continue
      </button>
    </div>
  )
}

function SaveLoadPanel({ loading, signedIn }) {
  const [saveStr, setSaveStr] = useState('')
  const [importStr, setImportStr] = useState('')
  const [importing, setImporting] = useState(false)

  const handleExport = async () => {
    try {
      const res = await api.campaignExport()
      setSaveStr(res.save_string)
    } catch (e) {
      console.error(e)
    }
  }

  const handleImport = async () => {
    if (!importStr) return
    if (!window.confirm('Importing replaces your current campaign. Continue?')) return
    setImporting(true)
    try {
      await api.campaignImport(importStr)
      window.location.reload()
    } catch (e) {
      alert('Import failed: ' + e.message)
    } finally {
      setImporting(false)
    }
  }

  return (
    <div style={{ fontSize: 12, color: '#555', textAlign: 'center' }}>
      <div style={{ color: '#888', marginBottom: 8 }}>
        {signedIn
          ? 'Saved to your account: it will be here next time you sign in.'
          : 'You are playing as a guest, so this campaign is lost when you close the tab. To keep it, sign in or export a save.'}
      </div>
      <div style={{ display: 'flex', gap: 8, justifyContent: 'center', marginBottom: 6 }}>
        <button
          onClick={handleExport}
          disabled={loading}
          style={{ background: '#2c3e50', color: '#aaa', border: '1px solid #444', borderRadius: 3, padding: '4px 12px', fontSize: 11, cursor: 'pointer' }}
        >
          Export Save
        </button>
      </div>
      {saveStr && (
        <input
          readOnly
          value={saveStr}
          onClick={e => e.target.select()}
          style={{ width: 400, background: '#111', color: '#aaa', border: '1px solid #333', borderRadius: 3, padding: '3px 8px', fontSize: 11, marginBottom: 6 }}
        />
      )}
      <div style={{ display: 'flex', gap: 6, justifyContent: 'center' }}>
        <input
          value={importStr}
          onChange={e => setImportStr(e.target.value)}
          placeholder="Paste save string to import…"
          style={{ width: 300, background: '#111', color: '#eee', border: '1px solid #333', borderRadius: 3, padding: '3px 8px', fontSize: 11 }}
        />
        <button
          onClick={handleImport}
          disabled={importing || !importStr}
          style={{ background: '#1a5276', color: '#fff', border: 'none', borderRadius: 3, padding: '4px 10px', fontSize: 11, cursor: 'pointer', opacity: (!importStr || importing) ? 0.5 : 1 }}
        >
          Import
        </button>
      </div>
    </div>
  )
}
