#!/usr/bin/env python3
"""
The campaign leaderboard (api/leaderboard.py): what a campaign records, the ranking rules,
submitting through the routes, public replays, signed saves, and surviving a restart.

Run with:  python test_leaderboard.py
"""

import base64
import json
import os
import random
import sys
import tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

SAVES = tempfile.mkdtemp(prefix='tableraid_test_board_')
os.environ['TABLERAID_SAVE_DIR'] = SAVES  # both before api.main, which reads them
os.environ['TABLERAID_LOG_DIR'] = 'off'

from fastapi import HTTPException

import api.main as server
from api.campaign_session import CampaignSession, HEROIC, NORMAL
from api.leaderboard import DUO_BOARD, SOLO, Leaderboard, rank_key
from api.save_signing import SaveSigner
from api.session_store import dump_campaign, load_campaign
from encounters.encounter_base import DUO
from encounters.encounter_sael import EncounterSael
from figure import FigureType
from player import Player


def kills(**bosses):
    """kills(sael=(1, 20)): Sa'el first beaten in week 1, with 20 HP of overtime."""
    return {b: {'week': w, 'overtime': o, 'mode': NORMAL, 'replay': None} for b, (w, o) in bosses.items()}


def new_campaign():
    cs = CampaignSession()
    cs.create(['Warrior', 'Priest'])
    cs.select_party([r['hero_id'] for r in cs.roster])
    return cs


def give_loot(cs):
    if cs.phase == 'loot':
        cs.assign_loot([{'item_id': i, 'hero_id': (cs.week_party or [cs.roster[0]['hero_id']])[0]} for i in cs.pending_loot])


def win(cs, mode=NORMAL, overtime=0):
    cs.start_fight(mode)
    f = cs.current_fight
    for c in list(f.placement_zone)[:len(f.placement_queue)]:
        f.action_place_hero(c.x, c.y)
    boss = f.map.get_figures_by_type(FigureType.BOSS)[0]
    boss.lose_health(boss.max_health)
    if overtime:
        f.action_continue_fight()
        f.map.get_figures_by_type(FigureType.BOSS)[0].lose_health(overtime)
    f.action_end_fight()
    cs.handle_fight_outcome()


def next_week(cs):
    give_loot(cs)
    cs.end_week()
    give_loot(cs)
    cs.select_party([r['hero_id'] for r in cs.roster])


def status_of(fn, *args):
    try:
        fn(*args)
    except HTTPException as e:
        return e.status_code
    assert False, "should have been refused"


def test_ranking():
    best_first = [
        kills(sael=(9, 0), como=(9, 0), ramparts=(9, 0)),  # furthest boss beats everything else
        kills(sael=(1, 0), como=(4, 0)),     # Andrew's example: both beat Como in week 4...
        kills(sael=(2, 90), como=(4, 90)),   # ...but this one needed until week 2 for Sa'el
        kills(sael=(3, 0), como=(5, 30)),    # overtime on the latest boss first
        kills(sael=(3, 80), como=(5, 29)),
        kills(sael=(3, 79), como=(5, 29)),   # then on the one before
        kills(sael=(1, 500)),
        kills(sael=(2, 10)),
        kills(sael=(2, None)),               # from before overtime was recorded
    ]
    shuffled = random.sample(best_first, len(best_first))
    assert sorted(shuffled, key=rank_key) == best_first
    print("✓ test_ranking")


