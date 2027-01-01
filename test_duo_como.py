#!/usr/bin/env python3
"""
The two-player Comorragh: his numbers, triple attack, splash and Hellfire explosions as a 2x2 boss,
choices in the enemy turn (Visage of Terror) and picking the boss in the lobby.

Run with:  python test_duo_como.py
"""

import json
import random

from test_duo import (BOTH, PARTY, Attacks, check_big_boss, hero, play_round, put, quiet, refused, status)  # first: it turns logs and saves off

import api.main as server
import encounters.card_effects_como as cards
from api.duo import DuoRoom, dump_room, load_room
from api.game_session import GameSession
from api.serializers import TraceStepRecorder
from combat_trace import recording
from coords import Coords
from encounters.encounter_como import EncounterComo
from figure import Figure, FigureType
from game_conditions import Condition
from game_targeting import TargetingContext

SECOND_PARTY = ['Shaman', 'Warlock', 'Arcanist', 'Ranger', 'Priest']


def make_room(parties=(PARTY, PARTY), place=True):
    room = DuoRoom()
    room.join(), room.join()
    room.set_encounter('como')
    for seat, party in enumerate(parties):
        room.set_party(seat, list(party), [[] for _ in party], True)
    while place and room.session.phase == 'placement':
        for seat in (0, 1):
            zone = room.view(seat, BOTH)['fight']['placement_zone']
            if zone:
                room.command(seat, 'place_hero', **zone[0])
    return room


def boss_of(room):
    return room.session.map.get_figures_by_type(FigureType.BOSS)[0]


def lava(m, *squares):
    for square in squares:
        m.add_figure(Figure('LAVA', FigureType.MARKER, hazard_damage=1), Coords(*square), on_occupied='colocate')


def walk_up(room):
    """Everyone moves away from the bottom edge, so that they have somewhere to flee to."""
    for h in room.session.heroes:
        room.command(h.team, 'activate', h.name)
        choices = room.command(h.team, 'move', h.name)['valid_choices']
        best = max(choices, key=lambda c: c['y'] if c['y'] < 4 else 0)
        room.command(h.team, 'move', h.name, picks=[(best['x'], best['y'])])


def end_turn(room):
    for seat in (0, 1):
        quiet(room.command, seat, 'end_turn')


def test_numbers():
    room = make_room()
    m, boss = room.session.map, boss_of(room)
    assert (m.width, m.height, boss.size, boss.max_health, boss.icon) == (12, 12, 2, 240, 'como_large')
    assert boss.position == Coords(5, 5) and not m.get_figures_by_name('LAVA')
    end_turn(room)  # Call of the Legion
    assert len(m.get_figures_by_name('Incoming Meteor')) == 2
    end_turn(room)
    m = room.session.map
    assert len(m.get_figures_by_name('LAVA')) == 2 and len(m.get_figures_by_name('Incoming Meteor')) == 2
    assert [f.max_health for f in m.get_figures_by_name('Doomguard')] == [6, 6]
    assert not m.encounter.spawn_doomguard_on_meteor
    end_turn(room)
    assert len(room.session.map.get_figures_by_name('Doomguard')) == 2  # the next meteors bring none
    m = room.session.map
    quiet(cards.como_rite, m)
    assert boss_of(room).get_condition(Condition.SHIELDED) == 20
    text = json.dumps(m.encounter.get_card_reference(), default=str)
    for expected in ('has 6HP', 'Each meteor that lands', 'gains 20 Shield', 'attacks 3 times', 'deals 3 Physical', '3 Physical and 3 Elemental', 'all heroes'):
        assert expected in text, expected
    # The one-player fight is as it was
    solo = GameSession()
    solo.start_simple('como', PARTY)
    boss = solo.map.get_figures_by_type(FigureType.BOSS)[0]
    assert (solo.map.width, boss.size, boss.max_health, len(solo.map.get_figures_by_name('LAVA'))) == (11, 1, 120, 8)


