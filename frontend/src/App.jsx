import { useState, useEffect, useCallback, useRef } from 'react'
import { api } from './api.js'
import GameBoard from './components/GameBoard.jsx'
import HeroPanel from './components/HeroPanel.jsx'
import BossPanel from './components/BossPanel.jsx'
import SidePanel from './components/SidePanel.jsx'
import DamageMeter from './components/DamageMeter.jsx'
import SetupScreen from './components/SetupScreen.jsx'
import HomeScreen from './components/HomeScreen.jsx'
import CampaignSetupScreen from './components/CampaignSetupScreen.jsx'
import CampaignScreen from './components/CampaignScreen.jsx'
import { usePlayback } from './playback.jsx'
import { canActivateHero } from './heroRules.js'
import ReplayScreen from './components/ReplayScreen.jsx'
import { useDuo, codeInAddress, lastCampaign } from './duo.js'
import { DuoLobby, DuoHeader } from './components/DuoScreens.jsx'
import DuoCampaignScreen from './components/DuoCampaignScreen.jsx'
import LeaderboardScreen from './components/Leaderboard.jsx'

// Set while this tab is showing its campaign, so a page refresh goes straight back to it
const IN_CAMPAIGN_KEY = 'tableraid_in_campaign'

const ignoreCommand = async () => {} // the fight is over

const campaignMode = phase => (phase === 'fight' ? 'campaign_fight' : `campaign_${phase}`)

