"""
Replay a game log (logs/*.jsonl, see game_log.py) as an animation.

A log records the fight's RNG seed plus every player action, so replaying is
just: start a fresh GameSession with the same encounter, party, items and
seed, then re-run the logged actions one by one. Each re-run action is
traced with combat_trace exactly like a live action, so the frontend plays it
back with the same dice / slides / streaks it would have shown live.

After every action the replayed board is compared with the board the log
recorded; `diverged` flags the first mismatch (e.g. the log was recorded with
older game code, or two fights were running in one server and shared the RNG).

Logs written before the seed was logged can't be replayed (the dice would
differ); Replay raises ValueError for those.
"""

import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import combat_trace
from api.game_session import GameSession
from api.serializers import serialize_session, TraceStepRecorder
from game_log import snapshot_state
from items import ITEM_REGISTRY

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLAYTEST_DIR = os.path.join(ROOT, 'playtest_runs')
PLAYTEST_PREFIX = 'playtest:'  # file ids for playtest_runs/*.json (LLM / scripted playtester games)


def _read_log(path):
    with open(path, encoding='utf-8') as f:
        return [json.loads(line) for line in f if line.strip()]


def list_logs(log_dir):
    """Playtest runs, then logs newest first: file id, encounter, party, result, rounds, replayable."""
    out = []
    for path in sorted(glob.glob(os.path.join(PLAYTEST_DIR, '*.json')), key=os.path.getmtime, reverse=True):
        try:
            with open(path, encoding='utf-8') as f:
                spec = json.load(f)
            summary = spec.get('summary') if isinstance(spec.get('summary'), dict) else {}
            out.append({'file': PLAYTEST_PREFIX + os.path.basename(path), 'source': 'playtest',
                        'encounter': spec.get('encounter'), 'party': spec.get('party', []),
                        'started_at': None, 'replayable': spec.get('seed') is not None,
                        'result': summary.get('result'), 'rounds': summary.get('rounds')})
        except Exception:
            continue
    for path in sorted(glob.glob(os.path.join(log_dir, '*.jsonl')), reverse=True) if log_dir else []:
        try:
            with open(path, encoding='utf-8') as f:
                first = json.loads(f.readline())
            info = {'file': os.path.basename(path), 'source': 'log', 'encounter': first.get('encounter_name') or first.get('encounter'),
                    'party': [p['name'] for p in first.get('party', [])], 'started_at': first.get('started_at'),
                    'replayable': first.get('seed') is not None, 'result': None, 'rounds': None}
            # The end of the file says how it went; read just the tail.
            with open(path, 'rb') as f:
                f.seek(0, 2)
                f.seek(max(0, f.tell() - 200_000))
                tail = f.read().decode('utf-8', errors='ignore').splitlines()[1:]
            for line in reversed(tail):
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                info['rounds'] = info['rounds'] or e.get('round')
                if e.get('kind') == 'fight_end':
                    info['result'] = e.get('result')
                    break
            out.append(info)
        except Exception:
            continue
    return out


def _board_signature(state):
    return sorted((f.get('id'), tuple(f['pos']) if f.get('pos') else None, f.get('hp'))
                  for f in state.get('figures', []))


def _action_label(a):
    t = a['type']
    hero = a.get('hero_name')
    if t == 'select':
        return f"select ({a.get('x')},{a.get('y')})"
    if t == 'place_hero':
        return f"place hero at ({a.get('x')},{a.get('y')})"
    if t == 'cast_ability':
        return f"{hero}: ability #{a.get('ability_index')}"
    return f"{hero}: {t.replace('_', ' ')}" if hero else t.replace('_', ' ')