def test_three_attacks_spread_out():
    seconds = set()
    for seed in range(30):
        random.seed(seed)
        room = make_room()
        m, boss = room.session.map, boss_of(room)  # covers (5,5) to (6,6)
        put(room, 'Warrior', 7, 6)
        put(room, 'Paladin', 4, 5)
        put(room, 'Rogue', 5, 4)
        hero(room, 'Warrior').figure.targeting_parameters[TargetingContext.TARGETING_PRIORITY] = 1
        hits = Attacks(m)
        quiet(cards.como_form_champion_attack, m, boss)
        names = [h[0] for h in hits.made]
        assert all(h[1:] == (3, 0) for h in hits.made) and len(names) == 3
        assert names[0] == 'Warrior' and names[2] != names[1], names
        assert hero(room, 'Warrior').figure.targeting_parameters[TargetingContext.TARGETING_PRIORITY] == 1
        seconds.add(names[1])
    assert seconds == {'Warrior', 'Paladin', 'Rogue'}, seconds
    # Alone, he takes all three
    room = make_room()
    put(room, 'Warrior', 7, 6)
    hits = Attacks(room.session.map)
    quiet(cards.como_form_champion_attack, room.session.map, boss_of(room))
    assert hits.made == [('Warrior', 3, 0)] * 3


def test_line_from_a_big_boss():
    room = make_room()
    m, boss = room.session.map, boss_of(room)
    put(room, 'Warrior', 7, 6)
    put(room, 'Mage', 9, 6)      # range 3 from his edge, straight behind
    put(room, 'Rogue', 10, 6)    # too far
    put(room, 'Paladin', 9, 5)   # beside the line
    hits = Attacks(m)
    steps = TraceStepRecorder(room.session)
    with recording(steps):
        quiet(cards.como_form_champion_attack, m, boss)
    assert hits.made == [('Warrior', 3, 0), ('Mage', 3, 0)] * 3, hits.made
    lines = [s for s in steps.steps if s['kind'] == 'line']
    assert [(s['source']['position'], s['to']) for s in lines] == [({'x': 6, 'y': 6}, {'x': 9, 'y': 6})] * 3


def test_inferno_splash():
    room = make_room()
    m, boss = room.session.map, boss_of(room)
    quiet(cards.como_form_swap, m)
    put(room, 'Warrior', 7, 6)
    put(room, 'Mage', 8, 6)
    put(room, 'Rogue', 9, 6)
    put(room, 'Paladin', 10, 6)
    hits = Attacks(m)
    steps = TraceStepRecorder(room.session)
    with recording(steps):
        quiet(cards.como_basic_action, m, boss, m.encounter)
    assert hits.made[0] == ('Warrior', 3, 3)
    assert sorted(hits.made[1:]) == [('Mage', 0, 2), ('Rogue', 0, 1)], hits.made
    splash = next(s for s in steps.steps if s['kind'] == 'aoe')
    assert (splash['origin'], splash['radius']) == ({'x': 7, 'y': 6}, 2)  # drawn around the target, not him
    # The one-player splash hasn't changed
    solo = GameSession()
    solo.start_simple('como', PARTY)
    assert solo.map.encounter.tuning['inferno_splash'] == (1,)


def test_hellfire_on_a_burning_hero():
    room = make_room()
    m, boss = room.session.map, boss_of(room)
    warrior = hero(room, 'Warrior').figure
    quiet(m.deal_damage, boss, warrior, 0, 3)
    assert not warrior.get_effect('hellfire_explosion_pending')  # only started burning
    quiet(m.deal_damage, boss, warrior, 0, 3)
    warrior.current_health = warrior.max_health
    quiet(m.deal_damage, boss, warrior, 0, 3)
    warrior.current_health = warrior.max_health
    assert warrior.get_condition(Condition.BURN) == 9
    hits = Attacks(m)
    quiet(m.encounter.resolve_hellfire_explosions)
    assert sorted(hits.made) == sorted([(h.name, 0, 1) for h in room.session.heroes] * 2)  # two procs, everyone
    hits.made.clear()
    quiet(m.encounter.resolve_hellfire_explosions)
    assert not hits.made


