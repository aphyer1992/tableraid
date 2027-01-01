#!/usr/bin/env python3
"""
The two-player campaign (api/duo_campaign.py): rosters and parties per player, what takes both
players, loot amounts and taking turns with the loot, saves, and the routes.

Run with:  python test_duo_campaign.py
"""

import json
import os
import sys
import tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ['TABLERAID_LOG_DIR'] = 'off'  # before api.main, which would log these fights to logs/
os.environ['TABLERAID_SAVE_DIR'] = 'off'  # ... and save them to saves/

from fastapi import HTTPException

import api.main as server
from api.campaign_session import BOSS_LOOT_TABLES, CRAFTABLE_ITEMS, CampaignSession, fight_is_built, fights_for_mode
from api.duo import DuoRoom
from api.duo_campaign import CampaignRoom
from api.game_session import ENCOUNTER_REGISTRY, GameSession
from api.session_store import SessionStore
from encounters.encounter_base import DUO
from figure import FigureType
from items import ITEM_REGISTRY, active_item_ids

ROSTER = ['Warrior', 'Paladin', 'Rogue', 'Ranger', 'Mage', 'Priest']
BOTH = [True, True]


def refused(fn, *args, says=None, **kwargs):
    try:
        fn(*args, **kwargs)
    except ValueError as e:
        assert says is None or says in str(e), f"refused with {e!r}, expected {says!r}"
    else:
        assert False, f"{args} should have been refused"


def make_room(parties=True):
    room = CampaignRoom()
    for seat in (0, 1):
        room.join()
        room.campaign_command(seat, 'roster', archetypes=ROSTER)
    if parties:
        confirm(room)
    return room


def confirm(room):
    for seat in (0, 1):
        ids = [r['hero_id'] for r in room.campaign.heroes_of(seat)]
        room.campaign_command(seat, 'party', hero_ids=ids[:room.campaign.party_size()])


def both(room, ballot):
    for seat in (0, 1):
        room.campaign_command(seat, 'ballot', ballot=ballot)


def start(room):
    both(room, 'fight')
    while room.session.phase == 'placement':
        for seat in (0, 1):
            zone = room.view(seat, BOTH)['fight']['placement_zone']
            if zone:
                room.command(seat, 'place_hero', **zone[0])


def win(room, damage=None):
    """Beat the boss, for `damage` in all, and go back to the campaign."""
    s = room.session
    boss = s.map.get_figures_by_type(FigureType.BOSS)[0]
    boss.lose_health(boss.max_health, source=None) if damage is None else boss.lose_health(damage, source=None)
    assert s.phase == 'victory'
    for seat in (0, 1):
        room.command(seat, 'end_fight')
    room.leave_fight()


def take_all(room):
    """Everyone takes what they can, until the loot is gone."""
    c = room.campaign
    while c.phase == 'loot':
        seat = c.loot_turn
        room.campaign_command(seat, 'take', item_id=c.pending_loot[0], hero_id=c.party_of(seat)[0]
                              if c.loot_source == 'boss' else c.heroes_of(seat)[0]['hero_id'])


def test_fights():
    """An encounter is in the two-player campaign once it has a two-player mode, in dungeon order."""
    fights = fights_for_mode(DUO)
    assert [f['id'] for f in fights][:2] == ['sael', 'como']
    for f in fights:
        encounter = ENCOUNTER_REGISTRY.get(f['id'])
        assert fight_is_built(f, DUO) == (encounter is not None and DUO in encounter.DUO_MODES
                                         and not getattr(encounter, 'PLACEHOLDER', False))
    assert fight_is_built(fights[0], DUO)
    assert [r['mode'] for r in make_room().view(0, BOTH)['campaign']['runs']] == [DUO]


def test_como_plugs_in():
    como = ENCOUNTER_REGISTRY['como']
    before = como.DUO_MODES, como.DUO_PARTY_SIZE
    room = make_room()
    try:
        como.DUO_MODES, como.DUO_PARTY_SIZE = (), 4
        room.campaign.progress[DUO] = 1
        assert room.campaign.run_status(DUO) == 'unbuilt'
        como.DUO_MODES = (DUO,)
        assert room.campaign.run_status(DUO) == 'open' and room.campaign.party_size() == 4
        refused(both, room, 'fight', says='Pick 4')  # parties were picked for a fight of 5
    finally:
        como.DUO_MODES, como.DUO_PARTY_SIZE = before


