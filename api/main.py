"""
FastAPI application for Tableraid.

Run with:  uvicorn api.main:app --reload  (from Tableraid/ directory)
"""

import contextlib
import functools
import inspect
import sys
import os
import signal
import threading
import time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import Optional

from api.game_session import GameSession
import api.game_session as _game_session_module

import combat_trace
import game_log
from api.serializers import serialize_session, TraceStepRecorder
from api.campaign_session import CampaignSession
from api.campaign_serializer import serialize_campaign_response
from api import replay as replay_mod
from api.duo import DuoRoom, Listeners, RoomFull
from api.duo_campaign import CampaignRoom
from api.leaderboard import DUO_BOARD, SOLO, Leaderboard
from api.reference import game_reference
from api.player_logs import PlayerLogs, player_id
from api.save_signing import SaveSigner
from api.session_store import SessionStore, PLAYER_PREFIX, RESTARTED_NOTE
from player import COOKIE_NAME, Player, player_from_cookie


async def identify_player(x_player_id: Optional[str] = Header(None)):
    # async on purpose: a plain function would run on another thread and set only its copy
    player_id.set(x_player_id)


@contextlib.asynccontextmanager
async def lifespan(_app):
    """End the two-player pages' open streams as soon as the server is told to stop: it waits for
    open requests before it shuts down (or reloads), and these would never finish."""
    def also_close(sig, previous):
        def handler(*args):
            duo_listeners.close()
            previous(*args)
        signal.signal(sig, handler)
    for sig in (signal.SIGINT, signal.SIGTERM):
        previous = signal.getsignal(sig)
        if callable(previous):
            with contextlib.suppress(ValueError):  # not the main thread, e.g. in a test
                also_close(sig, previous)
    yield


