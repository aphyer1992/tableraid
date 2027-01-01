const BASE = '/api'

// Unique ID for this browser tab, cleared when the tab is closed.
function getSessionId() {
  let id = sessionStorage.getItem('tableraid_session_id')
  if (!id) {
    id = crypto.randomUUID()
    sessionStorage.setItem('tableraid_session_id', id)
  }
  return id
}

// Unique ID for this browser, kept across tabs and visits: a hosted server lists only this
// browser's fights under Watch Replay (api/player_logs.py).
function getPlayerId() {
  let id = localStorage.getItem('tableraid_player_id')
  if (!id) {
    id = crypto.randomUUID()
    localStorage.setItem('tableraid_player_id', id)
  }
  return id
}

async function request(path, options = {}) {
  const sid = getSessionId()
  // Append session_id as a query param so GET requests can carry it too
  const url = BASE + path + (path.includes('?') ? '&' : '?') + 'session_id=' + sid
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', 'X-Player-Id': getPlayerId() },
    ...options,
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw Object.assign(new Error(err.detail || 'Request failed'), { status: res.status })
  }
  return res.json()
}

export const api = {
  getMeta: () => request('/meta'),
  getState: () => request('/state'),
  // mode: 'normal' | 'heroic'; items: one list of item ids per hero (same order as heroes)
  start: (encounter, heroes, mode = 'normal', items = null, names = null) =>
    request('/start', { method: 'POST', body: JSON.stringify({ encounter, heroes, mode, items, names }) }),
  action: (type, extra = {}) =>
    request('/action', { method: 'POST', body: JSON.stringify({ type, ...extra }) }),

  // Campaign
  campaignCreate: (roster, names) =>
    request('/campaign/create', { method: 'POST', body: JSON.stringify({ roster, names }) }),
  campaignState: () => request('/campaign/state'),
  // Who is playing ({ player: { name } | null }) and their campaign, if any
  campaignOpen: (use_tab_campaign = false) =>
    request('/campaign/open', { method: 'POST', body: JSON.stringify({ use_tab_campaign }) }),
  campaignParty: (hero_ids) =>
    request('/campaign/party', { method: 'POST', body: JSON.stringify({ hero_ids }) }),
  // Switch a hero to another item they own
  campaignEquip: (hero_id, item_id) =>
    request('/campaign/equip', { method: 'POST', body: JSON.stringify({ hero_id, item_id }) }),
  campaignFightStart: (mode = 'normal') =>
    request('/campaign/fight/start', { method: 'POST', body: JSON.stringify({ mode }) }),
  campaignFightFarm: (mode = 'normal') =>
    request('/campaign/fight/farm', { method: 'POST', body: JSON.stringify({ mode }) }),
  campaignEndWeek: () =>
    request('/campaign/week/end', { method: 'POST', body: JSON.stringify({}) }),
  campaignFightAction: (type, extra = {}) =>
    request('/campaign/fight/action', { method: 'POST', body: JSON.stringify({ type, ...extra }) }),
  campaignLootAssign: (assignments) =>
    request('/campaign/loot/assign', { method: 'POST', body: JSON.stringify({ assignments }) }),
  campaignFightResign: () =>
    request('/campaign/fight/resign', { method: 'POST', body: JSON.stringify({}) }),
  campaignRosterAdd: (archetype, name) =>
    request('/campaign/roster/add', { method: 'POST', body: JSON.stringify({ archetype, name }) }),
  campaignRosterRename: (hero_id, name) =>
    request('/campaign/roster/rename', { method: 'POST', body: JSON.stringify({ hero_id, name }) }),
  campaignExport: () => request('/campaign/export'),
  campaignImport: (save_string) =>
    request('/campaign/import', { method: 'POST', body: JSON.stringify({ save_string }) }),

  // Leaderboard (api/leaderboard.py): { solo: [row], duo: [row] }, as do the submits.
  // code: this browser's two-player campaign, so its row can be marked
  leaderboard: (code = null) => request('/leaderboard' + (code ? `?code=${encodeURIComponent(code)}` : '')),
  // Opens the fight behind a row's kill, as replayLoad does
  leaderboardReplay: (row, fight) => request('/leaderboard/replay', { method: 'POST', body: JSON.stringify({ row, fight }) }),
  campaignSubmitScore: (name) =>
    request('/campaign/leaderboard', { method: 'POST', body: JSON.stringify({ name }) }),
  duoSubmitScore: (seat, name) =>
    request('/duo/leaderboard', { method: 'POST', body: JSON.stringify({ ...seat, name }) }),

  // Two-player fights (api/duo.py). seat: { code, token }, plus since: the version this page has
  // campaign: a two-player campaign (api/duo_campaign.py) instead of one fight
  duoCreate: (campaign = false) => request('/duo/create', { method: 'POST', body: JSON.stringify({ campaign }) }),
  // Outside the campaign's fights. action: 'roster' | 'recruit' | 'rename' | 'equip' | 'party' | 'ballot' | 'take' | 'pass'
  duoCampaign: (seat, action, extra = {}) =>
    request('/duo/campaign', { method: 'POST', body: JSON.stringify({ ...seat, action, ...extra }) }),
  duoJoin: (code, token = null) => request('/duo/join', { method: 'POST', body: JSON.stringify({ code, token }) }),
  duoState: (seat) => request('/duo/state', { method: 'POST', body: JSON.stringify(seat) }),
  duoEncounter: (seat, encounter) => request('/duo/encounter', { method: 'POST', body: JSON.stringify({ ...seat, encounter }) }),
  duoParty: (seat, heroes, items, names, ready) =>
    request('/duo/party', { method: 'POST', body: JSON.stringify({ ...seat, heroes, items, names, ready }) }),
  duoAction: (seat, action) => request('/duo/action', { method: 'POST', body: JSON.stringify({ ...seat, ...action }) }),
  duoFreeSeat: (seat) => request('/duo/free_seat', { method: 'POST', body: JSON.stringify(seat) }),
  duoLeaveFight: (seat) => request('/duo/leave_fight', { method: 'POST', body: JSON.stringify(seat) }),
  // Says when there's news to fetch
  duoEvents: ({ code, token }) =>
    new EventSource(`${BASE}/duo/events?code=${encodeURIComponent(code)}&token=${encodeURIComponent(token)}`),

  // Replays (api/replay.py)
  replayLogs: () => request('/replay/logs'),
  replayLoad: (file) => request('/replay/load', { method: 'POST', body: JSON.stringify({ file }) }),
  // A replay as a file to send to someone ({ name, text }), and opening the text of one
  replayExport: (file) => request('/replay/export', { method: 'POST', body: JSON.stringify({ file }) }),
  replayImport: (text) => request('/replay/import', { method: 'POST', body: JSON.stringify({ text }) }),
  replayStep: () => request('/replay/step', { method: 'POST', body: JSON.stringify({}) }),
  replaySeek: (index) => request('/replay/seek', { method: 'POST', body: JSON.stringify({ index }) }),
}
