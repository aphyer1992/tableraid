#!/usr/bin/env python3
"""
Hosted replays (api/player_logs.py): each browser's fights are logged apart from everyone
else's, Watch Replay offers only its own, and old logs are deleted.

Run with:  python test_player_logs.py
"""

import contextlib
import io
import json
import os
import sys
import tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

LOGS = tempfile.mkdtemp(prefix='tableraid_test_logs_')
os.environ['TABLERAID_SAVE_DIR'] = 'off'  # all before api.main, which reads them
os.environ['TABLERAID_LOG_DIR'] = LOGS
os.environ['TABLERAID_LOGS_PER_PLAYER'] = '3'

from fastapi import HTTPException

import api.main as server
import api.player_logs as player_logs


def as_player(name, route, *args):
    token = player_logs.player_id.set(name)
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            return route(*args)
    finally:
        player_logs.player_id.reset(token)


def play(name, tab):
    as_player(name, server.start_game, server.StartRequest(encounter='sael', heroes=['Warrior']), tab)
    zone = server.sessions[tab].placement_zone[0]
    as_player(name, server.submit_action, server.ActionRequest(type='place_hero', x=zone.x, y=zone.y), tab)
    as_player(name, server.submit_action, server.ActionRequest(type='end_turn'), tab)


def listed(name):
    return [log['file'] for log in as_player(name, server.replay_logs)['logs'] if log['source'] == 'log']


def test_players_see_only_their_own():
    play('ann', 'ann-tab')
    play('bob', 'bob-tab')
    play('ann', 'ann-tab2')  # another tab in the same browser
    assert len(listed('ann')) == 2 and len(listed('bob')) == 1
    assert not set(listed('ann')) & set(listed('bob'))
    load = server.ReplayLoadRequest(file=listed('ann')[0])
    assert as_player('ann', server.replay_load, load, 'ann-tab')['frame']['total'] == 2
    while not (frame := as_player('ann', server.replay_step, 'ann-tab'))['done']:
        pass
    assert frame['diverged_at'] is None
    # the file holds only what the replay needed, and a changed board is still noticed
    path = os.path.join(as_player('ann', server.player_logs.current_dir), load.file)
    with open(path, encoding='utf-8') as f:
        text = f.read()
    assert '"state"' not in text and len(text) < 2000, len(text)
    last = [json.loads(line) for line in text.splitlines()][-1]
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text.replace(last['board'], 'different'))
    as_player('ann', server.replay_load, load, 'ann-tab')
    assert as_player('ann', server.replay_seek, server.ReplaySeekRequest(index=2), 'ann-tab')['diverged_at'] == 1
    for stranger in ('bob', None, '../ann'):
        try:
            as_player(stranger, server.replay_load, load, 'bob-tab')
            assert False
        except HTTPException as e:
            assert e.status_code == 404
    print("✓ test_players_see_only_their_own")


def test_campaign_fights_are_logged():
    heroes = ['Warrior', 'Paladin', 'Rogue', 'Ranger', 'Mage', 'Priest']
    as_player('cat', server.campaign_create, server.CampaignCreateRequest(roster=heroes * 2), 'cat-tab')
    ids = [r['hero_id'] for r in server.campaign_sessions['cat-tab'].roster][:6]
    as_player('cat', server.campaign_party, server.CampaignPartyRequest(hero_ids=ids), 'cat-tab')
    as_player('cat', server.campaign_fight_start, server.CampaignFightStartRequest(), 'cat-tab')
    assert len(listed('cat')) == 1
    print("✓ test_campaign_fights_are_logged")


def test_no_player_id_means_no_log():
    before = sorted(os.listdir(LOGS))
    play(None, 'old-page')
    assert sorted(os.listdir(LOGS)) == before and listed(None) == []
    print("✓ test_no_player_id_means_no_log")


def test_old_logs_are_deleted():
    for i in range(4):
        play('dan', f'dan-tab{i}')
    newest = listed('dan')[:3]
    server.player_logs.purge()
    assert listed('dan') == newest and len(listed('ann')) == 2

    folder = as_player('bob', server.player_logs.current_dir)
    os.utime(os.path.join(folder, listed('bob')[0]), (0, 0))
    server.player_logs.purge()
    assert not os.path.exists(folder)

    player_logs.MAX_TOTAL_BYTES = 0
    server.player_logs.purge()
    assert os.listdir(LOGS) == []
    print("✓ test_old_logs_are_deleted")


if __name__ == "__main__":
    test_players_see_only_their_own()
    test_campaign_fights_are_logged()
    test_no_player_id_means_no_log()
    test_old_logs_are_deleted()
    print("\n🎉 All player log tests passed!")