def test_first_kills():
    cs = new_campaign()
    next_week(cs)
    win(cs, HEROIC, overtime=35)
    replay = cs.first_kills['sael']['replay']
    assert cs.first_kills == {'sael': {'week': 2, 'overtime': 35, 'mode': HEROIC, 'replay': replay}} and cs.phase == 'loot'
    give_loot(cs)
    win(cs, NORMAL, overtime=70)  # later kills change nothing, on either difficulty
    next_week(cs)
    cs.farm_fight(NORMAL)
    give_loot(cs)
    win(cs, NORMAL)
    want = {'sael': {'week': 2, 'overtime': 35, 'mode': HEROIC, 'replay': replay},
            'como': {'week': 3, 'overtime': 0, 'mode': NORMAL, 'replay': cs.first_kills['como']['replay']}}
    assert cs.first_kills == want and replay and want['como']['replay']
    give_loot(cs)
    for copy in (CampaignSession.from_save(cs.export_save(), signed=True), load_campaign(json.loads(json.dumps(dump_campaign(cs))))[0]):
        assert copy.first_kills == want and copy.campaign_id == cs.campaign_id
    print("✓ test_first_kills")


def test_campaigns_from_before():
    """An old campaign's weeks come from its log; without one, a kill counts as this week's."""
    cs = new_campaign()
    next_week(cs)
    win(cs)
    next_week(cs)
    next_week(cs)
    old = json.loads(base64.b64decode(cs.export_save()))
    del old['first_kills'], old['campaign_id']
    load = lambda d: CampaignSession.from_save(base64.b64encode(json.dumps(d).encode()).decode())
    assert load(old).first_kills == {'sael': {'week': 2, 'overtime': None, 'mode': NORMAL, 'replay': None}}
    assert load({**old, 'log': []}).first_kills['sael']['week'] == 4
    for bad in ({'sael': {'week': 99, 'overtime': 0, 'mode': NORMAL}}, {'nobody': {'week': 1, 'overtime': 0, 'mode': NORMAL}},
                {'sael': {'week': 1, 'overtime': 'x', 'mode': NORMAL}}, {'sael': 3}, []):
        try:
            load({**old, 'first_kills': bad})
            assert False, f"{bad} should have been refused"
        except ValueError:
            pass
    print("✓ test_campaigns_from_before")


def submit(tab, name=None, player=None):
    return server.campaign_submit_score(server.LeaderboardSubmitRequest(name=name), tab, player)


def test_submitting():
    server.leaderboard = Leaderboard(SAVES)
    ann = server.campaign_sessions['ann'] = new_campaign()
    assert status_of(submit, 'ann', 'Ann') == 400  # nothing beaten yet
    assert status_of(submit, 'nobody', 'Ann') == 404
    win(ann, overtime=10)
    board = submit('ann', '  Ann\n the  Great ' + 'x' * 99)[SOLO]  # straight from the loot screen
    assert len(board) == 1 and board[0]['name'].startswith('Ann the Great x') and len(board[0]['name']) == 40
    bob = server.campaign_sessions['bob'] = new_campaign()
    win(bob, overtime=20)
    board = submit('bob', 'someone else', Player(id='b', name='Bob'))[SOLO]
    assert [(r['rank'], r['yours']) for r in board] == [(1, True), (2, False)] and board[0]['name'] == 'Bob'
    assert ann.campaign_id not in json.dumps(board)
    # Going further updates the same row
    early = ann.export_save()
    give_loot(ann)
    win(ann)
    board = submit('ann', 'Ann')[SOLO]
    assert [r['name'] for r in board] == ['Ann', 'Bob'] and [k['id'] for k in board[0]['kills']] == ['sael', 'como']
    # An old copy of the campaign can't take that back
    server.campaign_sessions['copy'] = CampaignSession.from_save(early, signed=True)
    assert status_of(submit, 'copy', 'Ann') == 400
    # A tie on everything shares a rank
    cat = server.campaign_sessions['cat'] = new_campaign()
    win(cat, overtime=20)
    assert [r['rank'] for r in submit('cat')[SOLO]] == [1, 2, 2]
    print("✓ test_submitting")


def watch(row, fight, tab='stranger'):
    server.leaderboard_replay(server.LeaderboardReplayRequest(row=row, fight=fight), tab)
    frame = server.replay_seek(server.ReplaySeekRequest(index=10_000), tab)
    assert frame['done'] and frame['diverged_at'] is None
    return server.replays[tab].session


