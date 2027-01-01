"""
Two players in one fight, each with their own heroes, both acting in the same hero turn.

A DuoRoom is one such game: who holds its two seats, the parties they picked, and the
GameSession they share. The routes are in api/main.py (/api/duo/...), which runs one command
at a time, so two clicks at the same moment are still handled one after the other.

How the players stay out of each other's way:
  - Choosing is private. In a one-player fight, pressing Move leaves the game waiting for a
    destination. Here that would block the other player, so an action isn't started until every
    choice in it is made: the page sends the action with the choices so far (`picks`), the room
    rehearses it (GameSession.rehearsal) and answers with the next choice, or carries it out if
    there is none left. If a pick has stopped being possible, e.g. the other player just moved to
    that square, the player is asked again and nothing has been spent.
  - Each player commands their own heroes, and undoes their own actions, only as long as the
    other player hasn't acted since: undo puts the whole board back. Placing heroes is the
    exception: each can take back their own, whatever the other has placed in the meantime.
  - What affects both (VOTES: ending the turn, restarting the round, ending a won fight)
    happens once both have asked for it.

What is carried out are ordinary GameSession actions, so logs, replays and saves need nothing special.

A choice asked for in the enemy turn (GameController.request_choice from a boss card, e.g.
Comorragh's Visage of Terror) is different: the fight itself waits for it. Only the player whose
hero it's about is shown it, and answers with a plain 'select'. The other one sees who is choosing.
"""

import asyncio
import collections
import json
import os
import secrets
import shutil
import threading
import zlib

import combat_trace
from api.game_session import ENCOUNTER_REGISTRY, GameSession
from api.serializers import TraceStepRecorder, serialize_pending_interaction, serialize_session
from encounters.encounter_base import DUO

VOTES = {
    'end_turn': GameSession.action_end_turn,
    'restart_round': GameSession.action_restart_round,
    'continue_fight': GameSession.action_continue_fight,
    'end_fight': GameSession.action_end_fight,
}
HERO_ACTIONS = ('activate', 'move', 'attack', 'cast_ability')
UPDATES_KEPT = 8  # animations a page can catch up on; one that is further behind just gets the board


class RoomFull(ValueError):
    pass