app = FastAPI(title="Tableraid API", dependencies=[Depends(identify_player)], lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Per-browser-tab sessions, keyed by client-generated UUID; a signed-in player's campaign is
# keyed by the player instead (see campaign_id). Everything here is also saved to
# disk after each command (api/session_store.py) and loaded back when next asked for.
sessions: dict[str, GameSession] = {}
campaign_sessions: dict[str, CampaignSession] = {}
duo_rooms: dict[str, DuoRoom] = {}  # two-player fights, by the code in their invite link
duo_listeners = Listeners()
store = SessionStore.from_env()
leaderboard = Leaderboard(store.save_dir)
save_signer = SaveSigner(store.save_dir)

# Every fight is logged to <time>_<encounter>.jsonl (see game_log.py / review_log.py)
player_logs = PlayerLogs.from_env()
game_log.REPLAY_ONLY_FILES = player_logs.per_player > 0

# Tabs nobody has used for a while are dropped from memory: games after IDLE_SECONDS (they stay
# on disk; if saving is off they're kept), replays, which aren't saved, after a day.
IDLE_SECONDS = 60 * 60
REPLAY_IDLE_SECONDS = 24 * 60 * 60
SWEEP_SECONDS = 5 * 60
DUO_PREFIX = 'duo:'  # a two-player fight's key in _last_used
_last_used: dict[str, float] = {}
_last_sweep = 0.0


# Requests that touch a game run one at a time. FastAPI runs these routes on a thread pool, so
# without this two quick requests (a double key press) could both pass a check like "can this
# hero afford to activate?" before either had paid. It also covers reads: they may load a
# game, and every game shares Python's one `random`, so nothing may use it mid-command.
_command_lock = threading.Lock()


def _locked(route, save):
    signature = inspect.signature(route)

    @functools.wraps(route)
    def wrapper(*args, **kwargs):
        session_id = signature.bind(*args, **kwargs).arguments.get('session_id')
        with _command_lock:
            if session_id is not None:
                _last_used[session_id] = time.monotonic()
            # Where a fight started by this request is logged; the lock makes this safe
            _game_session_module.DEFAULT_LOG_DIR = player_logs.current_dir()
            sweep_idle_sessions()
            try:
                return route(*args, **kwargs)
            finally:
                if save:
                    save_games(session_id)
    return wrapper


def one_at_a_time(route):
    """For routes that only read."""
    return _locked(route, save=False)


def command(route):
    """For routes that change a game: also saves it afterwards. Refused commands are saved
    too, because the game log numbers them (see session_store.dump_fight)."""
    return _locked(route, save=True)


def save_games(session_id: str):
    fight = sessions.get(session_id)
    if fight is not None and fight.map is not None:
        store.save('fight', session_id, fight)
    if session_id in campaign_sessions:
        store.save('campaign', session_id, campaign_sessions[session_id])


def _close_log(fight):
    if fight is not None and fight.game_log is not None:
        fight.game_log.close()


def sweep_idle_sessions():
    """Every SWEEP_SECONDS, drop idle tabs from memory and delete expired saves and logs."""
    global _last_sweep
    now = time.monotonic()
    if now - _last_sweep < SWEEP_SECONDS:
        return
    _last_sweep = now
    for session_id, used in list(_last_used.items()):
        if store.enabled and now - used > IDLE_SECONDS:
            _close_log(sessions.pop(session_id, None))
            cs = campaign_sessions.pop(session_id, None)
            _close_log(cs.current_fight if cs is not None else None)
            room = duo_rooms.pop(session_id.removeprefix(DUO_PREFIX), None)
            _close_log(room.session if room is not None else None)
        if now - used > REPLAY_IDLE_SECONDS:
            replays.pop(session_id, None)
            if (session_id not in sessions and session_id not in campaign_sessions
                    and session_id.removeprefix(DUO_PREFIX) not in duo_rooms):
                del _last_used[session_id]
    store.purge()
    player_logs.purge()


def get_session(session_id: str) -> GameSession:
    """This tab's single-encounter fight: from memory, else its save, else a new idle one."""
    if session_id not in sessions:
        loaded = store.load('fight', session_id)
        sessions[session_id] = loaded[0] if loaded else GameSession(allow_overtime=True)
        if loaded and not loaded[1]:
            store.save('fight', session_id, loaded[0])  # started over: don't do so again
    return sessions[session_id]


def find_campaign(session_id: str) -> Optional[CampaignSession]:
    """This tab's campaign, from memory or its save, or None if it has none."""
    if session_id not in campaign_sessions:
        loaded = store.load('campaign', session_id)
        if loaded is None:
            return None
        campaign_sessions[session_id] = loaded[0]
        if not loaded[1]:
            store.save('campaign', session_id, loaded[0])
    return campaign_sessions[session_id]


# ---------------------------------------------------------------------------
# Who is playing. Accounts belong to the main site (see player.py and docs/HOSTING.md)
# ---------------------------------------------------------------------------

NO_CAMPAIGN = "No campaign found. If you were signed in, sign in again to get back to yours."


def tab_id(session_id: str = Query(...)) -> str:
    """The browser tab's own id. It comes from the page, so it can't be let near players' keys."""
    if session_id.startswith(PLAYER_PREFIX):
        raise HTTPException(400, "Invalid session id")
    return session_id


# These two are dependencies, not helpers the routes call, so that they run before the route
# takes the command lock: checking a cookie may fetch the main site's key.
def current_player(request: Request) -> Optional[Player]:
    """The signed-in player, or None for a guest."""
    return player_from_cookie(request.cookies.get(COOKIE_NAME))


def campaign_id(tab: str = Depends(tab_id), player: Optional[Player] = Depends(current_player)) -> str:
    """What a campaign is kept under: the player if signed in, so it's there on their next
    visit and on any device, else the tab."""
    return PLAYER_PREFIX + player.id if player else tab


def give_tab_campaign_to_player(tab: str, session_id: str):
    """Move the campaign a guest played in this tab to the player they signed in as,
    in place of any the player had."""
    campaign = find_campaign(tab)
    # On disk under the player before the tab's copy goes, so a failure can't lose it
    if store.enabled and not store.save('campaign', session_id, campaign):
        raise HTTPException(500, "Your campaign couldn't be saved to your account. It's still in this tab.")
    campaign_sessions[session_id] = campaign
    del campaign_sessions[tab]
    store.delete('campaign', tab)


def refuse_if_restarted(before, fight):
    """If loading the save just now had to start the fight over, the command was meant for a
    board that's gone: tell the player instead of running it."""
    if before is None and RESTARTED_NOTE in fight.log_messages:
        raise HTTPException(409, RESTARTED_NOTE)


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------

class StartRequest(BaseModel):
    encounter: str
    heroes: list[str]
    mode: str = 'normal'
    items: Optional[list[list[str]]] = None  # item ids per hero, same order as heroes
    names: Optional[list[str]] = None  # what the player calls each hero, or '' to go by its class


class ActionRequest(BaseModel):
    type: str
    hero: Optional[str] = None
    ability_index: Optional[int] = None
    energy: Optional[int] = None
    x: Optional[int] = None
    y: Optional[int] = None


class CampaignCreateRequest(BaseModel):
    roster: list[str]
    names: Optional[list[str]] = None


class CampaignPartyRequest(BaseModel):
    hero_ids: list[str]


class CampaignEquipRequest(BaseModel):
    hero_id: str
    item_id: str


class CampaignFightStartRequest(BaseModel):
    mode: str = 'normal'


class CampaignImportRequest(BaseModel):
    save_string: str


class CampaignRosterAddRequest(BaseModel):
    archetype: str
    name: Optional[str] = None


class CampaignRenameRequest(BaseModel):
    hero_id: str
    name: str


class CampaignLootAssignRequest(BaseModel):
    assignments: list[dict]   # [{'item_id': str, 'hero_id': str}, ...]


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/api/health")
def health():
    """For a host's health check: the server is up."""
    return {'status': 'ok'}


@app.get("/api/meta")
@one_at_a_time
def get_meta():
    """Return available encounters, hero names and items, and the rules' numbers for the
    How to Play guide (not session-specific)."""
    from items import ITEM_REGISTRY
    tmp = GameSession()
    return {
        'encounters': tmp.get_encounters(),
        'heroes': tmp.get_hero_archetypes(),
        'items': [item.to_dict() for item in ITEM_REGISTRY.values()],
        **game_reference(),
    }


@app.get("/api/state")
@one_at_a_time
def get_state(session_id: str = Query(...)):
    """Return the full current game state for this session."""
    return serialize_session(get_session(session_id))


@app.post("/api/start")
@command
def start_game(req: StartRequest, session_id: str = Query(...)):
    """Start (or restart) a game with a given encounter and hero roster."""
    session = GameSession(allow_overtime=True)
    try:
        session.start_simple(req.encounter, req.heroes, mode=req.mode, items=req.items, names=req.names)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    sessions[session_id] = session  # only once it started: a refused start keeps the old game
    return serialize_session(session)


@app.post("/api/action")
@command
def submit_action(req: ActionRequest, session_id: str = Query(...)):
    """Submit a player action."""
    in_memory = sessions.get(session_id)
    session = get_session(session_id)
    refuse_if_restarted(in_memory, session)
    # Server-side action log
    parts = [req.type]
    if req.hero:
        parts.append(req.hero)
    if req.ability_index is not None:
        parts.append(f"ability#{req.ability_index}")
    if req.x is not None:
        parts.append(f"({req.x},{req.y})")
    print(f"  >> {' '.join(parts)}")
    try:
        steps = _dispatch_game_action(session, req)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return {**serialize_session(session), 'steps': steps}


# ---------------------------------------------------------------------------
# Campaign routes
# ---------------------------------------------------------------------------

def _dispatch_game_action(session: GameSession, req: ActionRequest):
    """Shared action dispatch logic used by both single-game and campaign fight routes.

    Returns the ordered animation steps (see combat_trace.py) the action produced,
    for the frontend to play back before showing the final state."""
    recorder = TraceStepRecorder(session)
    with combat_trace.recording(recorder):
        _run_game_action(session, req)
    return recorder.steps


def _run_game_action(session: GameSession, req: ActionRequest):
    match req.type:
        case "place_hero":
            session.action_place_hero(req.x, req.y)
        case "activate":
            session.action_activate_hero(req.hero)
        case "move":
            session.action_basic_move(req.hero)
        case "attack":
            session.action_basic_attack(req.hero)
        case "cast_ability":
            session.action_cast_ability(req.hero, req.ability_index, req.energy)
        case "select":
            session.action_select(req.x, req.y)
        case "end_turn":
            session.action_end_turn()
        case "restart_round":
            session.action_restart_round()
        case "undo":
            if session.placement_to_undo():
                session.action_undo_placement()
            else:
                session.action_undo()
        case "cancel":
            session.action_cancel()
        case "continue_fight":
            session.action_continue_fight()
        case "end_fight":
            session.action_end_fight()
        case _:
            raise ValueError(f"Unknown action type: {req.type}")


class CampaignOpenRequest(BaseModel):
    use_tab_campaign: bool = False


@app.post("/api/campaign/open")
@one_at_a_time
def campaign_open(req: CampaignOpenRequest, session_id: str = Depends(campaign_id), tab: str = Depends(tab_id),
                  player: Optional[Player] = Depends(current_player)):
    """What the page asks when it loads: who is playing, and their campaign if they have one.

    A player who signs in partway through a guest campaign keeps it. If they already have one,
    neither is touched: tab_campaign_week tells the page there's a choice to offer, and
    use_tab_campaign makes the tab's campaign replace the player's."""
    cs = find_campaign(session_id)
    tab_campaign = find_campaign(tab) if player else None
    if tab_campaign is not None and (cs is None or req.use_tab_campaign):
        give_tab_campaign_to_player(tab, session_id)
        cs, tab_campaign = tab_campaign, None
    return {
        'player': {'name': player.name} if player else None,
        'tab_campaign_week': tab_campaign.week if tab_campaign is not None else None,
        **(serialize_campaign_response(cs) if cs is not None else {'campaign': None, 'fight': None}),
    }


@app.post("/api/campaign/create")
@command
def campaign_create(req: CampaignCreateRequest, session_id: str = Depends(campaign_id)):
    cs = CampaignSession()
    try:
        cs.create(req.roster, req.names)
    except ValueError as e:
        raise HTTPException(400, str(e))
    campaign_sessions[session_id] = cs  # a refused create keeps the old campaign
    return serialize_campaign_response(cs)


@app.get("/api/campaign/state")
@one_at_a_time
def campaign_state(session_id: str = Depends(campaign_id)):
    cs = find_campaign(session_id)
    if cs is None:
        raise HTTPException(404, NO_CAMPAIGN)
    return serialize_campaign_response(cs)


@app.post("/api/campaign/party")
@command
def campaign_party(req: CampaignPartyRequest, session_id: str = Depends(campaign_id)):
    cs = find_campaign(session_id)
    if cs is None:
        raise HTTPException(404, NO_CAMPAIGN)
    try:
        cs.select_party(req.hero_ids)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return serialize_campaign_response(cs)


@app.post("/api/campaign/equip")
@command
def campaign_equip(req: CampaignEquipRequest, session_id: str = Depends(campaign_id)):
    """Switch a hero to another item they own."""
    cs = find_campaign(session_id)
    if cs is None:
        raise HTTPException(404, NO_CAMPAIGN)
    try:
        cs.equip_item(req.hero_id, req.item_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return serialize_campaign_response(cs)


@app.post("/api/campaign/fight/start")
@command
def campaign_fight_start(req: CampaignFightStartRequest = None, session_id: str = Depends(campaign_id)):
    cs = find_campaign(session_id)
    if cs is None:
        raise HTTPException(404, NO_CAMPAIGN)
    try:
        cs.start_fight(req.mode if req else 'normal')
    except ValueError as e:
        raise HTTPException(400, str(e))
    return serialize_campaign_response(cs)


@app.post("/api/campaign/fight/action")
@command
def campaign_fight_action(req: ActionRequest, session_id: str = Depends(campaign_id)):
    in_memory = campaign_sessions.get(session_id)
    cs = find_campaign(session_id)
    if cs is None:
        raise HTTPException(404, NO_CAMPAIGN)
    if cs.current_fight is None:
        raise HTTPException(400, "No active campaign fight")
    refuse_if_restarted(in_memory, cs.current_fight)
    parts = [req.type]
    if req.hero:
        parts.append(req.hero)
    if req.ability_index is not None:
        parts.append(f"ability#{req.ability_index}")
    if req.x is not None:
        parts.append(f"({req.x},{req.y})")
    print(f"  >> [campaign] {' '.join(parts)}")
    try:
        steps = _dispatch_game_action(cs.current_fight, req)
        ended = None
        if cs.current_fight.phase == 'game_over':
            if req.type != 'end_fight':  # the player hasn't seen how it ended yet
                ended = serialize_campaign_response(cs)
            cs.handle_fight_outcome()
    except ValueError as e:
        raise HTTPException(400, str(e))
    # ended: the campaign and fight as the last hero fell, for the page to show until the player
    # leaves. The outcome already counts, so closing the page doesn't undo a loss.
    return {**serialize_campaign_response(cs), 'steps': steps, 'ended': ended}


@app.post("/api/campaign/loot/assign")
@command
def campaign_loot_assign(req: CampaignLootAssignRequest, session_id: str = Depends(campaign_id)):
    cs = find_campaign(session_id)
    if cs is None:
        raise HTTPException(404, NO_CAMPAIGN)
    try:
        cs.assign_loot(req.assignments)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return serialize_campaign_response(cs)


@app.post("/api/campaign/fight/resign")
@command
def campaign_fight_resign(session_id: str = Depends(campaign_id)):
    cs = find_campaign(session_id)
    if cs is None:
        raise HTTPException(404, NO_CAMPAIGN)
    try:
        cs.resign_fight()
    except ValueError as e:
        raise HTTPException(400, str(e))
    return serialize_campaign_response(cs)


@app.post("/api/campaign/fight/farm")
@command
def campaign_fight_farm(req: CampaignFightStartRequest = None, session_id: str = Depends(campaign_id)):
    cs = find_campaign(session_id)
    if cs is None:
        raise HTTPException(404, NO_CAMPAIGN)
    try:
        cs.farm_fight(req.mode if req else 'normal')
    except ValueError as e:
        raise HTTPException(400, str(e))
    return serialize_campaign_response(cs)


@app.post("/api/campaign/week/end")
@command
def campaign_week_end(session_id: str = Depends(campaign_id)):
    cs = find_campaign(session_id)
    if cs is None:
        raise HTTPException(404, NO_CAMPAIGN)
    try:
        cs.end_week()
    except ValueError as e:
        raise HTTPException(400, str(e))
    return serialize_campaign_response(cs)


@app.post("/api/campaign/roster/add")
@command
def campaign_roster_add(req: CampaignRosterAddRequest, session_id: str = Depends(campaign_id)):
    cs = find_campaign(session_id)
    if cs is None:
        raise HTTPException(404, NO_CAMPAIGN)
    try:
        cs.add_roster_hero(req.archetype, req.name)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return serialize_campaign_response(cs)


@app.post("/api/campaign/roster/rename")
@command
def campaign_roster_rename(req: CampaignRenameRequest, session_id: str = Depends(campaign_id)):
    cs = find_campaign(session_id)
    if cs is None:
        raise HTTPException(404, NO_CAMPAIGN)
    try:
        cs.rename_hero(req.hero_id, req.name)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return serialize_campaign_response(cs)


@app.get("/api/campaign/export")
@one_at_a_time
def campaign_export(session_id: str = Depends(campaign_id)):
    cs = find_campaign(session_id)
    if cs is None:
        raise HTTPException(404, NO_CAMPAIGN)
    return {'save_string': save_signer.sign(cs.export_save())}


@app.post("/api/campaign/import")
@command
def campaign_import(req: CampaignImportRequest, session_id: str = Depends(campaign_id)):
    try:
        cs = CampaignSession.from_save(req.save_string, signed=save_signer.is_signed(req.save_string))
    except ValueError as e:
        raise HTTPException(400, str(e))
    campaign_sessions[session_id] = cs
    return serialize_campaign_response(cs)


# ---------------------------------------------------------------------------
# Two-player fights (see api/duo.py)
# ---------------------------------------------------------------------------

class DuoCreateRequest(BaseModel):
    campaign: bool = False  # a two-player campaign (api/duo_campaign.py) instead of one fight


class DuoJoinRequest(BaseModel):
    code: str
    token: Optional[str] = None


class DuoSeatRequest(BaseModel):
    """What every request from a player in a two-player fight says: which fight, and who they are."""
    code: str
    token: str
    since: Optional[int] = None


class DuoEncounterRequest(DuoSeatRequest):
    encounter: str


class DuoPartyRequest(DuoSeatRequest):
    heroes: list[str]
    items: list[list[str]]
    names: Optional[list[str]] = None
    ready: bool


class DuoActionRequest(ActionRequest, DuoSeatRequest):
    picks: list[tuple[int, int]] = []
    skip: bool = False
    preview: bool = False


class DuoCampaignRequest(DuoSeatRequest):
    """What a player does in a two-player campaign outside its fights: see CampaignRoom.campaign_command."""
    action: str
    hero_id: Optional[str] = None
    item_id: Optional[str] = None
    hero_ids: list[str] = []
    archetypes: list[str] = []
    names: Optional[list[str]] = None
    name: Optional[str] = None
    ballot: Optional[str] = None


def find_room(code: str) -> DuoRoom:
    if code not in duo_rooms:
        loaded = store.load('duo', code)
        if loaded is None:
            raise HTTPException(404, "This two-player fight doesn't exist any more.")
        duo_rooms[code] = loaded[0]
        if not loaded[1]:
            store.save('duo', code, loaded[0])
    _last_used[DUO_PREFIX + code] = time.monotonic()
    return duo_rooms[code]


def duo_seat(code: str, token: str) -> tuple[DuoRoom, int]:
    room = find_room(code)
    try:
        return room, room.seat_of(token)
    except PermissionError as e:
        raise HTTPException(403, str(e))


def duo_changed(room: DuoRoom):
    store.save('duo', room.code, room)
    duo_listeners.notify(room.code)


def duo_command(req: DuoSeatRequest, run) -> dict:
    """Run a command on the room for whoever sent it, tell both pages, and answer with the news."""
    room, seat = duo_seat(req.code, req.token)
    if room.restarted:
        room.restarted = False
        raise HTTPException(409, RESTARTED_NOTE)
    version = room.version
    try:
        choice = run(room, seat)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if room.version != version:
        duo_changed(room)
    return {**room.view(seat, duo_listeners.online(room), req.since), 'choice': choice}


def duo_join_room(room: DuoRoom, token, player):
    try:
        token = room.join(token, player.name if player else None, player_logs.current_dir())
    except RoomFull as e:
        raise HTTPException(409, str(e))
    duo_changed(room)
    return {'token': token, **room.view(room.seat_of(token), duo_listeners.online(room))}


@app.post("/api/duo/create")
@one_at_a_time
def duo_create(req: DuoCreateRequest = DuoCreateRequest(), player: Optional[Player] = Depends(current_player)):
    room = CampaignRoom() if req.campaign else DuoRoom()
    duo_rooms[room.code] = room
    _last_used[DUO_PREFIX + room.code] = time.monotonic()
    return duo_join_room(room, None, player)


@app.post("/api/duo/join")
@one_at_a_time
def duo_join(req: DuoJoinRequest, player: Optional[Player] = Depends(current_player)):
    """Take a seat, or come back to one with its token."""
    return duo_join_room(find_room(req.code), req.token, player)


@app.post("/api/duo/state")
@one_at_a_time
def duo_state(req: DuoSeatRequest):
    room, seat = duo_seat(req.code, req.token)
    return room.view(seat, duo_listeners.online(room), req.since)


@app.post("/api/duo/encounter")
@one_at_a_time
def duo_encounter(req: DuoEncounterRequest):
    return duo_command(req, lambda room, seat: room.set_encounter(req.encounter))


@app.post("/api/duo/party")
@one_at_a_time
def duo_party(req: DuoPartyRequest):
    return duo_command(req, lambda room, seat: room.set_party(seat, req.heroes, req.items, req.ready, req.names))


@app.post("/api/duo/free_seat")
@one_at_a_time
def duo_free_seat(req: DuoSeatRequest):
    return duo_command(req, lambda room, seat: room.free_other_seat(seat, duo_listeners.online(room)))


@app.post("/api/duo/leave_fight")
@one_at_a_time
def duo_leave_fight(req: DuoSeatRequest):
    return duo_command(req, lambda room, seat: room.leave_fight())


@app.post("/api/duo/action")
@one_at_a_time
def duo_action(req: DuoActionRequest):
    return duo_command(req, lambda room, seat: room.command(
        seat, req.type, req.hero, req.ability_index, req.energy, req.x, req.y, req.picks, req.skip, req.preview))


@app.post("/api/duo/campaign")
@one_at_a_time
def duo_campaign(req: DuoCampaignRequest):
    def run(room, seat):
        if not isinstance(room, CampaignRoom):
            raise ValueError("This isn't a campaign")
        room.campaign_command(seat, req.action, req.hero_id, req.item_id, req.hero_ids, req.archetypes,
                              req.names, req.name, req.ballot)
    return duo_command(req, run)


@one_at_a_time
def _check_seat(code: str, token: str):
    duo_seat(code, token)


@app.get("/api/duo/events")
def duo_events(code: str = Query(...), token: str = Query(...)):
    """A stream that says when there's news, which the page then gets from /api/duo/state."""
    _check_seat(code, token)
    return StreamingResponse(duo_listeners.stream(code, token), media_type='text/event-stream',
                             headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})


# ---------------------------------------------------------------------------
# Leaderboard (see api/leaderboard.py)
# ---------------------------------------------------------------------------

class LeaderboardSubmitRequest(BaseModel):
    name: Optional[str] = None


class DuoLeaderboardRequest(DuoSeatRequest):
    name: Optional[str] = None


def submit_to_leaderboard(board: str, campaign: CampaignSession, name: str) -> dict:
    try:
        leaderboard.submit(board, campaign, name)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except OSError as e:
        print(f"[leaderboard] could not save: {e!r}")
        raise HTTPException(500, "The leaderboard couldn't be saved. Try again later.")
    return leaderboard.view([campaign.campaign_id])


@app.get("/api/leaderboard")
@one_at_a_time
def get_leaderboard(code: Optional[str] = Query(None), session_id: str = Depends(campaign_id)):
    """Both boards, with this page's own campaigns marked. code: its two-player campaign, if any."""
    own = []
    cs = find_campaign(session_id)
    if cs is not None:
        own.append(cs.campaign_id)
    if code:
        with contextlib.suppress(HTTPException):  # that campaign is gone
            room = find_room(code)
            if isinstance(room, CampaignRoom):
                own.append(room.campaign.campaign_id)
    return leaderboard.view(own)


@app.post("/api/campaign/leaderboard")
@command
def campaign_submit_score(req: LeaderboardSubmitRequest, session_id: str = Depends(campaign_id),
                          player: Optional[Player] = Depends(current_player)):
    """Put this campaign on the leaderboard, or update it there. A signed-in player goes by their own name."""
    cs = find_campaign(session_id)
    if cs is None:
        raise HTTPException(404, NO_CAMPAIGN)
    return submit_to_leaderboard(SOLO, cs, player.name if player else req.name)


@app.post("/api/duo/leaderboard")
@one_at_a_time
def duo_submit_score(req: DuoLeaderboardRequest):
    """The same for a two-player campaign. Either player can."""
    room, _seat = duo_seat(req.code, req.token)
    if not isinstance(room, CampaignRoom):
        raise HTTPException(400, "This isn't a campaign")
    view = submit_to_leaderboard(DUO_BOARD, room.campaign, req.name or ' & '.join(n or 'Guest' for n in room.names))
    store.save('duo', room.code, room)  # a campaign from before the leaderboard has only now got its id
    return view


# ---------------------------------------------------------------------------
# Replays (see api/replay.py)
# ---------------------------------------------------------------------------

replays: dict[str, "replay_mod.Replay"] = {}


class ReplayLoadRequest(BaseModel):
    file: str


class ReplayImportRequest(BaseModel):
    text: str


class ReplaySeekRequest(BaseModel):
    index: int


def get_replay(session_id: str):
    r = replays.get(session_id)
    if r is None:
        raise HTTPException(400, "No replay loaded")
    return r


@app.get("/api/replay/logs")
def replay_logs():
    # per_player: how many of this browser's fights are kept, or 0 if the list is everyone's
    return {'logs': replay_mod.list_logs(player_logs.current_dir()), 'per_player': player_logs.per_player}


@app.post("/api/replay/load")
@one_at_a_time
def replay_load(req: ReplayLoadRequest, session_id: str = Query(...)):
    try:
        r = replay_mod.open_replay(req.file, player_logs.current_dir())
    except FileNotFoundError:
        raise HTTPException(404, f"No such log: {req.file}")
    except ValueError as e:
        raise HTTPException(400, str(e))
    replays[session_id] = r
    return {'meta': r.meta(), 'frame': r.frame()}


@app.post("/api/replay/export")
@one_at_a_time
def replay_export(req: ReplayLoadRequest):
    """A listed replay as a file to send to someone: {'name', 'text'}."""
    try:
        return replay_mod.export_replay(req.file, player_logs.current_dir())
    except FileNotFoundError:
        raise HTTPException(404, f"No such log: {req.file}")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/replay/import")
@one_at_a_time
def replay_import(req: ReplayImportRequest, session_id: str = Query(...)):
    """Open the text of a replay file, as /api/replay/load does a listed one. It isn't kept."""
    try:
        r = replay_mod.import_replay(req.text)
    except ValueError as e:
        raise HTTPException(400, str(e))
    replays[session_id] = r
    return {'meta': r.meta(), 'frame': r.frame()}


class LeaderboardReplayRequest(BaseModel):
    row: str
    fight: str


@app.post("/api/leaderboard/replay")
@one_at_a_time
def leaderboard_replay(req: LeaderboardReplayRequest, session_id: str = Query(...)):
    """Open the fight behind a leaderboard row's kill, as /api/replay/load does a listed one. Anyone can."""
    try:
        r = leaderboard.open_replay(req.row, req.fight)
    except FileNotFoundError:
        raise HTTPException(404, "There is no replay of that fight.")
    except ValueError as e:
        raise HTTPException(400, str(e))
    replays[session_id] = r
    return {'meta': r.meta(), 'frame': r.frame()}


@app.post("/api/replay/step")
@one_at_a_time
def replay_step(session_id: str = Query(...)):
    return get_replay(session_id).step()


@app.post("/api/replay/seek")
@one_at_a_time
def replay_seek(req: ReplaySeekRequest, session_id: str = Query(...)):
    return get_replay(session_id).seek(req.index)


# ---------------------------------------------------------------------------
# Serve React frontend (after `npm run build` → frontend/dist/)
# ---------------------------------------------------------------------------

_frontend_dist = os.path.join(os.path.dirname(__file__), '..', 'frontend', 'dist')


class FrontendFiles(StaticFiles):
    """Has browsers check for a newer page every time (a quick "not changed" when there isn't one).
    Without this they may keep an old page after an update, which can't draw what the new engine sends.
    Files in assets/ have a new name whenever they change, so those can be kept."""
    def file_response(self, full_path, *args, **kwargs):
        response = super().file_response(full_path, *args, **kwargs)
        in_assets = os.path.basename(os.path.dirname(full_path)) == 'assets'
        response.headers['Cache-Control'] = 'public, max-age=31536000, immutable' if in_assets else 'no-cache'
        return response


if os.path.isdir(_frontend_dist):
    app.mount("/", FrontendFiles(directory=_frontend_dist, html=True), name="frontend")