def test_rosters_are_each_players_own():
    room = CampaignRoom()
    room.join()
    room.join()
    room.campaign_command(1, 'roster', archetypes=ROSTER, names=['Bob'] + [''] * 5)
    refused(room.campaign_command, 1, 'ballot', ballot='end_week', says="hasn't picked")
    refused(room.campaign_command, 1, 'roster', archetypes=ROSTER, says='already')
    refused(room.campaign_command, 0, 'roster', archetypes=['Mage', 'Nobody'])
    assert not room.campaign.heroes_of(0)
    room.campaign_command(0, 'roster', archetypes=ROSTER, names=['Bob'] + [''] * 5)
    c = room.campaign
    assert [r['seat'] for r in c.roster] == [0] * 6 + [1] * 6  # the first player's come first
    assert len({r['display_name'] for r in c.roster}) == 12
    mine, theirs = c.heroes_of(0)[0], c.heroes_of(1)[0]
    assert (mine['display_name'], theirs['display_name']) == ('Bob 2', 'Bob')
    for action, extra in (('rename', {'name': 'X'}), ('equip', {'item_id': 'x'}), ('party', {'hero_ids': [theirs['hero_id']] * 5})):
        refused(room.campaign_command, 0, action, hero_id=theirs['hero_id'], says="other player's", **extra)
    room.campaign_command(0, 'rename', hero_id=mine['hero_id'], name='Ann')
    room.campaign_command(0, 'recruit', archetypes=['Mage'], name='Zed')
    assert [r['display_name'] for r in c.heroes_of(0)][-1] == 'Zed' and [r['seat'] for r in c.roster] == [0] * 7 + [1] * 6
    refused(room.set_party, 0, ROSTER[:5], [[]] * 5, True)


def test_starting_takes_both():
    room = make_room(parties=False)
    refused(room.campaign_command, 0, 'ballot', ballot='fight', says='confirm your party')
    refused(room.campaign_command, 0, 'party', hero_ids=[r['hero_id'] for r in room.campaign.heroes_of(0)], says='Pick 5')
    confirm(room)
    room.campaign_command(0, 'ballot', ballot='fight')
    room.campaign_command(1, 'ballot', ballot='end_week')
    assert room.ballots == ['fight', 'end_week'] and room.campaign.phase == 'hub'
    room.campaign_command(0, 'ballot', ballot=None)
    room.campaign_command(1, 'ballot', ballot='fight')
    assert room.session is None
    refused(room.campaign_command, 0, 'ballot', ballot='farm', says='already beaten')
    ids = room.campaign.party_of(1)
    room.campaign_command(1, 'party', hero_ids=ids)  # changing your party means you aren't ready
    assert room.ballots == [None, None]
    start(room)
    assert room.session.mode == DUO and room.session.phase == 'hero_turn' and room.ballots == [None, None]
    assert [h.team for h in room.session.heroes] == [0] * 5 + [1] * 5
    assert [h.name for h in room.session.heroes][5:] == [r['display_name'] for r in room.campaign.heroes_of(1)][:5]
    refused(room.campaign_command, 0, 'ballot', ballot='end_week', says='Not at hub')


def test_a_refused_start_changes_nothing():
    room = make_room(parties=False)
    room.campaign_command(0, 'recruit', archetypes=['Warlock'], name='')
    room.campaign_command(1, 'rename', hero_id=room.campaign.heroes_of(1)[0]['hero_id'], name='Voidwalker')
    confirm(room)
    ids = [r['hero_id'] for r in room.campaign.heroes_of(0)]
    room.campaign_command(0, 'party', hero_ids=ids[:4] + ids[-1:])
    room.campaign_command(0, 'ballot', ballot='fight')
    refused(room.campaign_command, 1, 'ballot', ballot='fight', says="pet's name")
    assert room.ballots == ['fight', None] and room.campaign.phase == 'hub' and room.session is None