def test_hellfire_from_walking_through_lava():
    room = make_room()
    m = room.session.map
    put(room, 'Warrior', 0, 5)
    lava(m, *[(x, y) for x in (1, 2, 3) for y in range(12)])
    warrior = hero(room, 'Warrior').figure
    warrior.add_condition(Condition.BURN, 1)
    before = room.view(0, BOTH)['fight']['log']
    room.command(0, 'activate', 'Warrior')
    steps = room.version
    quiet(room.command, 0, 'move', 'Warrior', picks=[(3, 5)])
    news = json.dumps(room.view(1, BOTH, steps)['updates'])
    assert 'Warrior explodes!' in news and before is not None


def test_rite_covers_the_lava():
    for corner in ((0, 11), (11, 11), (11, 0)):
        room = make_room()
        m, boss = room.session.map, boss_of(room)
        for i, h in enumerate(room.session.heroes):
            put(room, h.name, 1 + i, 5 if corner[1] == 0 else 0)
        m.move_figure(boss, Coords(5, 7))
        lava(m, corner, (3, 3))
        quiet(cards._rite_move_big, m, boss, m.get_figures_by_name('LAVA'), [h.figure for h in room.session.heroes])
        assert Coords(*corner) in m.squares_of(boss), (corner, boss.position)
        check_big_boss(m)
        boss.current_health = 100
        quiet(m.encounter.lava_heal)
        assert boss.current_health == 101


def test_meteor_shower():
    room = make_room()
    encounter = room.session.map.encounter
    encounter.next_card = next(c for c in encounter.special_cards if c['name'] == 'Meteor Shower')
    assert 'summons 3 additional' in encounter.next_card['text']
    end_turn(room)
    assert len(room.session.map.get_figures_by_name('Incoming Meteor')) == 5
    solo = GameSession()
    solo.start_simple('como', PARTY)
    assert (solo.map.encounter.tuning['shower_meteors'], solo.map.encounter.tuning['meteors_per_round']) == (2, 1)


def test_visage_asks_each_heros_player():
    build_deck = EncounterComo.build_deck

    def visage_first(self):  # also for the restarted server, which plays the fight again
        build_deck(self)
        self.deck.sort(key=lambda c: c['name'] != 'Visage of Terror')
    EncounterComo.build_deck = visage_first
    try:
        check_visage()
    finally:
        EncounterComo.build_deck = build_deck


def check_visage():
    room = make_room()
    walk_up(room)
    end_turn(room)
    s = room.session
    assert s.phase == 'enemy_turn', s.phase
    asked = []
    while s.phase == 'enemy_turn':
        name = s.controller.pending_interaction['hero_name']
        seat = hero(room, name).team
        mine, theirs = (room.view(i, BOTH)['fight'] for i in (seat, 1 - seat))
        assert mine['pending_interaction']['hero_name'] == name and mine['other_choosing'] is None
        assert theirs['pending_interaction'] is None and name in theirs['other_choosing']
        assert not mine['undo_available'] and not theirs['undo_available']
        square = mine['pending_interaction']['valid_choices'][0]
        refused(room.command, 1 - seat, 'select', **square, says='other player is choosing')
        refused(room.command, seat, 'select', x=boss_of(room).position.x, y=boss_of(room).position.y)
        refused(room.command, seat, 'activate', name, says='Not in hero turn')
        if len(asked) == 1:  # and a restarted server picks it up in the middle
            room, resumed = quiet(load_room, json.loads(json.dumps(dump_room(room))))
            s = room.session
            assert resumed and s.phase == 'enemy_turn'
        version = room.version
        quiet(room.command, seat, 'select', **square)
        assert room.view(seat, BOTH, version)['updates'][0]['seat'] is None
        asked.append(name)
    assert len(asked) == len(set(asked)) and {hero(room, n).team for n in asked} == {0, 1}
    assert s.phase == 'hero_turn' and s.map.current_round == 2 and len(s.map.get_figures_by_name('Incoming Meteor')) == 2
    refused(room.command, 0, 'select', x=0, y=0, says='nothing to choose')


