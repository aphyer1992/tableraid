"""
Structured per-fight game log, written as JSON lines.

Every GameSession gets a GameLog when a fight starts (`session.game_log`).
It records, in order:

  fight_start     encounter + party, once
  loadout         every hero's stats and abilities (including item actives), at the first hero turn
  round_start     full board state at the start of each hero turn
  action          a player action (type + arguments), e.g. activate / basic_attack / select / end_turn
    ...events...  what happened because of it (see below), tagged with the same `action` id
  action_result   ok + the full board state after the action, and any pending choice
  action_rejected the action raised (e.g. not enough energy); state is unchanged

Engine events, logged as they happen:
  defense rolls + damage (`damage`), `heal`, `move`, `condition_added`/`condition_removed`,
  `figure_added`/`figure_removed`/`death`, `hero_activated`, `boss_turn_start` (with the
  boss card(s) shown) / `boss_turn_end`, and `print` (game text the engine printed, e.g.
  "Sa'el is activating her next card: ...").

Every entry has: seq, kind, round, phase ('setup' | 'heroes' | 'boss'), action (id of the
player action it belongs to, or null).

Undo / Restart Round are logged as actions too, with the restored state in their
action_result, so a reader replaying the log should treat everything since the restored
point as rolled back. `review_log.py` prints a log as a readable turn-by-turn report.

Use from code (e.g. playtest harnesses): `session.game_log.entries` is the list of
JSON-safe dicts; `session.game_log.path` is the .jsonl file (None when in-memory only).

Snapshot note: listeners registered here close over the GameSession only (which
GameStateSnapshot pins), never over the GameLog, so undo/restart copies don't fork the log.
"""

import datetime
import functools
import hashlib
import inspect
import json
import os
import sys
import threading

from figure import FigureType
from game_events import GameEvent


# Lines the engine prints that are pure noise in a review (or duplicated by structured entries).
_PRINT_SKIP_PREFIXES = ('DEBUG', 'Defense roll for')


def _name(obj):
    if obj is None:
        return None
    if isinstance(obj, str):
        return obj
    return getattr(obj, 'name', str(obj))


def _xy(coords):
    if coords is None:
        return None
    return [coords.x, coords.y]


def _json_default(o):
    if hasattr(o, 'x') and hasattr(o, 'y'):
        return [o.x, o.y]
    if hasattr(o, 'value') and not callable(o.value):
        return o.value  # Enums
    return str(o)


def _plain(value):
    """Best-effort JSON-safe copy of a small value (effects/conditions dicts)."""
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items() if not callable(v)}
    if isinstance(value, (list, tuple, set)):
        return [_plain(v) for v in value]
    if hasattr(value, 'x') and hasattr(value, 'y'):
        return [value.x, value.y]
    if hasattr(value, 'name') and isinstance(getattr(value, 'name'), str):
        return value.name
    return str(value)


def _boss_cards(encounter):
    try:
        items = encounter.get_boss_display_info() or []
    except Exception:
        return []
    return [{k: _plain(v) for k, v in item.items() if not callable(v)} for item in items]


def snapshot_state(session):
    """Compact, JSON-safe picture of the whole board: every figure, every hero's turn
    resources, and the boss cards on display."""
    game_map = session.map
    figures = []
    for fig in game_map.figures:
        if fig.figure_type == FigureType.OBSTACLE:
            continue
        figures.append({
            'id': getattr(fig, 'id', None),
            'name': fig.name,
            'type': fig.figure_type.value,
            'pos': _xy(game_map.get_figure_position(fig)),
            'hp': fig.current_health,
            'max_hp': fig.max_health,
            'phys_def': fig.effective_physical_def,
            'elem_def': fig.effective_elemental_def,
            'conditions': _plain(fig.conditions),
            'effects': {k: _plain(v) for k, v in fig.active_effects.items()
                        if not k.startswith('_') and v is not None and not callable(v)},
        })
    heroes = []
    for hero in session.heroes:
        heroes.append({
            'name': hero.name,
            'alive': hero.figure.current_health > 0,
            'energy': hero.current_energy,
            'max_energy': hero.max_energy,
            'activated': hero.activated,
            'move_available': hero.move_available,
            'attack_available': hero.attack_available,
            'abilities_used': [a.name for a in hero.abilities
                               if a.used or getattr(a, 'per_fight_used', False)],
        })
    return {
        'round': game_map.current_round,
        'session_phase': session.phase,
        'heroes_activated': game_map.heroes_activated,
        'figures': figures,
        'heroes': heroes,
        'boss_cards': _boss_cards(game_map.encounter),
    }