def test_loot_amounts():
    """3 items, +1 for every extra 25% of the boss's health."""
    for extra, items in ((0, 3), (0.24, 3), (0.25, 4), (0.5, 5), (1, 7)):
        room = make_room()
        start(room)
        health = room.session.boss_max_health()
        assert room.view(0, BOTH)['campaign']['fight_loot'] == {
            'rolls': 0, 'next_milestone': health, 'next_rolls': 3}
        win(room, int(health * (1 + extra)))
        assert len(room.campaign.pending_loot) == items, (extra, room.campaign.pending_loot)
        assert room.campaign.best_kills[DUO] == {'sael': items}
    # Quarters of the boss's health also when that isn't 200, but alone it's still every 50
    s = GameSession(allow_overtime=True)
    s.start('sael', [('Mage', 'Mage')])
    assert s.milestone_step() == 50
    s.players = 2
    s.boss_max_health = lambda: 240
    assert s.milestone_step() == 60


def test_taking_turns_with_loot():
    room = make_room()
    start(room)
    win(room)
    c = room.campaign
    first = c.loot_turn
    second = 1 - first
    items = list(c.pending_loot)
    mine, theirs = c.party_of(first), c.party_of(second)
    benched = next(r['hero_id'] for r in c.heroes_of(first) if r['hero_id'] not in mine)
    refused(room.campaign_command, second, 'take', item_id=items[0], hero_id=theirs[0], says='turn')
    refused(room.campaign_command, second, 'pass', says='turn')
    refused(room.campaign_command, first, 'take', item_id=items[0], hero_id=theirs[0], says="other player's")
    refused(room.campaign_command, first, 'take', item_id=items[0], hero_id=benched, says="wasn't in the party")
    refused(room.campaign_command, first, 'take', item_id=CRAFTABLE_ITEMS[0], hero_id=mine[0], says="isn't there")
    refused(c.assign_loot, [])
    assert c.pending_loot == items
    # Any item, not just the first; the hero starts using it
    room.campaign_command(first, 'take', item_id=items[2], hero_id=mine[1])
    hero = next(r for r in c.roster if r['hero_id'] == mine[1])
    assert items[2] in active_item_ids(hero['loot']) and c.pending_loot == items[:2] and c.loot_turn == second
    # A pass only skips a turn, unless the other passes too
    room.campaign_command(second, 'pass')
    room.campaign_command(first, 'take', item_id=items[0], hero_id=mine[1])
    room.campaign_command(second, 'pass')
    assert c.phase == 'loot' and c.pending_loot == items[1:2]
    room.campaign_command(first, 'pass')
    assert c.phase == 'hub' and c.pending_loot == [] and c.progress[DUO] == 1
    assert sum(len(r['loot']) for r in c.roster) == 2 and ITEM_REGISTRY[items[1]].name in ' '.join(c.log)

    # Two crafted items a week. Whoever was second on the boss picks first, then it alternates
    both(room, 'end_week')
    assert c.week == 2 and c.loot_source == 'crafted' and c.loot_turn == second
    assert len(c.pending_loot) == 2 and set(c.pending_loot) <= set(CRAFTABLE_ITEMS)
    for seat in (second, first):  # also for heroes who sat the fight out
        room.campaign_command(seat, 'take', item_id=c.pending_loot[0], hero_id=c.heroes_of(seat)[-1]['hero_id'])
    assert c.phase == 'hub'
    confirm(room)
    both(room, 'farm')  # as good as last time
    assert len(c.pending_loot) == 3 and c.loot_turn == second
    take_all(room)
    both(room, 'end_week')
    assert c.loot_source == 'crafted' and c.loot_turn == first


def test_losing_and_resigning():
    room = make_room()
    start(room)
    room.command(0, 'resign')
    assert room.session is not None
    room.command(0, 'resign')  # changed their mind
    room.command(1, 'resign')
    assert room.session is not None and room.view(0, BOTH)['duo']['votes']['resign'] == [1]
    room.command(0, 'resign')
    c = room.campaign
    assert room.session is None and c.week == 2 and c.loot_source == 'crafted' and room.votes['resign'] == set()
    take_all(room)
    confirm(room)
    start(room)
    for h in list(room.session.heroes):
        h.figure.lose_health(99, source=None)
    assert room.session.phase == 'game_over'
    assert room.view(0, BOTH)['fight']['phase'] == 'game_over'  # both can still see how it ended
    refused(room.command, 0, 'resign')
    room.leave_fight()
    assert c.week == 3 and c.best_kills[DUO] == {}
    refused(room.leave_fight)


