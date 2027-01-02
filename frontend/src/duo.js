// A two-player fight as this page sees it (server: api/duo.py).
//
// The server holds no half-made choices: this page keeps the action being chosen (`draft`: the
// command and the squares picked so far) and sends it again with each pick. The server answers
// with the next choice, or carries it out. So cancelling is only forgetting the draft.
// A choice in the enemy turn (a boss card's) is the server's instead: it's in the fight, not a draft.

import { useState, useEffect, useCallback, useRef } from 'react'
import { api } from './api.js'

const tokenKey = (code) => `tableraid_duo_${code}`
const CAMPAIGN_KEY = 'tableraid_duo_campaign' // the code of the campaign this browser last played
const HERO_ACTIONS = ['activate', 'move', 'attack', 'cast_ability']

export const codeInAddress = () => new URLSearchParams(window.location.search).get('duo')
export const inviteLink = (code) => `${window.location.origin}/?duo=${code}`

export const lastCampaign = () => localStorage.getItem(CAMPAIGN_KEY)

function showInAddress(code) {
  window.history.replaceState(null, '', code ? `/?duo=${code}` : '/')
}

// playback: from usePlayback. Returns { status, seat, room, fight, ... }; status is null (not in
// one), 'joining', 'choose' (this browser already has a place in it: come back, or join as the
// other player?), 'in' or 'failed'.
export function useDuo(playback) {
  const [status, setStatus] = useState(null)
  const [error, setError] = useState(null)
  const [offline, setOffline] = useState(false)
  const [seat, setSeat] = useState(null) // { code, token }
  const [view, setView] = useState(null) // the server's latest { duo, fight, campaign }
  const [draft, setDraft] = useState(null) // { command, pending }
  const seatRef = useRef(null)
  const viewRef = useRef(null)
  const draftRef = useRef(null)
  const busyRef = useRef(false)
  // The finished fight ({ fight, campaign }), once the other player has left it and this one hasn't
  const [held, setHeld] = useState(null)
  const leavingRef = useRef(false)
  const addPlayback = playback.add
  const skipPlayback = playback.skip

  const keepDraft = useCallback((d) => { draftRef.current = d; setDraft(d) }, [])

  // Take in news from the server, unless something newer got here first. Returns whether the
  // other player (or the enemy turn) changed the board.
  const apply = useCallback((res) => {
    const had = viewRef.current
    if (had && res.duo.version < had.duo.version) return false
    viewRef.current = { duo: res.duo, fight: res.fight, campaign: res.campaign ?? null }
    setView(viewRef.current)
    const news = had ? res.updates.filter(u => u.version > had.duo.version) : []
    for (const u of news) addPlayback(u.steps, u.seat === 1 - res.duo.seat)
    if (res.fight) setHeld(null)
    else if (had?.fight?.phase === 'game_over' && !leavingRef.current) setHeld({ fight: had.fight, campaign: had.campaign })
    else if (had?.fight) skipPlayback()
    return news.some(u => u.seat !== res.duo.seat)
  }, [addPlayback, skipPlayback])

  const withVersion = () => ({ ...seatRef.current, since: viewRef.current?.duo.version ?? null })

  // The other player did something while this one was choosing: is the choice still the same?
  const refreshDraft = useCallback(async () => {
    const d = draftRef.current
    if (!d) return
    try {
      const res = await api.duoAction(withVersion(), { ...d.command, picks: d.pending.picks, preview: true })
      if (draftRef.current === d) keepDraft(res.choice && { ...d, pending: res.choice })
      apply(res)
    } catch {
      if (draftRef.current === d) keepDraft(null)
    }
  }, [apply, keepDraft])

  const lost = useCallback((e) => { // e.g. the other player gave this seat to someone else
    if (e.status !== 403 && e.status !== 404) return false
    setStatus('failed')
    setError(e.message)
    return true
  }, [])

  const refresh = useCallback(async () => {
    try {
      if (apply(await api.duoState(withVersion()))) await refreshDraft()
    } catch (e) {
      lost(e) // anything else: the stream says when the server is back
    }
  }, [apply, refreshDraft, lost])

  // Live updates. News that arrives while fetching news means one more fetch afterwards.
  useEffect(() => {
    if (!seat) return
    let fetching = false
    let again = false
    const onNews = async () => {
      if (fetching) { again = true; return }
      fetching = true
      do { again = false; await refresh() } while (again)
      fetching = false
    }
    let events
    let retry
    const connect = () => {
      events = api.duoEvents(seat)
      events.onmessage = () => { setOffline(false); onNews() }
      events.onerror = () => {
        setOffline(true)
        // The browser reconnects by itself unless the server answered with an error
        if (events.readyState === EventSource.CLOSED) {
          onNews()
          retry = setTimeout(connect, 3000)
        }
      }
    }
    connect()
    return () => { clearTimeout(retry); events.close() }
  }, [seat, refresh])

  const enter = useCallback((res) => {
    const code = res.duo.code
    sessionStorage.setItem(tokenKey(code), res.token)
    localStorage.setItem(tokenKey(code), res.token)
    if (res.campaign) localStorage.setItem(CAMPAIGN_KEY, code)
    showInAddress(code)
    viewRef.current = null
    setHeld(null)
    skipPlayback()
    keepDraft(null)
    apply({ ...res, updates: [] })
    seatRef.current = { code, token: res.token }
    setSeat(seatRef.current)
    setStatus('in')
  }, [apply, keepDraft, skipPlayback])

  const attempt = useCallback(async (ask) => {
    setStatus('joining')
    setError(null)
    try {
      enter(await ask())
    } catch (e) {
      setStatus('failed')
      setError(e.message)
    }
  }, [enter])

  const create = useCallback((campaign = false) => attempt(() => api.duoCreate(campaign)), [attempt])
  const join = useCallback((code, token) => attempt(async () => {
    try {
      return await api.duoJoin(code, token)
    } catch (e) {
      if (e.status === 404 && lastCampaign() === code) localStorage.removeItem(CAMPAIGN_KEY)
      throw e
    }
  }), [attempt])

  // From an invite link, or after refreshing the page
  const open = useCallback((code) => {
    const here = sessionStorage.getItem(tokenKey(code))
    if (here) join(code, here)
    else if (localStorage.getItem(tokenKey(code))) setStatus('choose')
    else join(code, null)
  }, [join])
  const comeBack = useCallback((code) => join(code, localStorage.getItem(tokenKey(code))), [join])

  const leave = useCallback(() => {
    showInAddress(null)
    seatRef.current = viewRef.current = null
    keepDraft(null)
    setSeat(null)
    setView(null)
    setHeld(null)
    setStatus(null)
    setError(null)
    setOffline(false)
    skipPlayback()
  }, [keepDraft, skipPlayback])

  // Requests other than fight commands. Throws what the server says if it refuses.
  const ask = useCallback(async (request) => {
    try {
      apply(await request(withVersion()))
    } catch (e) {
      if (!lost(e)) throw e
    }
  }, [apply, lost])

  // Leave a finished fight. The other player keeps seeing it until they leave too.
  const leaveFight = useCallback(async () => {
    setHeld(null)
    skipPlayback()
    if (!viewRef.current?.fight) return // the other player left first
    leavingRef.current = true
    try {
      await ask(api.duoLeaveFight)
    } catch (e) {
      await refresh() // both may have left at the same moment
      if (viewRef.current?.fight) throw e
    } finally {
      leavingRef.current = false
    }
  }, [ask, refresh, skipPlayback])

  // A fight command, as App's dispatch takes them. Returns the choice to make next, if any.
  const act = useCallback(async (type, extra = {}) => {
    if (type === 'cancel') { keepDraft(null); return null }
    if (busyRef.current) return draftRef.current?.pending ?? null
    const d = draftRef.current
    let command = { type, ...extra }
    let picks = []
    if (type === 'select' || type === 'skip') {
      if (d) {
        command = d.command
        picks = type === 'select' ? [...d.pending.picks, [extra.x, extra.y]] : d.pending.picks
      } else if (type === 'skip' || !viewRef.current?.fight?.pending_interaction) return null
    }
    busyRef.current = true
    try {
      const res = await api.duoAction(withVersion(), { ...command, picks, skip: type === 'skip' })
      const next = res.choice ? { command, pending: res.choice } : null
      if (next || HERO_ACTIONS.includes(command.type)) keepDraft(next)
      apply(res)
      if (res.choice?.notice) throw new Error(res.choice.notice)
      return res.choice
    } catch (e) {
      if (lost(e)) return null
      if (type === 'select' && e.status) keepDraft(null)
      if (e.status) refresh()
      throw e
    } finally {
      busyRef.current = false
    }
  }, [apply, keepDraft, lost, refresh])

  return {
    status, error, offline, seat,
    room: view?.duo ?? null,
    held: held !== null,
    fight: held ? held.fight : view?.fight ? { ...view.fight, pending_interaction: draft?.pending ?? view.fight.pending_interaction } : null,
    campaign: (held ?? view)?.campaign ?? null, // in a two-player campaign, what CampaignScreen shows
    create, open, join, comeBack, leave, leaveFight, ask, act,
  }
}