def board_check(state):
    """Short hash of a snapshot_state board (who is where, on what health), enough to tell
    whether a replayed fight still matches the one that was logged."""
    figures = sorted((f['id'], f['pos'], f['hp']) for f in state['figures'])
    return hashlib.sha256(json.dumps(figures).encode()).hexdigest()[:12]


# Set by a hosted server (api/main.py), which only needs log files for Watch Replay: write just
# what a replay re-runs, with a board_check in place of each full board. A small fraction of the size,
# but too little for review_log.py. The in-memory entries are always complete.
REPLAY_ONLY_FILES = False
_REPLAY_KINDS = {'fight_start', 'items', 'action', 'action_result', 'action_rejected', 'fight_end'}


def file_line(entry, replay_only):
    """The line an entry gets in a log file, or '' if it's left out."""
    if replay_only:
        if entry['kind'] not in _REPLAY_KINDS:
            return ''
        entry = {k: v for k, v in entry.items() if k not in ('seq', 'phase', 'pending_choice')}
        if 'state' in entry:
            entry['board'] = board_check(entry.pop('state'))
    return json.dumps(entry, ensure_ascii=False) + '\n'


def _hero_loadout(hero):
    fig = hero.figure
    return {
        'name': hero.name,
        'archetype': hero.archetype.get('name') if isinstance(hero.archetype, dict) else None,
        'hp': fig.max_health,
        'phys_def': fig.effective_physical_def,
        'elem_def': fig.effective_elemental_def,
        'move': fig.base_move,
        'max_energy': hero.max_energy,
        'abilities': [{
            'name': a.name,
            'hotkey': a.hotkey,
            'cost': a.base_cost(),
            'variable_cost': a.variable_cost,
            'move_cost': a.move_cost,
            'attack_cost': a.attack_cost,
            'passive': a.passive,
            'description': a.description,
        } for a in hero.abilities],
    }


class _StdoutTee:
    """Pass writes through to the real stdout, and hand complete lines written by the
    owning thread to the log (other threads' prints are not this fight's)."""

    def __init__(self, real, log, thread_id):
        self._real = real
        self._log = log
        self._thread_id = thread_id
        self._buf = ''

    def write(self, text):
        self._real.write(text)
        if threading.get_ident() != self._thread_id:
            return len(text)
        self._buf += text
        while '\n' in self._buf:
            line, self._buf = self._buf.split('\n', 1)
            self._log._on_print(line)
        return len(text)

    def flush(self):
        self._real.flush()

    def drain(self):
        if self._buf:
            self._log._on_print(self._buf)
            self._buf = ''

    def __getattr__(self, attr):
        return getattr(self._real, attr)