class Replay:
    def __init__(self, path):
        entries = _read_log(path)
        self.file = os.path.basename(path)
        start = next((e for e in entries if e['kind'] == 'fight_start'), None)
        if start is None:
            raise ValueError("Not a game log (no fight_start entry)")
        if start.get('seed') is None:
            raise ValueError("This log was recorded before replays were supported (it has no RNG seed), "
                             "so its dice can't be reproduced. Fights played from now on can be replayed.")
        self.encounter = start['encounter']
        self.seed = start['seed']
        self.mode = start.get('mode', 'normal')  # logs from before heroic mode existed are normal
        self.hero_specs = [(p['archetype'], p['name']) for p in start['party']]
        by_name = {item.name: item_id for item_id, item in ITEM_REGISTRY.items()}
        self.items = [(e['hero'], e.get('item_ids') or [by_name[n] for n in e.get('items', []) if n in by_name])
                      for e in entries if e['kind'] == 'items']
        self.actions = [e for e in entries if e['kind'] == 'action']
        results = {e['action']: e for e in entries if e['kind'] in ('action_result', 'action_rejected')}
        self.expected = [results.get(a['action']) for a in self.actions]
        self.reset()

    # ------------------------------------------------------------------

    def reset(self):
        s = GameSession(allow_overtime=True)
        s.log_dir = 'off'  # don't write a new log for the replay itself
        s.start(self.encounter, self.hero_specs, seed=self.seed, mode=self.mode)
        for hero_name, item_ids in self.items:
            s.equip_items(hero_name, item_ids)
        self.session = s
        self.position = 0  # index of the next action to run
        self.diverged_at = None

    def _run_next(self, trace):
        a = self.actions[self.position]
        params = {k: v for k, v in a.items() if k not in ('seq', 'kind', 'round', 'phase', 'action', 'type')}
        expected = self.expected[self.position]
        recorder = TraceStepRecorder(self.session)
        error = None
        try:
            if trace:
                with combat_trace.recording(recorder):
                    getattr(self.session, 'action_' + a['type'])(**params)
            else:
                getattr(self.session, 'action_' + a['type'])(**params)
        except ValueError as e:
            error = str(e)
        if self.diverged_at is None and expected is not None:
            if (expected['kind'] == 'action_rejected') != (error is not None):
                self.diverged_at = self.position
            elif expected['kind'] == 'action_result' and \
                    _board_signature(expected['state']) != _board_signature(snapshot_state(self.session)):
                self.diverged_at = self.position
        self.position += 1
        return a, recorder.steps, error

    def meta(self):
        rounds = {}
        for i, a in enumerate(self.actions):
            rounds.setdefault(a.get('round'), i)
        return {
            'file': self.file,
            'encounter': self.encounter,
            'mode': self.mode,
            'party': [name for _, name in self.hero_specs],
            'actions': [{'index': i, 'round': a.get('round'), 'label': _action_label(a)}
                        for i, a in enumerate(self.actions)],
            'round_starts': [{'round': r, 'index': i} for r, i in rounds.items()],
        }

    def frame(self, steps=None, action=None, error=None):
        return {
            'position': self.position,
            'total': len(self.actions),
            'done': self.position >= len(self.actions),
            'action': _action_label(action) if action else None,
            'error': error,
            'diverged_at': self.diverged_at,
            'steps': steps or [],
            'state': serialize_session(self.session),
        }

    def step(self):
        """Run the next action with animation steps."""
        if self.position >= len(self.actions):
            return self.frame()
        action, steps, error = self._run_next(trace=True)
        return self.frame(steps, action, error)

    def seek(self, index):
        """Jump to just before action `index` (no animation)."""
        index = max(0, min(index, len(self.actions)))
        if index < self.position:
            self.reset()
        while self.position < index:
            self._run_next(trace=False)
        return self.frame()


def open_replay(file_id, log_dir):
    """Build a Replay from a list_logs() file id (a log_dir file name, or 'playtest:<name>.json').
    A playtest run is re-played through playtest.sim.PlaytestGame into a temporary
    game log first, which is then replayed like any other log."""
    if file_id.startswith(PLAYTEST_PREFIX):
        name = os.path.basename(file_id[len(PLAYTEST_PREFIX):])
        path = os.path.join(PLAYTEST_DIR, name)
        if not name.endswith('.json') or not os.path.isfile(path):
            raise FileNotFoundError(name)
        import contextlib
        import io
        import tempfile
        from playtest import sim
        with open(path, encoding='utf-8') as f:
            spec = json.load(f)
        tmp = tempfile.mkdtemp(prefix='tableraid_replay_')
        with contextlib.redirect_stdout(io.StringIO()):
            game = sim.PlaytestGame(spec['encounter'], spec['party'], seed=spec['seed'], items=spec.get('items'),
                                    max_rounds=spec.get('max_rounds', sim.DEFAULT_MAX_ROUNDS), log_dir=tmp,
                                    bonus_energy=spec.get('bonus_energy', 0))
            for key in spec.get('history', []):
                if game.over:
                    break
                game.apply(key)
        game.session.game_log.close()
        replay = Replay(game.session.game_log.path)
        replay.file = file_id
        return replay
    name = os.path.basename(file_id)
    path = os.path.join(log_dir or '', name)
    if not log_dir or not name.endswith('.jsonl') or not os.path.isfile(path):
        raise FileNotFoundError(name)
    return Replay(path)

