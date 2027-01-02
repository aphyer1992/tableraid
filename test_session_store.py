#!/usr/bin/env python3
"""
Games survive a server restart (api/session_store.py): a fight or campaign picked up from
its save is the same game, down to the dice still to come, and a save this version of the
game can't reproduce starts the fight over instead of resuming a wrong board.

Run with:  python test_session_store.py
"""

import contextlib
import io
import json
import os
import random
import sys
import tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

SAVES = tempfile.mkdtemp(prefix='tableraid_test_saves_')
LOGS = tempfile.mkdtemp(prefix='tableraid_test_logs_')
os.environ['TABLERAID_SAVE_DIR'] = SAVES  # both before api.main, which reads them
os.environ['TABLERAID_LOG_DIR'] = LOGS

from fastapi import HTTPException

import api.main as server
from api.replay import Replay
from api.serializers import serialize_session
from figure import FigureType
from api.session_store import RESTARTED_NOTE, FIGHT_LOST_NOTE, SessionStore

Action = server.ActionRequest

# Fights normally get a fresh seed from the operating system; fixed here so every run is the same
_seeds = random.Random(1)
random.SystemRandom = lambda: _seeds


def restart_server():
    """What a restart does: everything in memory is gone, the save folder stays."""
    server.sessions.clear()
    server.campaign_sessions.clear()


def quiet(fn, *args):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args)


def random_action(state, rng):
    """Something a player could plausibly click, not always legal."""
    if state['phase'] == 'placement':
        return Action(type='place_hero', **rng.choice(state['placement_zone']))
    if state['phase'] == 'victory':
        return Action(type='continue_fight')
    pending = state['pending_interaction']
    if pending:
        if rng.random() < 0.1:
            return Action(type='cancel')
        return Action(type='select', **rng.choice(pending['valid_choices'])) if pending['valid_choices'] else Action(type='cancel')
    kind = rng.choice(['activate', 'move', 'attack', 'cast_ability', 'cast_ability'] * 3 + ['end_turn', 'end_turn', 'undo'])
    if kind in ('end_turn', 'undo'):
        return Action(type=kind)
    hero = rng.choice(state['heroes'])
    if kind == 'cast_ability':
        return Action(type=kind, hero=hero['name'], ability_index=rng.randrange(max(1, len(hero['abilities']))))
    return Action(type=kind, hero=hero['name'])


def play(tab, n, rng, campaign=False):
    """Up to n random actions; returns the last state."""
    submit = server.campaign_fight_action if campaign else server.submit_action
    def look():
        return server.campaign_state(tab)['fight'] if campaign else server.get_state(tab)
    state = look()
    for _ in range(n):
        if state is None or state['phase'] == 'game_over':
            break
        with contextlib.suppress(HTTPException):
            quiet(submit, random_action(state, rng), tab)
        state = look()
    return state


def test_fight_resumes_identically():
    resumed_mid_choice = 0
    for encounter, mode in (('sael', 'heroic'), ('como', 'normal'), ('across', 'normal'),
                            ('ramparts', 'normal'), ('aveliss', 'normal')):
        for seed in range(4):
            tab, rng = f'{encounter}-{seed}', random.Random(seed)
            quiet(server.start_game, server.StartRequest(
                encounter=encounter, mode=mode, heroes=['Warrior', 'Mage', 'Priest', 'Warlock', 'Mage'],
                items=[['icicle_shards', 'storms_eye'], ['mana_storm_potion'], [], [], []]), tab)
            play(tab, 30 + 25 * seed, rng)
            before = server.sessions[tab]
            expected = serialize_session(before)
            resumed_mid_choice += expected['pending_interaction'] is not None
            restart_server()
            assert server.get_state(tab) == expected, f"{tab}: resumed fight differs"
            after = server.sessions[tab]
            assert after is not before
            # The rest of the fight goes the same way too: same dice, listeners, undo history
            script = random.Random(99)
            for _ in range(25):
                if after.phase == 'game_over':
                    break
                action = random_action(serialize_session(after), script)
                for s in (before, after):
                    with contextlib.suppress(ValueError):
                        quiet(server._run_game_action, s, action)
                assert serialize_session(after) == serialize_session(before), f"{tab}: {action} played out differently"
    assert resumed_mid_choice, "no fight was saved in the middle of a choice"
    print("✓ test_fight_resumes_identically")