class DuoRoom:
    def __init__(self, code: str = None, encounter: str = 'sael'):
        self.code = code or secrets.token_urlsafe(8)
        self.encounter = encounter
        self.mode = DUO
        self.seats = [None, None]    # each player's secret, which proves a request is theirs
        self.names = [None, None]    # only known for players signed in to the main site
        self.log_dirs = [None, None]  # where each player's Watch Replay looks
        self.parties = [None, None]  # {'heroes': [class, ...], 'items': [[item id, ...], ...]}
        self.ready = [False, False]
        self.session = None          # the fight, once both are ready
        self.votes = {kind: set() for kind in VOTES}
        self.version = 0             # goes up with every change, so a page can tell old news from new
        self._updates = collections.deque(maxlen=UPDATES_KEPT)
        self.restarted = False       # the save couldn't be resumed: tell whoever acts first

    # ------------------------------------------------------------------ seats

    def seat_of(self, token) -> int:
        """Whose request this is. Raises PermissionError if it's nobody's here."""
        if not token or token not in self.seats:
            raise PermissionError("You don't have a place in this fight any more.")
        return self.seats.index(token)

    def join(self, token=None, name=None, log_dir=None) -> str:
        """Come back to the seat `token` is for, or take a free one. Returns the seat's token."""
        if not token or token not in self.seats:
            if None not in self.seats:
                raise RoomFull("This fight already has two players.")
            token = secrets.token_urlsafe(16)
            self.seats[self.seats.index(None)] = token
        seat = self.seats.index(token)
        self.names[seat], self.log_dirs[seat] = name, log_dir
        self.version += 1
        return token

    def free_other_seat(self, seat: int, online: list):
        """Let someone else, or the same person on another device, take over from a player who left."""
        if online[1 - seat]:
            raise ValueError("The other player is still here.")
        self.seats[1 - seat] = self.names[1 - seat] = self.log_dirs[1 - seat] = None
        for votes in self.votes.values():
            votes.discard(1 - seat)
        self.version += 1

    # ------------------------------------------------------------------ choosing the boss and parties

    def set_encounter(self, encounter: str):
        """Either player can change the boss until the fight starts. Both then have to say they're ready again."""
        if self.session is not None:
            raise ValueError("The fight has already started")
        if encounter not in ENCOUNTER_REGISTRY or self.mode not in ENCOUNTER_REGISTRY[encounter].DUO_MODES:
            raise ValueError("That boss can't be fought with two players")
        if encounter == self.encounter:
            return
        if ENCOUNTER_REGISTRY[encounter].DUO_PARTY_SIZE != ENCOUNTER_REGISTRY[self.encounter].DUO_PARTY_SIZE:
            self.parties = [None, None]
        self.encounter = encounter
        self.ready = [False, False]
        self.version += 1

    def set_party(self, seat: int, heroes: list, items: list, ready: bool, names: list = None):
        """A player's party; names has what they call each hero, or '' to go by its class. The fight starts when both are ready."""
        if self.session is not None:
            raise ValueError("The fight has already started")
        size = ENCOUNTER_REGISTRY[self.encounter].DUO_PARTY_SIZE
        names = names or [''] * size
        if len(heroes) != size or len(items) != size or len(names) != size:
            raise ValueError(f"Pick {size} heroes")
        before = self.parties[seat], self.ready[seat]
        self.parties[seat], self.ready[seat] = {'heroes': heroes, 'items': items, 'names': names}, ready
        try:
            # Also with one player ready, so that a party that can't be used is refused to whoever picked it
            session = self._new_session() if all(self.ready) else None
        except ValueError:
            self.parties[seat], self.ready[seat] = before
            raise
        self.session = session
        self.version += 1

    def _new_session(self):
        session = GameSession(allow_overtime=True)
        session.start_simple(self.encounter, self.parties[0]['heroes'] + self.parties[1]['heroes'], mode=self.mode,
                             items=self.parties[0]['items'] + self.parties[1]['items'],
                             names=[n for p in self.parties for n in p.get('names') or [''] * len(p['heroes'])])
        return session

    def leave_fight(self):
        """Back to choosing parties, once a fight is over."""
        if self.session is None or self.session.phase != 'game_over':
            raise ValueError("The fight isn't over")
        self.session.game_log.close()
        self.session = None
        self.ready = [False, False]
        self._clear_votes()
        self._updates.clear()
        self.version += 1

    # ------------------------------------------------------------------ the fight

    def command(self, seat: int, kind: str, hero=None, ability_index=None, energy=None, x=None, y=None,
                picks=(), skip=False, preview=False):
        """Carry out a player's command. Returns the choice they have to make first if there is
        one ({'picks': those still good, 'notice', ...the interaction}), in which case nothing
        has changed. `skip` declines an action's later, optional choice. `preview` only asks what
        the choice is now. Raises ValueError if the command isn't allowed."""
        if self.session is None:
            raise ValueError("The fight hasn't started")
        if kind in VOTES:
            self._vote(seat, kind)
        elif kind in HERO_ACTIONS:
            return self._hero_action(seat, kind, hero, ability_index, energy, [tuple(p) for p in picks], skip, preview)
        elif kind == 'undo':
            self._check_undo(seat)
            placed = self.session.placement_to_undo(seat)
            if placed:
                self._carry_out(seat, lambda: self.session.action_undo_placement(placed))
                self._clear_votes()  # e.g. the other player had already asked to end the turn
            else:
                self._carry_out(seat, self.session.action_undo)
        elif kind == 'place_hero':
            waiting = self._next_to_place(seat)
            if waiting is None:
                raise ValueError("All your heroes are placed")
            self._carry_out(seat, lambda: self.session.action_place_hero(x, y, waiting.name))
        elif kind == 'select':
            chooser = self._enemy_turn_chooser()
            if chooser is None:
                raise ValueError("There's nothing to choose")
            if chooser != seat:
                raise ValueError("The other player is choosing")
            self._carry_out(seat, lambda: self.session.action_select(x, y), both=True)
        else:
            raise ValueError(f"Unknown action type: {kind}")
        return None

    def _hero_action(self, seat, kind, hero_name, ability_index, energy, picks, skip, preview):
        session = self.session
        if session._get_hero(hero_name).team != seat:
            raise ValueError(f"{hero_name} is the other player's hero")

        def begin():
            if kind == 'activate':
                session.action_activate_hero(hero_name)
            elif kind == 'move':
                session.action_basic_move(hero_name)
            elif kind == 'attack':
                session.action_basic_attack(hero_name)
            else:
                session.action_cast_ability(hero_name, ability_index, energy)

        good, notice = [], None
        with session.rehearsal():
            begin()
            for x, y in picks:
                try:
                    session.action_select(x, y)
                except ValueError:
                    if session.controller.pending_interaction is None:
                        raise ValueError("That isn't possible any more") from None
                    notice = "That's no longer possible. Choose again."
                    break
                good.append((x, y))
            choice = serialize_pending_interaction(session.controller.pending_interaction)
        if choice is not None and not (skip and good and notice is None):
            return {**choice, 'picks': good, 'can_skip': bool(good), 'notice': notice}
        if preview:
            raise ValueError("That isn't possible any more")
        if kind == 'attack' and not picks:
            raise ValueError(f"{hero_name} has no enemy in reach")  # alone, a wasted attack can always be undone

        def carry_out():
            begin()
            for x, y in good:
                session.action_select(x, y)
            session.action_cancel()  # declines what's left, if anything
        self._carry_out(seat, carry_out if good else begin)
        return None

    def _carry_out(self, seat, action, both=False):
        """Run an action that changes the fight, keeping its animation for both pages."""
        recorder = TraceStepRecorder(self.session)
        with combat_trace.recording(recorder):
            action()
        self.votes['end_turn'].discard(seat)
        self.votes['restart_round'].clear()
        self.version += 1
        data = {'version': self.version, 'seat': None if both else seat, 'steps': recorder.steps}
        self._updates.append((self.version, zlib.compress(json.dumps(data).encode(), 1)))  # an enemy turn is > 1 MB
        if self.session.phase == 'game_over':
            self._share_log()

    def _vote(self, seat, kind):
        """Ask for something that takes both players, or take that back."""
        phase = self.session.phase
        if kind in ('end_turn', 'restart_round') and phase != 'hero_turn':
            raise ValueError("Not in hero turn")
        if kind == 'continue_fight' and phase != 'victory' or kind == 'end_fight' and not self.session.victory:
            raise ValueError("Only after a victory")
        votes = self.votes[kind]
        if seat in votes:
            votes.remove(seat)
        else:
            votes.add(seat)
            for other in {'end_fight': ['continue_fight'], 'continue_fight': ['end_fight']}.get(kind, []):
                self.votes[other].discard(seat)
        self.version += 1
        if len(votes) == 2:
            self._carry_out(seat, lambda: VOTES[kind](self.session), both=True)
            self._clear_votes()

    def _clear_votes(self):
        for votes in self.votes.values():
            votes.clear()

    def _enemy_turn_chooser(self):
        """The seat of the player the enemy turn is waiting for, or None."""
        pending = self.session.controller.pending_interaction
        if self.session.phase != 'enemy_turn' or pending is None:
            return None
        return self.session._get_hero(pending['hero_name']).team

    def _undo_blocker(self, seat):
        stack = self.session.undo_stack
        if self.session.placement_to_undo(seat):
            return None
        if self.session.phase == 'enemy_turn':
            return "Can't undo during the enemy turn"
        if len(stack) <= 1:
            return "Nothing to undo this round"
        if stack[-1].team != seat:
            return "The other player has acted since, so your last action can't be undone"
        return None

    def _check_undo(self, seat):
        blocker = self._undo_blocker(seat)
        if blocker:
            raise ValueError(blocker)

    def _next_to_place(self, seat):
        return next((h for h in self.session.placement_queue if h.team == seat), None)

    def _share_log(self):
        """Put the finished fight in the other player's Watch Replay too. It was logged for
        whoever started it; without separate folders there's nothing to do."""
        path = self.session.game_log.path
        for folder in self.log_dirs:
            if path and folder and os.path.abspath(folder) != os.path.dirname(os.path.abspath(path)):
                try:
                    os.makedirs(folder, exist_ok=True)
                    shutil.copy(path, folder)
                except OSError as e:
                    print(f"[duo] could not share the fight's log: {e!r}")

    # ------------------------------------------------------------------ what a page is sent

    def view(self, seat: int, online: list, since: int = None) -> dict:
        """Everything one player's page shows. `since`: the version it has, to get the
        animations of what happened after that."""
        fight = None
        if self.session is not None:
            waiting = self._next_to_place(seat)
            chooser = self._enemy_turn_chooser()
            fight = {**serialize_session(self.session),
                     'undo_available': self._undo_blocker(seat) is None,
                     'placement_next_hero': waiting.name if waiting else None}
            if waiting is None:
                fight['placement_zone'] = []
            fight['other_choosing'] = None
            if chooser is not None and chooser != seat:
                fight['other_choosing'] = self.session.controller.pending_interaction['message']
                fight['pending_interaction'] = None
        return {
            'duo': {
                'code': self.code, 'seat': seat, 'version': self.version, 'encounter': self.encounter,
                'names': self.names, 'taken': [t is not None for t in self.seats], 'online': online,
                'ready': self.ready, 'parties': self.parties,
                'votes': {kind: sorted(votes) for kind, votes in self.votes.items()},
                'activations': self.session.map.activations(seat) if self.session else 0,
            },
            'fight': fight,
            'updates': [] if since is None else
                       [json.loads(zlib.decompress(data)) for version, data in self._updates if version > since],
        }