def test_replays_are_public():
    """Anyone can watch a submitted fight, and it plays out as it did. Fights are played for real here, until one is won."""
    tuning = EncounterSael.TUNING[NORMAL]
    full_health, tuning['boss_health'] = tuning['boss_health'], 15  # so that simple play wins
    rng = random.Random(3)
    for _ in range(20):
        cs = CampaignSession()
        cs.create(['Warrior', 'Rogue', 'Ranger', 'Mage', 'Paladin', 'Priest'])
        cs.select_party([r['hero_id'] for r in cs.roster])
        cs.start_fight(NORMAL)
        fight = cs.current_fight
        play(fight, rng)
        if fight.victory:
            fight.action_continue_fight()
            play(fight, rng)
            break
    assert fight.victory and fight.boss_damage() > 15, "no fight was won in overtime"
    damage, log = fight.boss_damage(), list(fight.log_messages)
    if fight.phase != 'game_over':
        fight.action_end_fight()
    cs.handle_fight_outcome()
    server.campaign_sessions['eve'] = cs
    view = submit('eve', 'Eve')
    row = next(r for r in view[SOLO] if r['yours'])
    assert row['kills'][0]['replay'] is True and 'replay' in server.serialize_campaign_response(cs)['campaign']['first_kills'][0]
    server.leaderboard = Leaderboard(SAVES)  # after a restart
    seen = watch(row['id'], 'sael')
    assert seen.victory and seen.boss_damage() == damage and seen.boss_damage() - seen.boss_max_health() == row['kills'][0]['overtime']
    assert seen.log_messages[:len(log)] == log
    for other in ((row['id'], 'como'), ('nobody', 'sael'), (row['id'], '../leaderboard'), (cs.campaign_id, 'sael')):
        assert status_of(watch, *other) == 404
    tuning['boss_health'] = full_health  # the game's numbers change: the replay still opens, and says so
    server.leaderboard_replay(server.LeaderboardReplayRequest(row=row['id'], fight='sael'), 'stranger')
    assert server.replay_seek(server.ReplaySeekRequest(index=10_000), 'stranger')['diverged_at'] is not None
    memory = Leaderboard(None)
    memory.submit(SOLO, cs, 'Eve')
    assert memory.open_replay(row['id'], 'sael').actions
    print(f"✓ test_replays_are_public ({len(cs.first_kills['sael']['replay'])} characters for {len(fight.game_log.entries)} log entries)")


def play(fight, rng):
    """Everyone walks at the boss and hits it, until the fight is won or lost."""
    while fight.phase == 'placement':
        spot = rng.choice(fight.placement_zone)
        try:
            fight.action_place_hero(spot.x, spot.y)
        except ValueError:
            pass

    def attempt(action, *args):
        try:
            action(*args)
        except ValueError:
            return
        while fight.phase == 'hero_turn' and fight.controller.pending_interaction:
            boss = fight.map.get_figures_by_type(FigureType.BOSS)[0].position
            choices = fight.controller.pending_interaction['valid_choices']
            spot = min(((c['x'], c['y']) if isinstance(c, dict) else (c.x, c.y) for c in choices),
                       key=lambda c: max(abs(c[0] - boss.x), abs(c[1] - boss.y)), default=None)
            if spot is None:
                return
            fight.action_select(*spot)

    for _ in range(40):
        for hero in list(fight.heroes):
            for action in (fight.action_activate_hero, fight.action_basic_move, fight.action_basic_attack):
                if fight.phase != 'hero_turn':
                    return
                attempt(action, hero.name)
        if fight.phase == 'hero_turn':
            fight.action_end_turn()
        if fight.phase != 'hero_turn':
            return