def test_log_carries_on_after_restart():
    """The fight's log file is continued, and still replays as one fight."""
    rng = random.Random(5)
    quiet(server.start_game, server.StartRequest(encounter='sael', heroes=['Warrior', 'Priest']), 'log')
    play('log', 25, rng)
    path = server.sessions['log'].game_log.path
    n_logs = len(os.listdir(LOGS))
    restart_server()
    play('log', 25, rng)
    assert len(os.listdir(LOGS)) == n_logs and server.sessions['log'].game_log.path == path
    replay = quiet(Replay, path)
    quiet(replay.seek, len(replay.actions))
    assert len(replay.actions) > 30 and replay.diverged_at is None
    assert [a['action'] for a in replay.actions] == list(range(1, len(replay.actions) + 1))
    print("✓ test_log_carries_on_after_restart")


def edit_save(kind, tab, change):
    path = server.store._path(kind, tab)
    with open(path, encoding='utf-8') as f:
        data = json.load(f)
    change(data)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f)


def test_changed_game_restarts_fight():
    """A fight that no longer plays out as saved (here: a different fingerprint, as after a
    balance change) goes back to hero placement, once, and says so."""
    quiet(server.start_game, server.StartRequest(encounter='sael', heroes=['Warrior', 'Mage']), 'changed')
    play('changed', 30, random.Random(1))
    edit_save('fight', 'changed', lambda d: d.update(fingerprint='something else'))
    restart_server()
    try:
        quiet(server.submit_action, Action(type='end_turn'), 'changed')
        assert False, "the action should have been refused"
    except HTTPException as e:
        assert e.status_code == 409 and e.detail == RESTARTED_NOTE
    state = server.get_state('changed')
    assert state['phase'] == 'placement' and RESTARTED_NOTE in state['log']
    quiet(server.submit_action, Action(type='place_hero', **state['placement_zone'][0]), 'changed')
    expected = server.get_state('changed')
    restart_server()
    resumed = server.get_state('changed')
    assert resumed['map'] == expected['map'] and resumed['placement_next_hero'] == 'Mage'
    print("✓ test_changed_game_restarts_fight")


def test_campaign_resumes():
    tab = 'camp'
    state = quiet(server.campaign_create, server.CampaignCreateRequest(roster=['Warrior', 'Mage', 'Priest']), tab)
    heroes = [r['hero_id'] for r in state['campaign']['roster']]
    server.campaign_party(server.CampaignPartyRequest(hero_ids=heroes), tab)

    def check_restart():
        expected = server.campaign_state(tab)
        restart_server()
        assert server.campaign_state(tab) == expected
        return expected

    check_restart()
    quiet(server.campaign_fight_start, server.CampaignFightStartRequest(mode='heroic'), tab)
    play(tab, 12, random.Random(3), campaign=True)
    assert check_restart()['fight'] is not None

    # Boss loot waiting to be handed out isn't in player save strings, but is kept here
    cs = server.campaign_sessions[tab]
    boss = cs.current_fight.map.get_figures_by_type(FigureType.BOSS)[0]
    quiet(boss.lose_health, boss.current_health)
    quiet(cs.current_fight.action_end_fight)
    quiet(cs.handle_fight_outcome)
    server.save_games(tab)
    after = check_restart()['campaign']
    assert after['phase'] == 'loot' and after['loot_source'] == 'boss'
    server.campaign_loot_assign(server.CampaignLootAssignRequest(
        assignments=[{'item_id': i['id'], 'hero_id': heroes[0]} for i in after['pending_loot']]), tab)
    assert check_restart()['campaign']['runs'][1]['next_index'] == 1

    # A fight that can't even be set up any more drops back to the hub, not counted as a loss
    server.campaign_party(server.CampaignPartyRequest(hero_ids=heroes), tab)
    quiet(server.campaign_fight_start, server.CampaignFightStartRequest(mode='normal'), tab)
    edit_save('campaign', tab, lambda d: d['fight'].update(encounter='removed boss'))
    restart_server()
    c = quiet(server.campaign_state, tab)['campaign']
    assert c['phase'] == 'hub' and c['log'][-1] == FIGHT_LOST_NOTE and c['runs'][0]['status'] == 'open'
    check_restart()
    print("✓ test_campaign_resumes")