class GameLog:
    def __init__(self, session, encounter_id, log_dir=None):
        self._session = session
        self.encounter_id = encounter_id
        self.entries = []
        self.path = None
        self._file = None
        self._seq = 0
        self._action_id = 0
        self._current_action = None
        self._depth = 0
        self._pending = []
        self._rolls = []
        self.phase = 'setup'
        self._loadout_logged = False
        self._ended = False
        if log_dir:
            os.makedirs(log_dir, exist_ok=True)
            stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')[:-3]
            self.path = os.path.join(log_dir, f'{stamp}_{encounter_id}.jsonl')
            self._file = open(self.path, 'a', encoding='utf-8')

    # ------------------------------------------------------------------ writing

    def record(self, kind, **data):
        """Add an entry. Values may be zero-arg callables; they're evaluated when the entry
        is written (at the end of the current action), so a defense roll's final value
        after every modifier has run is what gets logged."""
        self._seq += 1
        game_map = self._session.map
        entry = {
            'seq': self._seq,
            'kind': kind,
            'round': game_map.current_round if game_map is not None else None,
            'phase': self.phase,
            'action': self._current_action,
        }
        entry.update(data)
        self._pending.append(entry)
        if self._depth == 0:
            self.flush()

    def flush(self):
        pending, self._pending = self._pending, []
        for entry in pending:
            for key, value in list(entry.items()):
                if callable(value):
                    try:
                        entry[key] = value()
                    except Exception as e:  # never let logging break the game
                        entry[key] = f'<log error: {e}>'
            line = json.dumps(entry, default=_json_default, ensure_ascii=False)
            self.entries.append(json.loads(line))
            if self._file:
                self._file.write(file_line(self.entries[-1], REPLAY_ONLY_FILES))
        if self._file:
            self._file.flush()

    def close(self):
        self.flush()
        if self._file:
            self._file.close()
            self._file = None

    def continue_file(self, path):
        """Append from here on to a log file that already holds this log's entries so far
        (api/session_store.py re-ran the fight in memory after a server restart)."""
        self.flush()
        self.path = path
        self._file = open(path, 'a', encoding='utf-8')

    def state(self):
        return snapshot_state(self._session)

    # ------------------------------------------------------------------ actions

    def run_action(self, name, fn, session, args, kwargs):
        if self._depth > 0:
            return fn(session, *args, **kwargs)
        try:
            bound = inspect.signature(fn).bind(session, *args, **kwargs)
            params = {k: v for k, v in list(bound.arguments.items())[1:]}
        except TypeError:
            params = {'args': list(args), **kwargs}
        self._action_id += 1
        self._current_action = self._action_id
        self._depth += 1
        self.record('action', type=name, **params)
        tee = _StdoutTee(sys.stdout, self, threading.get_ident())
        real_stdout = sys.stdout
        sys.stdout = tee
        try:
            result = fn(session, *args, **kwargs)
        except Exception as e:
            tee.drain()
            self._rolls = []
            self.record('action_rejected', type=name, error=str(e))
            raise
        else:
            tee.drain()
            pi = session.controller.pending_interaction if session.controller else None
            pending = None
            if pi is not None:
                pending = {
                    'type': pi.get('type'),
                    'hero': pi.get('hero_name'),
                    'valid_choices': _plain(pi.get('valid_choices', [])),
                }
            self.record('action_result', type=name, ok=True,
                        pending_choice=pending, state=snapshot_state(session))
            return result
        finally:
            if sys.stdout is tee:
                sys.stdout = real_stdout
            self._depth -= 1
            self._current_action = None
            self.flush()
            if session.phase != 'game_over':
                self._ended = False  # e.g. restarted the round after a loss

    # ------------------------------------------------------------------ engine events

    def _on_print(self, line):
        line = line.rstrip()
        if line.strip() and not line.lstrip().startswith(_PRINT_SKIP_PREFIXES):
            self.record('print', text=line)

    def on_defense_roll(self, figure, roll_data, damage_type, damage_source=None, **_):
        target = figure.effective_physical_def if damage_type == 'Physical' else figure.effective_elemental_def
        self._rolls.append((damage_type, roll_data, target))

    def on_damage_taken(self, figure, damage_taken, damage_source=None, **_):
        rolls, self._rolls = self._rolls, []
        self.record(
            'damage',
            target=figure.name,
            target_id=getattr(figure, 'id', None),
            source=_name(damage_source),
            hp_before=figure.current_health,
            # roll >= defense blocks the hit; values read after all modifiers have run
            rolls=lambda: [{'type': t, 'roll': rd['value'], 'defense': d,
                            'blocked': rd['value'] >= d} for t, rd, d in rolls],
            physical=lambda: damage_taken['physical_damage_taken'],
            elemental=lambda: damage_taken['elemental_damage_taken'],
        )

    def on_healed(self, figure, amount, source=None, **_):
        self.record('heal', target=figure.name, amount=amount, source=_name(source),
                    hp_after=figure.current_health)

    def on_moved(self, figure, old_coords, new_coords, **_):
        self.record('move', figure=figure.name, figure_id=getattr(figure, 'id', None),
                    **{'from': _xy(old_coords), 'to': _xy(new_coords)})

    def on_added(self, figure, coords, **_):
        if figure.figure_type == FigureType.OBSTACLE:
            return
        self.record('figure_added', figure=figure.name, type=figure.figure_type.value,
                    figure_id=getattr(figure, 'id', None), pos=_xy(coords), hp=figure.current_health)

    def on_removed(self, figure, coords, **_):
        if figure.figure_type == FigureType.OBSTACLE:
            return
        self.record('figure_removed', figure=figure.name, type=figure.figure_type.value,
                    figure_id=getattr(figure, 'id', None), pos=_xy(coords))
        # GameSession's own FIGURE_REMOVED listener (registered first) decides win/loss
        if self._session.phase == 'game_over' and not self._ended:
            victory = (getattr(self._session, 'victory', False)
                       or not self._session.map.get_figures_by_type(FigureType.BOSS))
            extra = {}
            if getattr(self._session, 'overtime', False):
                extra = {'damage': self._session.boss_damage(), 'milestone': self._session.damage_milestone()}
            self.end_fight('victory' if victory else 'defeat', **extra)

    def end_fight(self, result, **extra):
        """Record the fight's end once (GameSession.action_end_fight calls this directly)."""
        if self._ended:
            return
        self._ended = True
        self.record('fight_end', result=result, state=self.state, **extra)

    def on_death(self, figure, **_):
        self.record('death', figure=figure.name, type=figure.figure_type.value,
                    figure_id=getattr(figure, 'id', None))

    def on_condition_added(self, figure, condition, duration=None, **_):
        self.record('condition_added', figure=figure.name, condition=_plain(condition),
                    amount=duration, now=lambda c=_plain(condition): _plain(figure.conditions.get(c)))

    def on_condition_removed(self, figure, condition, **_):
        self.record('condition_removed', figure=figure.name, condition=_plain(condition))

    def on_hero_activated(self, figure, **_):
        hero = getattr(figure, 'hero', None)
        self.record('hero_activated', hero=figure.name,
                    energy_after=hero.current_energy if hero else None)

    def on_hero_turn_start(self, **_):
        self.phase = 'heroes'
        if not self._loadout_logged:
            self._loadout_logged = True
            self.record('loadout', heroes=[_hero_loadout(h) for h in self._session.heroes])
        # state is read when written, i.e. once begin_hero_turn has finished resetting heroes
        self.record('round_start', state=self.state)

    def on_boss_turn_start(self, **_):
        self.phase = 'boss'
        self.record('boss_turn_start', boss_cards=_boss_cards(self._session.map.encounter))

    def on_boss_turn_end(self, **_):
        self.record('boss_turn_end')
        self.phase = 'heroes'