# ---------------------------------------------------------------------------
# Saving (see session_store.py)
# ---------------------------------------------------------------------------

_SAVED = ('code', 'encounter', 'mode', 'seats', 'names', 'log_dirs', 'parties', 'ready', 'version')


def dump_room(room: DuoRoom) -> dict:
    from api.session_store import dump_fight
    return {**{f: getattr(room, f) for f in _SAVED}, 'fight': dump_fight(room.session) if room.session else None}


def load_room(data: dict) -> tuple[DuoRoom, bool]:
    from api.session_store import load_fight
    room, resumed = DuoRoom(data['code']), True
    for field in _SAVED:
        setattr(room, field, data[field])
    if data['fight'] is not None:
        try:
            room.session, resumed = load_fight(data['fight'])
        except ValueError as e:  # e.g. the fight takes another number of heroes now: pick parties again
            print(f"[duo] fight dropped: {e!r}")
            room.ready, resumed = [False, False], False
    size = ENCOUNTER_REGISTRY[room.encounter].DUO_PARTY_SIZE
    for seat, party in enumerate(room.parties):
        if party and len(party['heroes']) != size:
            room.parties[seat], room.ready[seat] = None, False
    room.restarted = not resumed
    return room, resumed


# ---------------------------------------------------------------------------
# Live updates: every open page keeps a stream (/api/duo/events) that says when to ask for news
# ---------------------------------------------------------------------------