def test_bad_saves_and_odd_ids():
    quiet(server.start_game, server.StartRequest(encounter='sael', heroes=['Warrior']), '../../evil')
    assert all(os.path.dirname(e.path) == SAVES for e in os.scandir(SAVES))
    assert not any('evil' in name for name in os.listdir(SAVES))
    path = server.store._path('fight', '../../evil')
    with open(path, 'w', encoding='utf-8') as f:
        f.write('{"half a sa')
    restart_server()
    assert quiet(server.get_state, '../../evil')['phase'] == 'idle'
    assert os.path.exists(path + '.bad') and not os.path.exists(path)
    assert server.get_state('never seen')['phase'] == 'idle'
    try:
        server.campaign_state('never seen')
        assert False
    except HTTPException as e:
        assert e.status_code == 404
    print("✓ test_bad_saves_and_odd_ids")


def test_idle_tabs_leave_memory_and_old_saves_expire():
    quiet(server.start_game, server.StartRequest(encounter='sael', heroes=['Warrior']), 'idle')
    expected = server.get_state('idle')
    server._last_used['idle'] -= server.IDLE_SECONDS + 1
    server._last_sweep -= server.SWEEP_SECONDS + 1
    server.get_state('someone else')
    assert 'idle' not in server.sessions and 'someone else' in server.sessions
    assert server.get_state('idle') == expected

    path = server.store._path('fight', 'idle')
    os.utime(path, (0, 0))
    server.store.purge()
    assert not os.path.exists(path)
    off = SessionStore(None)
    assert not off.save('fight', 'x', server.sessions['idle']) and off.load('fight', 'x') is None
    print("✓ test_idle_tabs_leave_memory_and_old_saves_expire")


def test_campaign_loss_shows_how_it_ended():
    """The answer to the losing command still has the fight, though the campaign has moved on."""
    tab = 'loss'
    quiet(server.campaign_create, server.CampaignCreateRequest(roster=['Warrior', 'Priest']), tab)
    cs = server.find_campaign(tab)
    cs.select_party([r['hero_id'] for r in cs.roster])
    quiet(server.campaign_fight_start, None, tab)
    fight = cs.current_fight
    while fight.phase == 'placement':
        c = fight.placement_zone[0]
        res = quiet(server.campaign_fight_action, Action(type='place_hero', x=c.x, y=c.y), tab)
    assert res['ended'] is None and res['fight']['phase'] == 'hero_turn'
    for h in fight.heroes:
        h.figure.lose_health(h.figure.current_health - 1)
        h.figure.physical_def = h.figure.elemental_def = 7
    for _ in range(20):
        res = quiet(server.campaign_fight_action, Action(type='end_turn'), tab)
        if res['ended']:
            break
    assert res['ended']['fight']['phase'] == 'game_over' and not res['ended']['fight']['fight_result']['victory']
    assert res['ended']['campaign']['current_boss']['id'] == 'sael' and res['steps']
    assert res['fight'] is None and res['campaign']['phase'] == 'hub'
    assert res['campaign']['runs'][0]['status'] == 'wiped'
    assert server.campaign_state(tab)['fight'] is None  # closing the page doesn't undo the loss
    print("✓ test_campaign_loss_shows_how_it_ended")


if __name__ == "__main__":
    test_fight_resumes_identically()
    test_log_carries_on_after_restart()
    test_changed_game_restarts_fight()
    test_campaign_resumes()
    test_campaign_loss_shows_how_it_ended()
    test_bad_saves_and_odd_ids()
    test_idle_tabs_leave_memory_and_old_saves_expire()
    print("\n🎉 All session store tests passed!")