export default function App() {
  const [mode, setMode] = useState('home')
  const [gameState, setGameState] = useState(null)
  const [campaignState, setCampaignState] = useState(null)
  // From /campaign/open: the signed-in player's name, and the week of a guest campaign left in this tab
  const [account, setAccount] = useState({ playerName: null, tabCampaignWeek: null })
  const [error, setError] = useState(null)
  const [meta, setMeta] = useState(null)
  const [loading, setLoading] = useState(false)
  const [leaderboardFrom, setLeaderboardFrom] = useState('home') // the mode to go back to
  const [leaderboardBoard, setLeaderboardBoard] = useState('solo')
  const [watching, setWatching] = useState(null) // { row, fight } of the leaderboard replay on screen
  const [cursorPos, setCursorPos] = useState({ x: 0, y: 0 })
  const playback = usePlayback() // step-by-step animation of each action's results
  const startPlayback = playback.start
  const duo = useDuo(playback) // a two-player fight (mode 'duo')
  const [xCostPrimed, setXCostPrimed] = useState(null) // { heroName, abilityIdx, abilityName, energy, minEnergy, maxEnergy }
  const isDraggingRef = useRef(false)
  const dragDestRef = useRef(null)   // mouseup coords if fired before 'move' response
  const dragStartRef = useRef(null)  // cell where drag began (click on same cell = cancel)
  const pendingRef = useRef(null)    // pending_interaction set by 'move' response (avoids stale closure)

  // Takes the answer to /campaign/open; returns the campaign's phase, or null without one
  const applyCampaignOpen = useCallback((res) => {
    setAccount({ playerName: res.player?.name ?? null, tabCampaignWeek: res.tab_campaign_week })
    setCampaignState(res.campaign ? { campaign: res.campaign, fight: res.fight } : null)
    return res.campaign?.phase ?? null
  }, [])

  const openDuo = duo.open

  // Load available encounters + heroes on mount; also look for an existing campaign
  useEffect(() => {
    api.getMeta().then(setMeta).catch(console.error)
    if (codeInAddress()) { // an invite link, or this page refreshed during a two-player fight
      setMode('duo')
      openDuo(codeInAddress())
    }
    api.getState().then(setGameState).catch(console.error)
    api.campaignOpen().then(res => {
      const phase = applyCampaignOpen(res)
      if (phase && !codeInAddress() && sessionStorage.getItem(IN_CAMPAIGN_KEY)) setMode(campaignMode(phase))
    }).catch(console.error)
  }, [applyCampaignOpen, openDuo])

  useEffect(() => {
    if (mode.startsWith('campaign_') && mode !== 'campaign_setup') sessionStorage.setItem(IN_CAMPAIGN_KEY, '1')
    else if (mode !== 'home') sessionStorage.removeItem(IN_CAMPAIGN_KEY)
  }, [mode])

  // Drag-to-move, once the server has answered a 'move' with its choices (`pending`): if the mouse
  // button is already up, finish the move with act('select' | 'cancel', square). If not, keep the
  // choices for the mouseup handler to do it.
  const settleDrag = useCallback(async (pending, act) => {
    if (!isDraggingRef.current) return
    const dest = dragDestRef.current
    dragDestRef.current = null
    if (dest === null) {
      pendingRef.current = pending // read from a ref there, to avoid a stale closure
      return
    }
    isDraggingRef.current = false
    const start = dragStartRef.current
    const isSameCell = start && dest.x === start.x && dest.y === start.y
    if (!isSameCell && (pending?.valid_choices || []).some(c => c.x === dest.x && c.y === dest.y)) await act('select', dest)
    else await act('cancel', {})
  }, [])

  const dispatch = useCallback(async (type, extra = {}) => {
    setError(null)
    setLoading(true)
    try {
      const newState = await api.action(type, extra)
      setGameState(newState)
      startPlayback(newState)
      if (type === 'move') {
        await settleDrag(newState.pending_interaction, async (next, dest) => {
          const s = await api.action(next, dest)
          setGameState(s)
          startPlayback(s)
        })
      }
    } catch (e) {
      setError(e.message)
      isDraggingRef.current = false
      dragDestRef.current = null
      dragStartRef.current = null
      pendingRef.current = null
      // Resync with server after any error — if the session was reset (server restart,
      // etc.) this will return phase='idle' and the app will return to the setup screen.
      try { setGameState(await api.getState()) } catch { /* leave existing state */ }
    } finally {
      setLoading(false)
    }
  }, [])

  const handleStart = useCallback(async (encounter, heroes, encounterMode = 'normal', items = null, names = null) => {
    setError(null)
    setLoading(true)
    try {
      const newState = await api.start(encounter, heroes, encounterMode, items, names)
      setGameState(newState)
      setMode('single_game')
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }, [])

  // Campaign handlers
  const handleCampaignStart = useCallback(async (roster, names) => {
    setError(null)
    setLoading(true)
    try {
      // Ask again rather than trust this page: the campaign may have been started on another device
      const current = await api.campaignOpen()
      const phase = applyCampaignOpen(current)
      if (phase && phase !== 'finished' && !window.confirm(
        `You have a campaign in Week ${current.campaign.week}. Starting a new one replaces it for good. Continue?`)) return
      const cs = await api.campaignCreate(roster, names)
      setCampaignState(cs)
      setMode('campaign_hub')
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }, [])

  // Signed in with a campaign of their own, but this tab also has one played as a guest
  const handleUseTabCampaign = useCallback(async () => {
    if (!window.confirm("This replaces your saved campaign with the one you played as a guest. Continue?")) return
    setError(null)
    setLoading(true)
    try {
      applyCampaignOpen(await api.campaignOpen(true))
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }, [applyCampaignOpen])

  const handleCampaignAction = useCallback(async (actionName, payload = {}) => {
    setError(null)
    setLoading(true)
    try {
      let cs
      if (actionName === 'select_party') {
        cs = await api.campaignParty(payload.hero_ids)
      } else if (actionName === 'equip') {
        cs = await api.campaignEquip(payload.hero_id, payload.item_id)
      } else if (actionName === 'loot_assign') {
        cs = await api.campaignLootAssign(payload.assignments)
      } else if (actionName === 'add_hero') {
        cs = await api.campaignRosterAdd(payload.archetype, payload.name)
      } else if (actionName === 'rename') {
        cs = await api.campaignRosterRename(payload.hero_id, payload.name)
      } else if (actionName === 'farm') {
        cs = await api.campaignFightFarm(payload.mode)
      } else if (actionName === 'end_week') {
        cs = await api.campaignEndWeek()
      } else {
        throw new Error(`Unknown campaign action: ${actionName}`)
      }
      setCampaignState(cs)
      const phase = cs.campaign.phase
      setMode(phase === 'fight' ? 'campaign_fight' : `campaign_${phase}`)
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }, [])

  const handleCampaignFightStart = useCallback(async (fightMode = 'normal') => {
    setError(null)
    setLoading(true)
    try {
      const cs = await api.campaignFightStart(fightMode)
      setCampaignState(cs)
      setMode('campaign_fight')
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }, [])

  const handleCampaignResign = useCallback(async () => {
    if (!window.confirm(campaignState?.fight?.fight_result?.victory
      ? "You've already won this fight. End it now and collect your loot?"
      : 'Resign this fight? This run (normal or heroic) will be over until next week.')) return
    setError(null)
    setLoading(true)
    try {
      const cs = await api.campaignFightResign()
      setCampaignState(cs)
      setMode(campaignMode(cs.campaign.phase))
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }, [campaignState])

  // Show the answer to a campaign fight command. If it ended the fight, that fight stays on screen
  // with the campaign as it is now in `after`, until the player leaves it (leaveCampaignFight).
  const showCampaignFight = useCallback((cs) => {
    if (cs.fight || cs.ended) startPlayback(cs)
    if (cs.ended) {
      setCampaignState({ ...cs.ended, after: { campaign: cs.campaign, fight: cs.fight } })
      return
    }
    setCampaignState(cs)
    if (cs.campaign.phase !== 'fight') setMode(campaignMode(cs.campaign.phase))
  }, [startPlayback])

  const leaveCampaignFight = () => {
    setError(null)
    setCampaignState(campaignState.after)
    setMode(campaignMode(campaignState.after.campaign.phase))
  }

  const campaignDispatch = useCallback(async (type, extra = {}) => {
    setError(null)
    setLoading(true)
    try {
      const cs = await api.campaignFightAction(type, extra)
      showCampaignFight(cs)
      if (type === 'move') {
        await settleDrag(cs.fight?.pending_interaction, async (next, dest) => {
          showCampaignFight(await api.campaignFightAction(next, dest))
        })
      }
    } catch (e) {
      setError(e.message)
      isDraggingRef.current = false
      dragDestRef.current = null
      dragStartRef.current = null
      pendingRef.current = null
      // Resync, as in dispatch: a server update can restart or drop the fight
      try {
        const cs = await api.campaignState()
        setCampaignState(cs)
        const phase = cs.campaign.phase
        if (phase !== 'fight') setMode(`campaign_${phase}`)
      } catch { /* leave existing state */ }
    } finally {
      setLoading(false)
    }
  }, [])

  const duoAct = duo.act
  const duoDispatch = useCallback(async (type, extra = {}) => {
    setError(null)
    setLoading(true)
    try {
      const pending = await duoAct(type, extra)
      if (type === 'move') await settleDrag(pending, duoAct)
    } catch (e) {
      setError(e.message)
      isDraggingRef.current = false
      dragDestRef.current = dragStartRef.current = pendingRef.current = null
    } finally {
      setLoading(false)
    }
  }, [duoAct, settleDrag])

  // Active fight state — a single game, a campaign fight or a two-player one
  // While an action's animation plays, show the board as of the current step.
  const activeFight = playback.view(mode === 'duo' ? duo.fight : mode === 'campaign_fight' ? campaignState?.fight : gameState)
  const activeDispatch = mode === 'duo' ? (duo.held ? ignoreCommand : duoDispatch)
    : mode === 'campaign_fight' ? (campaignState?.after ? ignoreCommand : campaignDispatch) : dispatch
  const seat = mode === 'duo' ? duo.room?.seat : null
  const ownHeroes = (activeFight?.heroes || []).filter(h => seat == null || h.team === seat)

  // Clicks resolve pending interactions during hero turn (placement handled by mousedown)
  const handleCellClick = useCallback((x, y) => {
    if (!activeFight) return
    if (activeFight.pending_interaction) {
      const valid = activeFight.pending_interaction.valid_choices || []
      if (valid.some(c => c.x === x && c.y === y)) {
        activeDispatch('select', { x, y })
      }
    }
  }, [activeFight, activeDispatch])

  // Drag-to-move: mousedown on an activated hero tile with move_available initiates move.
  // Also handles placement: mousedown on a valid placement zone cell places the next hero.
  const handleCellMouseDown = useCallback((x, y) => {
    if (!activeFight) return

    // Placement phase: mousedown on valid zone cell places the next hero
    if (activeFight.phase === 'placement') {
      const zone = activeFight.placement_zone || []
      if (zone.some(c => c.x === x && c.y === y)) {
        activeDispatch('place_hero', { x, y })
      }
      return
    }

    if (activeFight.phase !== 'hero_turn' || activeFight.pending_interaction) return
    const hero = ownHeroes.find(h =>
      h.activated && h.move_available && h.position?.x === x && h.position?.y === y
    )
    if (!hero) return
    isDraggingRef.current = true
    dragDestRef.current = null
    dragStartRef.current = { x, y }
    pendingRef.current = null
    activeDispatch('move', { hero: hero.name })
  }, [activeFight, activeDispatch, seat])

  // Drag-to-move: mouseup on destination resolves the move.
  // Uses pendingRef (not gameState) to avoid stale closure when API responds before mouseup.
  const handleCellMouseUp = useCallback((x, y) => {
    if (!isDraggingRef.current) return
    const pi = pendingRef.current
    pendingRef.current = null
    const isSameCell = dragStartRef.current && x === dragStartRef.current.x && y === dragStartRef.current.y
    if (pi?.type === 'hero_move') {
      // Case A: API already responded — resolve now
      isDraggingRef.current = false
      const valid = pi.valid_choices || []
      if (!isSameCell && valid.some(c => c.x === x && c.y === y)) {
        activeDispatch('select', { x, y })
      } else {
        activeDispatch('cancel')
      }
    } else {
      // Case B: API still in flight — store dest; dispatch will resolve after response
      dragDestRef.current = { x, y }
    }
  }, [activeDispatch])

  // Keyboard cursor navigation + ability hotkeys
  useEffect(() => {
    const onKey = (e) => {
      if (!['single_game', 'campaign_fight', 'duo'].includes(mode)) return // a fight left unfinished isn't on screen
      if (e.target.tagName === 'INPUT' || e.target.tagName === 'SELECT') return
      if (e.target.closest?.('site-bar')) return
      const mapW = activeFight?.map?.width ?? 11
      const mapH = activeFight?.map?.height ?? 11
      const pending = activeFight?.pending_interaction

      // When an X-cost ability is primed, intercept energy-adjustment keys
      if (xCostPrimed) {
        if (e.key === '+' || e.key === '=') {
          e.preventDefault()
          setXCostPrimed(p => ({ ...p, energy: Math.min(p.maxEnergy, p.energy + 1) }))
          return
        }
        if (e.key === '-') {
          e.preventDefault()
          setXCostPrimed(p => ({ ...p, energy: Math.max(p.minEnergy, p.energy - 1) }))
          return
        }
        const num = parseInt(e.key)
        if (!isNaN(num) && num >= xCostPrimed.minEnergy && num <= xCostPrimed.maxEnergy) {
          setXCostPrimed(p => ({ ...p, energy: num }))
          return
        }
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault()
          const hero = activeFight?.heroes?.find(h => h.name === xCostPrimed.heroName)
          if (hero?.position) setCursorPos(hero.position)
          activeDispatch('cast_ability', { hero: xCostPrimed.heroName, ability_index: xCostPrimed.abilityIdx, energy: xCostPrimed.energy })
          setXCostPrimed(null)
          return
        }
        if (e.key === 'Escape') { setXCostPrimed(null); return }
        // Arrow keys fall through
      }

      if (e.key === 'ArrowLeft')  { e.preventDefault(); setCursorPos(p => ({ ...p, x: Math.max(0, p.x - 1) })); return }
      if (e.key === 'ArrowRight') { e.preventDefault(); setCursorPos(p => ({ ...p, x: Math.min(mapW - 1, p.x + 1) })); return }
      if (e.key === 'ArrowUp')    { e.preventDefault(); setCursorPos(p => ({ ...p, y: Math.min(mapH - 1, p.y + 1) })); return }
      if (e.key === 'ArrowDown')  { e.preventDefault(); setCursorPos(p => ({ ...p, y: Math.max(0, p.y - 1) })); return }

      if (e.key === 'Escape') { activeDispatch('cancel'); return }

      if (e.key === 'Backspace' && e.shiftKey && !pending && !xCostPrimed) {
        e.preventDefault(); activeDispatch('restart_round'); return
      }
      if (e.key === 'Backspace' && !pending && !xCostPrimed) {
        e.preventDefault(); activeDispatch('undo'); return
      }
      if (e.key === 'Enter' && e.shiftKey && !pending && !xCostPrimed) {
        e.preventDefault(); activeDispatch('end_turn'); return
      }
      if (e.key === 'Tab' && !xCostPrimed) {
        e.preventDefault()
        if (!pending) {
          const candidates = ownHeroes.filter(heroNeedsAction)
          if (candidates.length > 0) {
            const curIdx = candidates.findIndex(h => h.position?.x === cursorPos.x && h.position?.y === cursorPos.y)
            const delta = e.shiftKey ? -1 : 1
            const nextIdx = curIdx === -1 ? 0 : (curIdx + delta + candidates.length) % candidates.length
            setCursorPos(candidates[nextIdx].position)
          }
        }
        return
      }

      const heroAtCursor = ownHeroes.find(
        h => h.position?.x === cursorPos.x && h.position?.y === cursorPos.y
      )

      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault()
        if (pending) {
          const isValid = pending.valid_choices?.some(c => c.x === cursorPos.x && c.y === cursorPos.y)
          if (isValid) {
            if (pending.type !== 'hero_move') {
              const hero = activeFight?.heroes?.find(h => h.name === pending.hero_name)
              if (hero?.position) setCursorPos(hero.position)
            }
            activeDispatch('select', { x: cursorPos.x, y: cursorPos.y })
          }
        } else if (activeFight?.phase === 'hero_turn' && heroAtCursor && !loading && canActivateHero(heroAtCursor)) {
          activeDispatch('activate', { hero: heroAtCursor.name })
        }
        return
      }
      if ((e.key === 'm' || e.key === 'M') && !pending) {
        if (heroAtCursor?.activated && heroAtCursor?.move_available && !loading)
          activeDispatch('move', { hero: heroAtCursor.name })
        return
      }
      if ((e.key === 'a' || e.key === 'A') && !pending) {
        if (heroAtCursor?.activated && heroAtCursor?.attack_available && !loading)
          activeDispatch('attack', { hero: heroAtCursor.name })
        return
      }

      // Ability hotkeys
      if (!pending && !loading && heroAtCursor) {
        const hotkey = e.key.toLowerCase()
        const abilityIdx = heroAtCursor.abilities?.findIndex(a => a.hotkey === hotkey && a.is_castable)
        if (abilityIdx != null && abilityIdx >= 0) {
          const ability = heroAtCursor.abilities[abilityIdx]
          if (ability.variable_cost) {
            setXCostPrimed({
              heroName: heroAtCursor.name,
              abilityIdx,
              abilityName: ability.name,
              energy: ability.min_x ?? ability.energy_cost,
              minEnergy: ability.min_x ?? ability.energy_cost,
              maxEnergy: ability.max_x ?? heroAtCursor.current_energy,
              costDelta: ability.effective_cost - ability.energy_cost,
            })
          } else {
            activeDispatch('cast_ability', { hero: heroAtCursor.name, ability_index: abilityIdx, energy: ability.effective_cost })
          }
        }
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [mode, activeFight, cursorPos, xCostPrimed, loading, activeDispatch, seat])

  if (!meta) {
    return <div style={{ padding: 40 }}>Loading...</div>
  }

  const showLeaderboard = () => { setError(null); setLeaderboardFrom(mode); setLeaderboardBoard(mode === 'duo' ? 'duo' : 'solo'); setMode('leaderboard') }

  if (mode === 'leaderboard') {
    return (
      <LeaderboardScreen
        board={leaderboardBoard}
        onBoard={setLeaderboardBoard}
        onWatch={(row, fight) => { setWatching({ row, fight }); setMode('leaderboard_replay') }}
        onBack={() => setMode(leaderboardFrom)}
      />
    )
  }

  if (mode === 'leaderboard_replay') {
    return <ReplayScreen backLabel="Leaderboard" load={() => api.leaderboardReplay(watching.row, watching.fight)} onBack={() => setMode('leaderboard')} />
  }

  const leaveDuo = () => { duo.leave(); setError(null); setMode('home') }

  if (mode === 'home') {
    // After a page refresh, this tab's single-encounter fight is still on the server
    const fightInProgress = gameState && !['idle', 'game_over'].includes(gameState.phase)
    return (
      <HomeScreen
        onTutorial={() => { setError(null); setMode('tutorial_setup') }}
        onSingle={() => { setError(null); setMode('single_setup') }}
        onDuo={() => { setError(null); setMode('duo'); duo.create() }}
        onDuoCampaign={() => {
          if (lastCampaign() && !window.confirm('Start another two-player campaign? You can still get back to the one you have with its link.')) return
          setError(null)
          setMode('duo')
          duo.create(true)
        }}
        onContinueDuoCampaign={lastCampaign() ? () => { setError(null); setMode('duo'); duo.comeBack(lastCampaign()) } : null}
        onCampaign={() => { setError(null); setMode('campaign_setup') }}
        onLeaderboard={showLeaderboard}
        onReplay={() => { setError(null); setMode('replay') }}
        onResume={fightInProgress ? () => { setError(null); setMode('single_game') } : null}
        campaignWeek={campaignState?.campaign.week}
        onContinueCampaign={() => { setError(null); setMode(campaignMode(campaignState.campaign.phase)) }}
        tabCampaignWeek={account.tabCampaignWeek}
        onUseTabCampaign={handleUseTabCampaign}
        error={error}
        loading={loading}
      />
    )
  }

  if (mode === 'duo' && duo.status === 'in' && duo.campaign && !duo.fight) {
    return <DuoCampaignScreen meta={meta} duo={duo} onHome={leaveDuo} onLeaderboard={showLeaderboard} />
  }

  if (mode === 'duo' && (duo.status !== 'in' || !duo.fight)) {
    return <DuoLobby meta={meta} duo={duo} onBack={leaveDuo} />
  }

  if (mode === 'replay') {
    return <ReplayScreen onBack={() => setMode('home')} />
  }

  if (mode === 'single_setup' || mode === 'tutorial_setup') {
    return (
      <SetupScreen
        meta={meta}
        tutorial={mode === 'tutorial_setup'}
        onStart={handleStart}
        onBack={() => setMode('home')}
        error={error}
        loading={loading}
      />
    )
  }

  if (mode === 'campaign_setup') {
    return (
      <CampaignSetupScreen
        meta={meta}
        onStart={handleCampaignStart}
        onBack={() => setMode('home')}
        error={error}
        loading={loading}
      />
    )
  }

  if (mode === 'campaign_hub' || mode === 'campaign_loot' || mode === 'campaign_finished') {
    return (
      <CampaignScreen
        campaignState={campaignState}
        onAction={handleCampaignAction}
        onFightStart={handleCampaignFightStart}
        onHome={() => { setError(null); sessionStorage.removeItem(IN_CAMPAIGN_KEY); setMode('home') }}
        onLeaderboard={showLeaderboard}
        playerName={account.playerName}
        availableHeroes={meta.heroes}
        heroClasses={meta.hero_classes}
        error={error}
        loading={loading}
      />
    )
  }

  // Single game idle — shouldn't normally reach here since we route to setup, but handle gracefully
  if (mode === 'single_game' && (!gameState || gameState.phase === 'idle')) {
    return (
      <SetupScreen
        meta={meta}
        onStart={handleStart}
        onBack={() => setMode('home')}
        error={error}
        loading={loading}
      />
    )
  }

  const gameOver = activeFight?.phase === 'game_over'
  const showEnd = gameOver && !playback.step // only once the last turn has played out
  const pending = gameOver ? null : activeFight?.pending_interaction
  const fightResult = activeFight?.fight_result
  const validCoords = new Set(
    (activeFight?.phase === 'placement'
      ? activeFight.placement_zone
      : pending?.valid_choices || []
    ).map(c => `${c.x},${c.y}`)
  )

  // Two players: has this one asked for something that takes both?
  const voted = (vote) => mode === 'duo' && duo.room.votes[vote].includes(seat)

  const heroAttackMap = {}
  const heroMoveMap = {}
  if (activeFight?.heroes) {
    for (const h of ownHeroes) {
      if (h.activated && h.attack_available && h.position) {
        heroAttackMap[`${h.position.x},${h.position.y}`] = h.name
      }
      if (h.activated && h.move_available && h.position) {
        heroMoveMap[`${h.position.x},${h.position.y}`] = h.name
      }
    }
  }

  const handleCellAttack = (x, y) => {
    const heroName = heroAttackMap[`${x},${y}`]
    if (heroName && !pending && !loading) activeDispatch('attack', { hero: heroName })
  }

  const handleCellMove = (x, y) => {
    const heroName = heroMoveMap[`${x},${y}`]
    if (heroName && !pending && !loading) activeDispatch('move', { hero: heroName })
  }

  // Campaign fight header strip
  const campaign = mode === 'duo' ? duo.campaign : mode === 'campaign_fight' ? campaignState?.campaign : null
  const campaignFightHeader = campaign ? (
    <div style={{ background: '#0a0a14', borderBottom: '1px solid #333', padding: '4px 16px', display: 'flex', gap: 24, alignItems: 'center', fontSize: 13 }}>
      <span style={{ color: '#f1c40f' }}>Week <strong>{campaign.week}</strong></span>
      <span style={{ color: '#aaa' }}>vs <strong style={{ color: '#e74c3c' }}>{campaign.current_boss?.name || 'Boss'}</strong>
        {campaign.current_boss?.mode === 'heroic' && <span style={{ color: '#e67e22', marginLeft: 6 }}>(Heroic)</span>}
      </span>
      {campaign.fight_loot && (
        <span style={{ color: '#c8a96b' }}>
          Loot: <strong>{campaign.fight_loot.rolls}</strong> roll{campaign.fight_loot.rolls === 1 ? '' : 's'}
          {' · '}{campaign.fight_loot.next_rolls} at {campaign.fight_loot.next_milestone} damage
        </span>
      )}
      {!gameOver && <button
        onClick={mode === 'duo' ? () => activeDispatch('resign') : handleCampaignResign}
        disabled={loading || (mode === 'duo' && !!fightResult?.victory)}
        style={{ marginLeft: 'auto', background: '#5d1a1a', color: '#f66', border: '1px solid #7f1d1d', borderRadius: 3, padding: '2px 10px', fontSize: 11, cursor: 'pointer', opacity: loading ? 0.5 : 1 }}
      >
        {mode === 'duo' && voted('resign') ? 'Resign: waiting…' : 'Resign Fight'}
      </button>}
    </div>
  ) : null

  // A single fight can be left at any time: the server keeps it, and the home screen offers to resume it
  const exitToMenu = () => { playback.skip(); setXCostPrimed(null); setError(null); setMode('home') }
  const singleFightHeader = mode === 'single_game' && !showEnd ? (
    <div style={{ background: '#0a0a14', borderBottom: '1px solid #333', padding: '4px 16px', display: 'flex', alignItems: 'center', fontSize: 13 }}>
      <span style={{ color: '#aaa' }}>vs <strong style={{ color: '#e74c3c' }}>{meta.encounters.find(e => e.id === activeFight.encounter?.id)?.name || 'Boss'}</strong>
        {activeFight.encounter?.mode === 'heroic' && <span style={{ color: '#e67e22', marginLeft: 6 }}>(Heroic)</span>}
      </span>
      <button
        onClick={exitToMenu}
        disabled={loading}
        title="You can come back with Resume Fight on the menu"
        style={{ marginLeft: 'auto', background: '#2c3e50', color: '#ccc', border: '1px solid #444', borderRadius: 3, padding: '2px 10px', fontSize: 11, cursor: 'pointer', opacity: loading ? 0.5 : 1 }}
      >
        Exit to Menu
      </button>
    </div>
  ) : null

  const leaveFight = mode === 'duo' ? () => duo.leaveFight().catch(e => setError(e.message))
    : mode === 'campaign_fight' ? leaveCampaignFight
      : exitToMenu
  const leaveFightButton = (
    <button
      onClick={leaveFight}
      disabled={loading}
      style={{ background: '#1e6b3a', color: '#fff', fontSize: 11, padding: '2px 8px', borderRadius: 3 }}
    >{campaign ? 'Back to the campaign' : mode === 'duo' ? 'Fight again' : 'Back to the menu'}</button>
  )

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: 'calc(100vh - var(--site-bar-height, 0px))', overflow: 'hidden' }}>
      {campaignFightHeader}
      {singleFightHeader}
      {mode === 'duo' && <DuoHeader duo={duo} onBack={leaveDuo} onError={setError} />}
      <div style={{ display: 'flex', flex: 1, overflow: 'hidden' }}>
      {/* Left: hero panel */}
      <SidePanel side="left">
        <HeroPanel
          heroes={activeFight?.heroes}
          phase={activeFight?.phase}
          pending={pending}
          dispatch={activeDispatch}
          loading={loading || playback.active}
          undoAvailable={activeFight?.undo_available}
          duo={mode === 'duo' ? duo.room : null}
        />
      </SidePanel>

      {/* Center: map + log */}
      <div style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
        {error && (
          <div style={{ background: '#7f1d1d', padding: '6px 12px', fontSize: 13 }}>
            {error}
          </div>
        )}
        {activeFight?.phase === 'placement' && (
          <div style={{ background: '#1e3a5f', padding: '6px 12px', fontSize: 13 }}>
            {activeFight.placement_next_hero
              ? <>Placing: <strong>{activeFight.placement_next_hero}</strong> — click a blue cell</>
              : 'Your heroes are placed. Waiting for the other player.'}
          </div>
        )}
        {showEnd && !fightResult?.victory && (
          <div style={{ background: '#4a1010', padding: '6px 12px', fontSize: 13, display: 'flex', alignItems: 'center', gap: 8, borderBottom: '1px solid #c0392b' }}>
            <span style={{ flex: 1 }}>
              <strong style={{ color: '#ff6b5e' }}>Defeat!</strong> All your heroes have fallen. You dealt {fightResult.boss_damage} of {fightResult.boss_max_health} damage.
            </span>
            {leaveFightButton}
          </div>
        )}
        {fightResult?.victory && (
          <div style={{ background: '#4a3b0a', padding: '6px 12px', fontSize: 13, display: 'flex', alignItems: 'center', gap: 8, borderBottom: '1px solid #c8a96b' }}>
            <span style={{ flex: 1 }}>
              {activeFight.phase === 'victory'
                ? <><strong style={{ color: '#f1c40f' }}>Victory!</strong> The boss is beaten. End the fight, or keep going for {fightResult.next_milestone} damage.</>
                : showEnd
                  ? <><strong style={{ color: '#f1c40f' }}>Fight over:</strong> {fightResult.boss_damage} damage dealt (milestone <strong>{fightResult.milestone}</strong>).</>
                  : <><strong style={{ color: '#f1c40f' }}>Overtime:</strong> {fightResult.boss_damage} damage (milestone <strong>{fightResult.milestone}</strong>) · next {fightResult.next_milestone}</>}
            </span>
            {activeFight.phase === 'victory' && (
              <button
                onClick={() => activeDispatch('continue_fight')}
                disabled={loading}
                style={{ background: '#6c3483', color: '#fff', fontSize: 11, padding: '2px 8px', borderRadius: 3 }}
              >{voted('continue_fight') ? 'Keep fighting: waiting…' : 'Keep fighting'}</button>
            )}
            {showEnd && leaveFightButton}
            {!gameOver && (
              <button
                onClick={() => activeDispatch('end_fight')}
                disabled={loading}
                style={{ background: '#1e6b3a', color: '#fff', fontSize: 11, padding: '2px 8px', borderRadius: 3 }}
              >{voted('end_fight') ? 'End fight: waiting…' : 'End fight'}</button>
            )}
          </div>
        )}
        {activeFight?.phase === 'hero_turn' && !pending && !xCostPrimed && !fightResult?.victory && (
          <div style={{ background: '#14213a', color: '#9fb3cc', padding: '6px 12px', fontSize: 13 }}>
            {turnHint(activeFight, ownHeroes, duo.room?.activations)}
          </div>
        )}
        {activeFight?.other_choosing && (
          <div style={{ background: '#14213a', color: '#9fb3cc', padding: '6px 12px', fontSize: 13 }}>
            {activeFight.other_choosing} — waiting for the other player to choose
          </div>
        )}
        {pending && (
          <div style={{ background: '#1e3a5f', padding: '6px 12px', fontSize: 13, display: 'flex', alignItems: 'center', gap: 8 }}>
            <span style={{ flex: 1 }}>{interactionLabel(pending)} — click a highlighted cell</span>
            {pending.can_skip && <button
              onClick={() => activeDispatch('skip')}
              disabled={loading}
              style={{ background: '#1e6b3a', color: '#fff', fontSize: 11, padding: '2px 8px', borderRadius: 3 }}
            >
              Skip this part
            </button>}
            {pending.cancellable !== false && <button
              onClick={() => activeDispatch('cancel')}
              disabled={loading}
              style={{ background: '#7f1d1d', color: '#fff', fontSize: 11, padding: '2px 8px', borderRadius: 3 }}
            >
              Cancel
            </button>}
          </div>
        )}
        {xCostPrimed && (
          <div style={{ background: '#2d1e5f', padding: '6px 12px', fontSize: 13, display: 'flex', alignItems: 'center', gap: 8 }}>
            <span>Cast <strong>{xCostPrimed.abilityName}</strong> with X =</span>
            <button
              onClick={() => setXCostPrimed(p => ({ ...p, energy: Math.max(p.minEnergy, p.energy - 1) }))}
              style={{ background: '#444', color: '#fff', fontSize: 12, padding: '1px 6px', borderRadius: 3 }}
            >−</button>
            <strong style={{ color: '#f1c40f', minWidth: 14, textAlign: 'center' }}>{xCostPrimed.energy}</strong>
            <button
              onClick={() => setXCostPrimed(p => ({ ...p, energy: Math.min(p.maxEnergy, p.energy + 1) }))}
              style={{ background: '#444', color: '#fff', fontSize: 12, padding: '1px 6px', borderRadius: 3 }}
            >+</button>
            <span style={{ color: '#f1c40f' }}>(costs {Math.max(0, xCostPrimed.energy + (xCostPrimed.costDelta || 0))}⚡)</span>
            <span style={{ flex: 1, color: '#aaa', fontSize: 11 }}>— Enter to confirm, Esc to cancel</span>
            <button
              onClick={() => { activeDispatch('cast_ability', { hero: xCostPrimed.heroName, ability_index: xCostPrimed.abilityIdx, energy: xCostPrimed.energy }); setXCostPrimed(null) }}
              disabled={loading}
              style={{ background: '#6c3483', color: '#fff', fontSize: 11, padding: '2px 8px', borderRadius: 3 }}
            >Cast</button>
            <button
              onClick={() => setXCostPrimed(null)}
              style={{ background: '#7f1d1d', color: '#fff', fontSize: 11, padding: '2px 8px', borderRadius: 3 }}
            >Cancel</button>
          </div>
        )}

        <div style={{ flex: 1, overflowY: 'auto', display: 'flex', alignItems: 'safe center', justifyContent: 'safe center', padding: 16 }}>
          {activeFight?.map && (
            <GameBoard
              mapData={activeFight.map}
              figureNotes={activeFight.figure_notes}
              seat={seat ?? 0}
              playback={playback}
              validCoords={validCoords}
              pendingType={pending?.type || (activeFight.phase === 'placement' ? 'placement' : null)}
              onCellClick={handleCellClick}
              onCellMouseDown={handleCellMouseDown}
              onCellMouseUp={handleCellMouseUp}
              cursorPos={cursorPos}
              heroAttackMap={heroAttackMap}
              onCellAttack={handleCellAttack}
              heroMoveMap={heroMoveMap}
              onCellMove={handleCellMove}
              movePaths={pending?.move_paths}
            />
          )}
        </div>

        {/* Log */}
        <div style={{ height: 80, overflowY: 'auto', background: '#0f0f1a', padding: '4px 12px', fontSize: 12, borderTop: '1px solid #333' }}>
          {(activeFight?.log || []).slice().reverse().map((msg, i) => (
            <div key={i} style={{ color: '#aaa', lineHeight: 1.6 }}>{msg}</div>
          ))}
        </div>
      </div>

      {activeFight?.phase !== 'placement' && (
        <DamageMeter meter={activeFight?.meter} round={activeFight?.map?.current_round} />
      )}

      {/* Right: boss panel */}
      <SidePanel side="right">
        <BossPanel
          encounter={activeFight?.encounter}
          bossDisplay={activeFight?.boss_display}
          phase={activeFight?.phase}
          pending={pending}
          dispatch={activeDispatch}
          loading={loading || playback.active}
          mapRound={activeFight?.map?.current_round}
        />
      </SidePanel>
      </div>
    </div>
  )
}

// Used by Tab/Shift+Tab cursor cycling: does this hero have something actionable left this turn?
function heroNeedsAction(h) {
  if (!h.position) return false
  if (!h.activated) return h.can_activate
  return h.move_available || h.attack_available || h.abilities.some(a => a.is_castable)
}

// One line telling a new player what they can do now
function turnHint(fight, heroes, activations) {
  const waiting = heroes.filter(h => !h.owner && canActivateHero(h))
  const acting = heroes.some(h => h.activated && heroNeedsAction(h))
  const n = activations ?? fight.map.heroes_activated
  const next = !waiting.length ? 'No one else can activate this turn.'
    : n === 0 ? 'Your turn: the first hero you activate is free.'
      : `Activating another hero costs ${n} energy.`
  return `${next} ${acting ? 'Heroes with a gold border can still act.' : 'End Turn when you’re done.'}`
}

function interactionLabel(pending) {
  if (pending.message) return pending.message
  switch (pending.type) {
    case 'hero_move': return `Move ${pending.hero_name}`
    case 'hero_attack': return `Attack with ${pending.hero_name}`
    case 'choose_friendly_target': return 'Choose a friendly target'
    default: return 'Select a target'
  }
}