_EVENT_HANDLERS = {
    GameEvent.DEFENSE_ROLL: 'on_defense_roll',
    GameEvent.DAMAGE_TAKEN: 'on_damage_taken',
    GameEvent.HEALED: 'on_healed',
    GameEvent.FIGURE_MOVED: 'on_moved',
    GameEvent.FIGURE_ADDED: 'on_added',
    GameEvent.FIGURE_REMOVED: 'on_removed',
    GameEvent.FIGURE_DEATH: 'on_death',
    GameEvent.CONDITION_ADDED: 'on_condition_added',
    GameEvent.CONDITION_REMOVED: 'on_condition_removed',
    GameEvent.HERO_ACTIVATED: 'on_hero_activated',
    GameEvent.HERO_TURN_START: 'on_hero_turn_start',
    GameEvent.BOSS_TURN_START: 'on_boss_turn_start',
    GameEvent.BOSS_TURN_END: 'on_boss_turn_end',
}


def attach_game_log(session, encounter_id, hero_specs, log_dir=None):
    """Create session.game_log and hook it into session.map's events. Listeners close over
    `session` (pinned by snapshots) and look the log up at call time."""
    session.game_log = GameLog(session, encounter_id, log_dir=log_dir)

    def make_listener(method_name):
        def listener(*args, **kwargs):
            log = getattr(session, 'game_log', None)
            if log is None:
                return
            try:
                getattr(log, method_name)(*args, **kwargs)
            except Exception as e:  # logging must never break the game
                sys.__stdout__.write(f'[game_log] {method_name} failed: {e}\n')
        return listener

    for event, method_name in _EVENT_HANDLERS.items():
        session.map.events.register(event, make_listener(method_name))

    session.game_log.record(
        'fight_start',
        encounter=encounter_id,
        encounter_name=getattr(session.map.encounter, 'name', encounter_id),
        mode=getattr(session.map.encounter, 'mode', 'normal'),
        party=[{'archetype': arch, 'name': disp} for arch, disp in hero_specs],
        started_at=datetime.datetime.now().isoformat(timespec='seconds'),
        seed=getattr(session, 'rng_seed', None),  # lets api/replay.py re-run the fight exactly
        state=snapshot_state(session),
    )
    return session.game_log


def logged_action(fn):
    """Decorator for GameSession.action_* methods: logs the action, everything it causes,
    and the resulting state. No-op until a fight has started (no game_log yet)."""
    name = fn.__name__[len('action_'):] if fn.__name__.startswith('action_') else fn.__name__

    @functools.wraps(fn)
    def wrapper(session, *args, **kwargs):
        log = getattr(session, 'game_log', None)
        if log is None:
            return fn(session, *args, **kwargs)
        return log.run_action(name, fn, session, args, kwargs)
    return wrapper
