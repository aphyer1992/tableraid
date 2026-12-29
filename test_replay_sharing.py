#!/usr/bin/env python3
"""
Sending a replay to someone (export_replay / import_replay in api/replay.py): the file plays
back as the same fight on a server that has never seen it, and a file that isn't a real
replay is refused without running anything in it.

Run with:  python test_replay_sharing.py
"""

import contextlib
import io
import json
import os
import random
import sys
import tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

LOGS = tempfile.mkdtemp(prefix='tableraid_test_logs_')
os.environ['TABLERAID_SAVE_DIR'] = 'off'  # both before api.main, which reads them
os.environ['TABLERAID_LOG_DIR'] = LOGS

from fastapi import HTTPException

import api.main as server
from api.serializers import serialize_session

# Fights normally get a fresh seed from the operating system; fixed here so every run is the same
_seeds = random.Random(1)
random.SystemRandom = lambda: _seeds


def quiet(fn, *args):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args)


def play_fight(tab, n):
    """A fight of up to n random actions, some of them refused. Returns (log file name, session)."""
    rng = random.Random(7)
    quiet(server.start_game, server.StartRequest(
        encounter='sael', mode='heroic', heroes=['Warrior', 'Mage', 'Mage', 'Priest'],
        items=[['icicle_shards'], ['mana_storm_potion'], [], []]), tab)
    session = server.sessions[tab]
    for _ in range(n):
        state = serialize_session(session)
        if state['phase'] == 'game_over':
            break
        if state['phase'] == 'placement':
            action = dict(type='place_hero', **state['placement_zone'][0])
        elif state['pending_interaction']:
            action = dict(type='select', **rng.choice(state['pending_interaction']['valid_choices']))
        else:
            hero = rng.choice(state['heroes'])['name']
            action = rng.choice([dict(type=t, hero=hero) for t in ('activate', 'activate', 'move', 'attack')]
                                + [dict(type='cast_ability', hero=hero, ability_index=0), dict(type='end_turn'),
                                   dict(type='undo')])
        with contextlib.suppress(HTTPException):
            quiet(server.submit_action, server.ActionRequest(**action), tab)
    return os.path.basename(session.game_log.path), session


def export(file):
    return server.replay_export(server.ReplayLoadRequest(file=file))


def open_text(text, tab='friend'):
    return quiet(server.replay_import, server.ReplayImportRequest(text=text), tab)


def refused(text):
    server.replays.pop('friend', None)
    try:
        open_text(text)
    except HTTPException as e:
        assert e.status_code == 400 and 'friend' not in server.replays
        return e.detail
    assert False, "the file should have been refused"


def test_shared_replay_plays_the_same():
    file, session = play_fight('me', 80)
    full_size = os.path.getsize(os.path.join(LOGS, file))
    shared = export(file)
    assert shared['name'].startswith('tableraid-sael-heroic-') and shared['name'].endswith('.jsonl')
    assert len(shared['text']) < full_size / 5

    os.remove(os.path.join(LOGS, file))  # the friend's server doesn't have the log
    opened = open_text(shared['text'])
    assert opened['meta']['file'] is None and opened['meta']['party'] == ['Warrior', 'Mage', 'Mage 2', 'Priest']
    total = opened['frame']['total']
    assert total > 40
    while not (frame := quiet(server.replay_step, 'friend'))['done']:
        pass
    assert frame['diverged_at'] is None
    replayed, played = frame['state'], serialize_session(session)
    for key in ('phase', 'map', 'heroes', 'meter'):
        assert replayed[key] == played[key], key
    assert os.listdir(LOGS) == []  # watching it leaves nothing behind
    print("✓ test_shared_replay_plays_the_same")
    return shared['text']


def test_changed_game_is_noticed(text):
    lines = [json.loads(line) for line in text.splitlines()]
    result = next(e for e in lines if e['kind'] == 'action_result')
    result['board'] = 'different'
    open_text('\n'.join(map(json.dumps, lines)))
    assert quiet(server.replay_seek, server.ReplaySeekRequest(index=3), 'friend')['diverged_at'] == 0
    print("✓ test_changed_game_is_noticed")


def test_bad_files_refused(text):
    lines = [json.loads(line) for line in text.splitlines()]
    first_action = next(i for i, e in enumerate(lines) if e['kind'] == 'action')

    def changed(index, **changes):
        return '\n'.join(json.dumps({**e, **changes} if i == index else e) for i, e in enumerate(lines))

    for junk in ('', 'hello', '[]', '5', '{}', 'null', '{"kind": "fight_start"}', '[' * 100_000, text[:-40],
                 '\n'.join(text.splitlines()[1:]), 'x' * 5_000_001):
        refused(junk)
    for changes in (dict(encounter='nope'), dict(encounter=5), dict(mode='nope'), dict(seed=None), dict(seed='1'),
                    dict(seed=10 ** 30), dict(party=[]), dict(party='Mage'),
                    dict(party=[{'archetype': 'Nope', 'name': 'x'}]),
                    dict(party=[{'archetype': 'Mage', 'name': 'x'}] * 2),
                    dict(party=[{'archetype': 'Mage', 'name': f'x{i}'} for i in range(7)])):
        refused(changed(0, **changes))
    for changes in (dict(type='nope'), dict(type='__class__'), dict(type=['undo']), dict(x='1'), dict(x=None),
                    dict(x=10 ** 9), dict(y=True), dict(round='1')):
        refused(changed(first_action, **changes))
    items = next(i for i, e in enumerate(lines) if e['kind'] == 'items')
    for changes in (dict(item_ids=['nope']), dict(item_ids=['icicle_shards'] * 101), dict(hero='Nobody')):
        refused(changed(items, **changes))
    end_turn = json.dumps({'kind': 'action', 'action': 1, 'round': 1, 'type': 'end_turn'})
    refused(text + (end_turn + '\n') * 3001)
    print("✓ test_bad_files_refused")


def test_only_listed_logs_can_be_exported():
    for name in ('nope.jsonl', '../CLAUDE.md', 'playtest:nope.json'):
        try:
            export(name)
            assert False
        except HTTPException as e:
            assert e.status_code == 404
    print("✓ test_only_listed_logs_can_be_exported")


if __name__ == "__main__":
    shared_text = test_shared_replay_plays_the_same()
    test_changed_game_is_noticed(shared_text)
    test_bad_files_refused(shared_text)
    test_only_listed_logs_can_be_exported()
    print("\n🎉 All replay sharing tests passed!")