def test_saves():
    with tempfile.TemporaryDirectory() as folder:
        store = SessionStore(folder)

        def reload(room):
            assert store.save('duo', room.code, room)
            loaded, resumed = store.load('duo', room.code)
            assert resumed and isinstance(loaded, CampaignRoom) and not loaded.restarted
            for seat in (0, 1):
                a, b = (json.dumps({**r.view(seat, BOTH), 'updates': None}, sort_keys=True) for r in (room, loaded))
                assert a == b
            assert loaded.campaign.next_first_pick == room.campaign.next_first_pick
            return loaded
        empty = CampaignRoom()
        empty.join()
        room = reload(empty)
        room.join()
        room.campaign_command(0, 'roster', archetypes=ROSTER)
        room = reload(room)
        room.campaign_command(1, 'roster', archetypes=ROSTER)
        confirm(room)
        room = reload(room)
        start(room)
        room.command(0, 'activate', 'Mage')
        room = reload(room)
        win(room)
        room = reload(room)
        assert room.campaign.phase == 'loot'
        room.campaign_command(room.campaign.loot_turn, 'pass')
        room = reload(room)
        assert room.campaign.loot_passed
        plain = DuoRoom()
        plain.join()
        store.save('duo', plain.code, plain)
        assert type(store.load('duo', plain.code)[0]) is DuoRoom
        # A fight that can't be set up any more is dropped, and the campaign goes on
        room = make_room()
        both(room, 'fight')
        store.save('duo', room.code, room)
        path = store._path('duo', room.code)
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
        data['campaign']['fight']['encounter'] = 'gone'
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f)
        loaded, resumed = store.load('duo', room.code)
        assert not resumed and not loaded.restarted and loaded.campaign.phase == 'hub'


def test_giving_the_seat_away():
    room = make_room()
    room.campaign_command(1, 'ballot', ballot='fight')
    room.free_other_seat(0, [True, False])
    assert room.ballots == [None, None]
    token = room.join()
    assert room.seat_of(token) == 1 and len(room.campaign.heroes_of(1)) == 6


def test_routes():
    def status(fn, *args):
        try:
            fn(*args)
        except HTTPException as e:
            return e.status_code
        return 200
    first = server.duo_create(server.DuoCreateRequest(campaign=True), player=None)
    code = first['duo']['code']
    second = server.duo_join(server.DuoJoinRequest(code=code), player=None)
    assert first['campaign']['roster'] == [] and second['fight'] is None

    def ask(who, **kwargs):
        return server.DuoCampaignRequest(code=code, token=who['token'], **kwargs)
    for who in (first, second):
        res = server.duo_campaign(ask(who, action='roster', archetypes=ROSTER))
    assert [r['seat'] for r in res['campaign']['roster']] == [0] * 6 + [1] * 6
    assert status(server.duo_campaign, ask(first, action='ballot', ballot='fight')) == 400
    assert status(server.duo_campaign, ask(first, action='nonsense')) == 400
    for who, seat in ((first, 0), (second, 1)):
        ids = [r['hero_id'] for r in res['campaign']['roster'] if r['seat'] == seat][:5]
        server.duo_campaign(ask(who, action='party', hero_ids=ids))
        fight = server.duo_campaign(ask(who, action='ballot', ballot='fight'))['fight']
    assert fight['phase'] == 'placement'
    plain = server.duo_create(player=None)
    req = server.DuoCampaignRequest(code=plain['duo']['code'], token=plain['token'], action='pass')
    assert status(server.duo_campaign, req) == 400 and 'campaign' not in plain


def test_alone_is_unchanged():
    c = CampaignSession()
    c.create(['Mage'])
    c.end_week()
    assert len(c.pending_loot) == 1
    assert c.modes == ('normal', 'heroic') and c.base_loot_rolls == 2
    assert 'seat' not in c.roster[0] and BOSS_LOOT_TABLES['sael']


if __name__ == '__main__':
    for name, test in list(globals().items()):
        if name.startswith('test_') and callable(test):
            print(name)
            test()
    print('All two-player campaign tests passed')