def test_visage_after_a_deadly_explosion():
    """The hero who'd be asked first dies in an explosion set off by the same turn's attack."""
    room = make_room()
    m = room.session.map
    quiet(cards.como_form_swap, m)
    put(room, 'Warrior', 7, 6)
    warrior = hero(room, 'Warrior').figure
    warrior.max_health = warrior.current_health = 50
    warrior.add_condition(Condition.BURN, 5)
    for h in room.session.heroes:
        if h.name != 'Warrior':
            h.figure.current_health, h.figure.elemental_def = 1, 7  # can't block
    m.encounter.next_card = next(c for c in m.encounter.special_cards if c['name'] == 'Visage of Terror')
    quiet(m.execute_boss_turn)
    assert [h.name for h in room.session.heroes if h.figure.position] == ['Warrior']
    assert room.session.controller.pending_interaction['hero_name'] == 'Warrior'


def test_choosing_the_boss():
    first = server.duo_create(player=None)
    code = first['duo']['code']
    second = server.duo_join(server.DuoJoinRequest(code=code), player=None)
    ask = lambda who, cls, **kwargs: cls(code=code, token=who['token'], **kwargs)
    party = {'heroes': PARTY, 'items': [[] for _ in PARTY], 'ready': True}
    server.duo_party(ask(first, server.DuoPartyRequest, **party))
    res = server.duo_encounter(ask(second, server.DuoEncounterRequest, encounter='como'))['duo']
    assert res['encounter'] == 'como' and res['ready'] == [False, False] and res['parties'][0]['heroes'] == PARTY
    for bad in ('smite', 'nobody'):
        assert status(server.duo_encounter, ask(first, server.DuoEncounterRequest, encounter=bad)) == 400
    for who in (first, second):
        fight = server.duo_party(ask(who, server.DuoPartyRequest, **party))['fight']
    assert fight['encounter'] == {'id': 'como', 'mode': 'duo'}
    assert status(server.duo_encounter, ask(first, server.DuoEncounterRequest, encounter='sael')) == 400
    assert {e['id'] for e in GameSession().get_encounters() if e['duo']} == {'sael', 'como', 'aveliss'}


def test_whole_fights():
    """Random play from start to finish, fleeing included, then the same fight from its log."""
    from api.replay import Replay
    played, ends = set(), set()
    for seed in range(4):
        random.seed(seed)
        room = quiet(make_room, (PARTY, SECOND_PARTY))
        for h in room.session.heroes:
            if seed > 1:  # live long enough to see every card
                h.figure.max_health = h.figure.current_health = 200
        rng = random.Random(seed)
        for _ in range(20):
            if room.session.phase == 'game_over':
                break
            played.add(room.session.map.encounter.next_card['name'])
            play_round(room, rng)
            while room.session.phase == 'enemy_turn':
                pending = room.session.controller.pending_interaction
                quiet(room.command, hero(room, pending['hero_name']).team, 'select', **rng.choice(pending['valid_choices']))
            boss = room.session.map.get_figures_by_type(FigureType.BOSS)
            assert all(len(room.session.map.squares_of(b)) == 4 for b in boss)
            json.dumps(room.view(0, BOTH, 0))
        if seed < 2:
            replay = Replay(entries=room.session.game_log.entries)
            quiet(replay.seek, len(replay.actions))
            assert replay.diverged_at is None
        ends.add(room.session.phase)
    assert len(played) == 5, played
    print(f"  ended in {ends}")


if __name__ == '__main__':
    for name, test in list(globals().items()):
        if name.startswith('test_') and callable(test):
            print(name)
            test()
    print('All two-player Comorragh tests passed')