class Listeners:
    """The open streams of every room, which is also how we know who is online."""

    def __init__(self):
        self._lock = threading.Lock()
        self._streams = {}  # code -> list of (seat token, event loop, asyncio.Event)
        self.closing = False

    def online(self, room: DuoRoom) -> list:
        with self._lock:
            here = {token for token, _, _ in self._streams.get(room.code, [])}
        return [seat in here for seat in room.seats]

    def notify(self, code=None):
        """Wake the streams of one room, or all of them. Can be called from any thread."""
        with self._lock:
            streams = [s for c, ss in self._streams.items() if code in (None, c) for s in ss]
        for _, loop, event in streams:
            loop.call_soon_threadsafe(event.set)

    def close(self):
        """The server is stopping: end the streams, or it would wait for them forever."""
        self.closing = True
        self.notify()

    async def stream(self, code: str, token: str, keepalive: float = 15):
        """Server-sent events: one 'data' line per change, and a comment now and then so that
        nothing in between drops a quiet connection."""
        event = asyncio.Event()
        entry = (token, asyncio.get_running_loop(), event)
        with self._lock:
            self._streams.setdefault(code, []).append(entry)
        self.notify(code)  # the other player sees this one arrive; this page gets the current state
        try:
            while not self.closing:
                try:
                    await asyncio.wait_for(event.wait(), keepalive)
                except asyncio.TimeoutError:
                    yield ': still here\n\n'
                    continue
                event.clear()
                yield 'data: changed\n\n'
        finally:
            with self._lock:
                self._streams[code].remove(entry)
                if not self._streams[code]:
                    del self._streams[code]
            self.notify(code)