def test_only_real_saves_count():
    fay = server.campaign_sessions['fay'] = new_campaign()
    win(fay, overtime=10)
    give_loot(fay)
    real = server.campaign_export('fay')['save_string']

    def imported(save_string):
        return server.campaign_import(server.CampaignImportRequest(save_string=save_string), 'guest')['campaign']

    def edited(**changes):
        return base64.b64encode(json.dumps({**json.loads(base64.b64decode(real)), **changes}).encode()).decode()

    assert imported(real)['verified']
    assert [r['name'] for r in submit('guest', 'Fay')[SOLO] if r['yours']] == ['Fay']
    better = {'sael': {'week': 1, 'overtime': 999, 'mode': NORMAL, 'replay': 'x'}}
    unsigned = json.loads(base64.b64decode(real))
    del unsigned['signature']
    for fake in (edited(first_kills=better), edited(week=2), edited(signature='0' * 64), edited(signature=None),
                 base64.b64encode(json.dumps(unsigned).encode()).decode(), SaveSigner().sign(real)):
        assert not imported(fake)['verified']
        assert status_of(submit, 'guest', 'Fay') == 400
    assert not imported(edited(first_kills=better))['first_kills'][0]['replay']
    # Exporting it again, which signs it, or a restart doesn't launder it
    laundered = server.campaign_export('guest')['save_string']
    assert server.save_signer.is_signed(laundered) and not imported(laundered)['verified']
    assert not load_campaign(json.loads(json.dumps(dump_campaign(server.campaign_sessions['guest']))))[0].verified
    assert SaveSigner(SAVES).is_signed(real)  # the key outlives a restart
    print("✓ test_only_real_saves_count")


def test_two_player_board():
    created = server.duo_create(server.DuoCreateRequest(campaign=True), None)
    code = created['duo']['code']
    request = server.DuoLeaderboardRequest(code=code, token=created['token'], name='Team')
    assert status_of(server.duo_submit_score, request) == 400
    campaign = server.duo_rooms[code].campaign
    campaign.first_kills = {'sael': {'week': 1, 'overtime': 5, 'mode': DUO, 'replay': None}}
    solo_before = len(server.leaderboard.boards[SOLO])
    view = server.duo_submit_score(request)
    assert [r['name'] for r in view[DUO_BOARD]] == ['Team'] and len(view[SOLO]) == solo_before
    assert server.get_leaderboard(code, 'nobody')[DUO_BOARD][0]['yours']
    assert not server.get_leaderboard('gone', 'nobody')[DUO_BOARD][0]['yours']
    assert status_of(server.duo_submit_score, server.DuoLeaderboardRequest(code=code, token='x')) == 403
    print("✓ test_two_player_board")


def test_survives_restart():
    before = server.leaderboard.view()
    for entry in os.scandir(SAVES):
        os.utime(entry.path, (0, 0))
    server.store.purge()  # guests' games expire, scores don't
    assert Leaderboard(SAVES).view() == before and before[SOLO] and before[DUO_BOARD]
    print("✓ test_survives_restart")


def test_problems_with_the_file():
    folder = tempfile.mkdtemp(prefix='tableraid_test_board_')
    path = os.path.join(folder, 'leaderboard.json')
    with open(path, 'w', encoding='utf-8') as f:
        f.write('{"solo": ')
    board = Leaderboard(folder)
    assert board.view() == {SOLO: [], DUO_BOARD: []}
    assert any('unreadable' in name for name in os.listdir(folder))  # kept, not overwritten
    # A score that can't be saved isn't shown as if it had been
    cs = new_campaign()
    win(cs)
    board.path = os.path.join(folder, 'missing', 'leaderboard.json')
    try:
        board.submit(SOLO, cs, 'Ann')
        assert False, "should have failed"
    except OSError:
        assert not board.view()[SOLO]
    Leaderboard(None).submit(SOLO, cs, 'Ann')  # saving is off: in memory only
    print("✓ test_problems_with_the_file")


if __name__ == "__main__":
    test_ranking()
    test_first_kills()
    test_campaigns_from_before()
    test_submitting()
    test_replays_are_public()
    test_only_real_saves_count()
    test_two_player_board()
    test_survives_restart()
    test_problems_with_the_file()
    print("\n🎉 All leaderboard tests passed!")
