#!/usr/bin/env python3
"""
Two players in one fight (api/duo.py), and the two-player Sa'el: private choices, energy per
player, shared undo and end turn, a 2x2 boss, saves, and the routes and live updates.

Run with:  python test_duo.py
"""

import asyncio
import contextlib
import io
import json
import os
import random
import sys
import tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ['TABLERAID_LOG_DIR'] = 'off'  # before api.main, which would log these fights to logs/
os.environ['TABLERAID_SAVE_DIR'] = 'off'  # ... and save them to saves/

from fastapi import HTTPException

import api.main as server
import encounters.card_effects_sael as sael_cards
from api.duo import DuoRoom, Listeners, dump_room, load_room
from api.game_session import GameSession
from api.serializers import serialize_session
from api.session_store import SessionStore
from coords import Coords
from encounters.enemy_ai import make_enemy_move, reach
from figure import FigureType
from game_conditions import Condition
from game_log import snapshot_state
from game_targeting import TargetingContext

PARTY = ['Warrior', 'Paladin', 'Rogue', 'Ranger', 'Mage']
BOTH = [True, True]


def quiet(fn, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)


def make_room(parties=(PARTY, PARTY), place=True):
    room = DuoRoom()
    for seat, party in enumerate(parties):
        room.join()
        room.set_party(seat, list(party), [[] for _ in party], True)
    if place:
        while room.session.phase == 'placement':
            for seat in (0, 1):  # in turns, to show that neither has to wait for the other
                zone = room.view(seat, BOTH)['fight']['placement_zone']
                if zone:
                    room.command(seat, 'place_hero', **zone[0])
    return room


def hero(room, name):
    return room.session._get_hero(name)


def picture(room):
    return json.dumps([snapshot_state(room.session), len(room.session.undo_stack), room.session.log_messages,
                       room.session.rng_state, room.version], default=str)


def refused(fn, *args, says=None, **kwargs):
    try:
        fn(*args, **kwargs)
    except ValueError as e:
        assert says is None or says in str(e), f"refused with {e!r}, expected {says!r}"
    else:
        assert False, f"{args} should have been refused"


def put(room, name, x, y):
    m = room.session.map
    m.move_figure(hero(room, name).figure, Coords(x, y))


def test_teams_and_energy():
    room = make_room(place=False)
    s = room.session
    assert [h.team for h in s.heroes] == [0] * 5 + [1] * 5
    assert room.view(1, BOTH)['fight']['placement_next_hero'] == 'Warrior 2'
    room = make_room()
    assert room.session.phase == 'hero_turn'
    for name in ('Warrior', 'Paladin', 'Rogue'):
        room.command(0, 'activate', name)
    room.command(1, 'activate', 'Warrior 2')
    assert [hero(room, n).last_activation_cost for n in ('Warrior', 'Paladin', 'Rogue', 'Warrior 2')] == [0, 1, 2, 0]
    before = picture(room)
    refused(room.command, 0, 'activate', 'Mage 2', says="other player's hero")
    assert picture(room) == before
    # A pet belongs to its owner's player
    pets = make_room((PARTY, ['Warlock'] + PARTY[1:]), place=False).session
    assert pets._get_hero('Voidwalker').team == 1
    refused(make_room, (['Warlock'] * 5, ['Warlock'] * 6), says='Pick 5')


def test_choosing_is_private():
    room = make_room()
    room.command(0, 'activate', 'Mage')
    room.command(1, 'activate', 'Mage 2')
    before = picture(room)
    first = room.command(0, 'move', 'Mage')
    second = room.command(1, 'move', 'Mage 2')
    assert picture(room) == before and room.session.controller.pending_interaction is None
    assert first['hero_name'] == 'Mage' and second['hero_name'] == 'Mage 2'
    # Both want the same square
    squares = [{(c['x'], c['y']) for c in choice['valid_choices']} for choice in (first, second)]
    taken = {(f.position.x, f.position.y) for f in room.session.map.figures}
    square = sorted((squares[0] & squares[1]) - taken)[0]
    assert room.command(0, 'move', 'Mage', picks=[square]) is None
    assert hero(room, 'Mage').figure.position == Coords(*square)
    before = picture(room)
    again = room.command(1, 'move', 'Mage 2', picks=[square])
    assert again['notice'] and again['picks'] == [] and picture(room) == before
    assert {'x': square[0], 'y': square[1]} not in again['valid_choices']
    other = again['valid_choices'][-1]
    assert room.command(1, 'move', 'Mage 2', picks=[(other['x'], other['y'])]) is None
    assert not hero(room, 'Mage 2').move_available
    refused(room.command, 1, 'move', 'Mage 2', says='no move available')
    refused(room.command, 1, 'attack', 'Warrior 2')


def test_two_choices_in_one_action():
    room = make_room()
    room.command(0, 'activate', 'Ranger')
    link = next(i for i, a in enumerate(hero(room, 'Ranger').abilities) if a.name == 'Spirit Link')
    energy = hero(room, 'Ranger').current_energy
    at = hero(room, 'Mage').figure.position
    choice = room.command(0, 'cast_ability', 'Ranger', link, 1)
    assert not choice['can_skip']
    choice = room.command(0, 'cast_ability', 'Ranger', link, 1, picks=[(at.x, at.y)])
    assert choice['hero_name'] == 'Mage' and choice['can_skip'] and choice['picks'] == [(at.x, at.y)]
    assert hero(room, 'Ranger').current_energy == energy  # nothing spent until the last choice
    assert room.command(0, 'cast_ability', 'Ranger', link, 1, picks=[(at.x, at.y)], skip=True) is None
    assert hero(room, 'Ranger').current_energy < energy and hero(room, 'Mage').figure.position == at
    room.command(0, 'undo')
    to = choice['valid_choices'][-1]
    room.command(0, 'cast_ability', 'Ranger', link, 1, picks=[(at.x, at.y), (to['x'], to['y'])])
    assert hero(room, 'Mage').figure.position == Coords(to['x'], to['y'])


def test_preview_never_acts():
    room = make_room()
    room.command(0, 'activate', 'Mage')
    before = picture(room)
    assert room.command(0, 'move', 'Mage', preview=True)['valid_choices']
    refused(room.command, 0, 'activate', 'Warrior', preview=True)
    assert picture(room) == before


def test_undo_only_your_own_latest():
    room = make_room()
    room.command(0, 'activate', 'Mage')
    assert room.view(0, BOTH)['fight']['undo_available'] and not room.view(1, BOTH)['fight']['undo_available']
    room.command(1, 'activate', 'Mage 2')
    refused(room.command, 0, 'undo', says='other player has acted')
    room.command(1, 'undo')
    room.command(0, 'undo')
    assert not hero(room, 'Mage').activated and not hero(room, 'Mage 2').activated
    for seat in (0, 1):
        quiet(room.command, seat, 'end_turn')
    refused(room.command, 0, 'undo', says='Nothing to undo')  # no going back to an earlier round


def test_undo_placement():
    def positions(room):
        return {h.name: h.figure.position for h in room.session.heroes if h.on_board}
    room = make_room(place=False)
    assert not room.view(0, BOTH)['fight']['undo_available']
    refused(room.command, 0, 'undo', says='Nothing to undo')
    for seat in (0, 1, 0, 1):
        room.command(seat, 'place_hero', **room.view(seat, BOTH)['fight']['placement_zone'][0])
    before = positions(room)
    room.command(0, 'undo')  # the other player has placed one since: that one stays
    gone = PARTY[1]
    assert positions(room) == {name: at for name, at in before.items() if name != gone}
    assert room.view(0, BOTH)['fight']['placement_next_hero'] == gone
    room.command(0, 'undo')
    refused(room.command, 0, 'undo', says='Nothing to undo')
    assert room.view(1, BOTH)['fight']['undo_available']
    # The last hero placed starts the fight; that can be taken back too, until someone acts
    room = make_room()
    room.command(1, 'end_turn')
    room.command(0, 'undo')
    assert room.session.phase == 'placement' and not any(room.votes.values())
    assert room._next_to_place(0).name == PARTY[-1] and room._next_to_place(1) is None
    room.command(0, 'place_hero', **room.view(0, BOTH)['fight']['placement_zone'][-1])
    assert room.session.phase == 'hero_turn'
    play_round(room, random.Random(3))
    from api.replay import Replay
    replay = Replay(entries=room.session.game_log.entries)
    quiet(replay.seek, len(replay.actions))
    assert replay.diverged_at is None and snapshot_state(replay.session) == snapshot_state(room.session)


def test_votes():
    room = make_room()
    room.command(0, 'activate', 'Mage')
    room.command(0, 'end_turn')
    assert room.session.map.current_round == 1 and room.votes['end_turn'] == {0}
    room.command(0, 'end_turn')  # changed their mind
    assert not room.votes['end_turn']
    room.command(0, 'end_turn')
    room.command(1, 'activate', 'Mage 2')  # the other player carrying on doesn't cancel it
    assert room.votes['end_turn'] == {0}
    room.command(0, 'activate', 'Warrior')  # acting again does
    assert not room.votes['end_turn']
    for seat in (0, 1):
        room.command(seat, 'restart_round')
    assert not any(h.activated for h in room.session.heroes) and room.session.map.current_round == 1
    for seat in (0, 1):
        quiet(room.command, seat, 'end_turn')
    assert room.session.map.current_round == 2 and not room.votes['end_turn']
    refused(room.command, 0, 'end_fight', says='victory')


def test_updates():
    room = make_room()
    version = room.version
    room.command(0, 'activate', 'Mage')
    here = hero(room, 'Mage').figure.position
    square = next(c for c in room.command(0, 'move', 'Mage')['valid_choices'] if Coords(c['x'], c['y']) != here)
    room.command(0, 'move', 'Mage', picks=[(square['x'], square['y'])])
    updates = room.view(1, BOTH, version)['updates']
    assert [u['seat'] for u in updates] == [0, 0] and updates[1]['steps'][0]['kind'] == 'move'
    assert room.view(1, BOTH, room.version)['updates'] == [] == room.view(1, BOTH)['updates']


def test_save_and_replay():
    room = make_room()
    play_round(room, random.Random(1))
    from api.replay import Replay
    replay = Replay(entries=room.session.game_log.entries)
    quiet(replay.seek, len(replay.actions))
    assert replay.diverged_at is None
    with tempfile.TemporaryDirectory() as folder:
        store = SessionStore(folder)
        assert store.save('duo', room.code, room)
        loaded, resumed = quiet(store.load, 'duo', room.code)
    assert resumed and not loaded.restarted and loaded.seats == room.seats
    assert snapshot_state(loaded.session) == snapshot_state(room.session)
    assert [s.team for s in loaded.session.undo_stack[1:]] == [s.team for s in room.session.undo_stack[1:]]


def test_saves_from_when_parties_were_bigger():
    room = make_room()
    old = json.loads(json.dumps(dump_room(room)))
    for party in old['parties']:
        for key in ('heroes', 'items', 'names'):
            party[key].append(party[key][0])
    old['fight']['party'].append(['Priest', 'Priest'])
    loaded, resumed = quiet(load_room, old)
    assert not resumed and loaded.restarted and loaded.session is None and loaded.ready == [False, False]
    assert loaded.view(0, BOTH)['duo']['parties'] == [None, None] and loaded.seats == room.seats
    for seat in (0, 1):  # and they can go again
        loaded.set_party(seat, PARTY, [[] for _ in PARTY], True)
    assert loaded.session.phase == 'placement'


def play_round(room, rng):
    """Both players do random things, then end the turn."""
    for _ in range(60):
        seat = rng.randrange(2)
        h = rng.choice([h for h in room.session.heroes if h.team == seat])
        kind = rng.choice(['activate', 'move', 'attack'] + ['cast_ability'] * 2 * bool(h.abilities))
        args = {}
        if kind == 'cast_ability' and h.abilities:
            args = {'ability_index': rng.randrange(len(h.abilities)), 'energy': rng.randint(1, 3)}
        picks = []
        with contextlib.suppress(ValueError):
            while True:
                choice = quiet(room.command, seat, kind, h.name, picks=picks, **args)
                if choice is None:
                    break
                square = rng.choice(choice['valid_choices'])
                picks = choice['picks'] + [(square['x'], square['y'])]
        if room.session.phase == 'game_over':
            return
        if room.session.phase == 'victory':
            for voter in (0, 1):
                room.command(voter, 'end_fight')
            return
    for seat in (0, 1):
        quiet(room.command, seat, 'end_turn')


def check_big_boss(m):
    for boss in m.get_figures_by_type(FigureType.BOSS):
        squares = m.squares_of(boss)
        assert len(squares) == 4
        for square in m.squares:
            contents = m.get_square_contents(square)
            assert contents.count(boss) == (square in squares)
            solid = [f for f in contents if f.solid and not (boss in contents and f.name == 'ICEFALL')]
            assert len(solid) <= 1 or any(f.name == 'Frost Tomb' for f in contents), contents


def test_whole_fights():
    """Random play from start to finish: nothing crashes, and the board stays consistent."""
    cards, phases = set(), set()
    for seed in range(2):
        random.seed(seed)
        room = quiet(make_room, (PARTY, ['Shaman', 'Warlock', 'Arcanist', 'Ranger', 'Priest']))
        rng = random.Random(seed)
        for _ in range(12):
            if room.session.phase == 'game_over':
                break
            cards.add(room.session.map.encounter.next_card['name'])
            play_round(room, rng)
            check_big_boss(room.session.map)
            json.dumps(room.view(0, BOTH, 0))
        phases.add(room.session.phase)
    print(f"  played {sorted(cards)}, ended in {phases}")


# ------------------------------------------------------------------ Sa'el

def sael_of(room):
    return room.session.map.get_figures_by_type(FigureType.BOSS)[0]


def test_sael_numbers():
    room = make_room()
    m, boss = room.session.map, sael_of(room)
    assert (m.width, m.height) == (12, 12) and boss.size == 2 and boss.icon == 'sael_dragon'
    assert (boss.max_health, boss.physical_dmg, boss.elemental_dmg, boss.position) == (200, 5, 0, Coords(5, 5))
    track = m.encounter.blizzard_track
    assert len(set(track)) == len(track) == 24 and {c.x for c in track} == set(range(2, 10))
    # the corners are cut with a diagonal step
    assert not {Coords(x, y) for x in (2, 9) for y in (2, 9)} & set(track)
    steps = [(abs(a.x - b.x), abs(a.y - b.y)) for a, b in zip(track, track[1:] + track[:1])]
    assert steps.count((1, 1)) == 4 and max(max(s) for s in steps) == 1
    assert set(m.encounter.special_tiles['blizzard_path']['coords']) == set(track)
    assert m.encounter.tuning['blizzard_radius'] == 2
    sael_cards.sael_frozen_servants(m, boss)
    elementals = m.get_figures_by_name('Frost Elemental')
    assert [f.max_health for f in elementals] == [10, 10] and {f.position.x for f in elementals} == {0, 11}
    quiet(sael_cards.sael_frost_tomb, m, boss)
    assert [f.max_health for f in m.get_figures_by_name('Frost Tomb')] == [5, 5]
    quiet(sael_cards.sael_ice_collapse, m, boss)
    assert len(m.get_figures_by_name('Incoming Ice')) == 4
    quiet(sael_cards.sael_storm_shield, m, boss)
    assert boss.get_condition('Shielded') == 20
    # The one-player fight is as it was
    solo = GameSession()
    solo.start_simple('sael', PARTY)
    boss = solo.map.get_figures_by_type(FigureType.BOSS)[0]
    assert (solo.map.width, boss.size, boss.max_health, boss.physical_dmg, boss.position) == (11, 1, 100, 4, Coords(5, 5))
    refused(GameSession().start_simple, 'sael', PARTY * 2, says='At most 6')
    refused(GameSession().start_simple, 'sael', PARTY, mode='duo', says='needs 5')


class Attacks:
    """Record (target name, physical, elemental) of every attack on a map, without damage."""
    def __init__(self, m):
        self.made = []
        m.deal_damage = lambda source, target, physical_damage=0, elemental_damage=0, **_: (
            self.made.append((target.name, physical_damage, elemental_damage)) or 0)


def test_every_card():
    for card in sael_cards_of(make_room()):
        room = make_room()
        put(room, 'Warrior', 7, 6)
        m = room.session.map
        quiet(card['function'], m, sael_of(room))
        check_big_boss(m)
        quiet(m.execute_boss_turn)  # e.g. the ice falls


def sael_cards_of(room):
    return room.session.map.encounter.card_list


def test_tail_lash():
    for alone in (False, True):
        room = make_room()
        m, boss = room.session.map, sael_of(room)  # covers (5,5) to (6,6)
        put(room, 'Warrior', 7, 6)
        if not alone:
            put(room, 'Mage', 4, 4)
        hero(room, 'Warrior').figure.targeting_parameters[TargetingContext.TARGETING_PRIORITY] = 1
        hits = Attacks(m)
        quiet(sael_cards.sael_basic_action, m, boss)
        assert hits.made == [('Warrior', 5, 0), ('Warrior' if alone else 'Mage', 3, 0)], hits.made
        hits.made.clear()
        quiet(sael_cards.sael_avalanche_crush, m, boss)
        assert hits.made == [('Warrior', 5, 0)] * 5
        # Frost Breath has one, Whirlwind doesn't
        hits.made.clear()
        quiet(sael_cards.sael_frost_breath, m, boss)
        assert [h for h in hits.made if h[1]] == [('Warrior' if alone else 'Mage', 3, 0)], hits.made
        hits.made.clear()
        quiet(sael_cards.sael_whirlwind, m, boss)
        assert {h[0] for h in hits.made} >= {'Warrior'} and all(h[1:] == (5, 1) for h in hits.made), hits.made


def test_support_skills_reach_the_other_players_heroes():
    # (caster, skill, energy, what it does to the other player's Rogue)
    skills = [
        ('Paladin', 'Healing Light', 1, 'heal'), ('Ranger', 'Spirit Link', None, 'heal'),
        ('Priest', 'Healing Word', None, 'heal'), ('Priest', 'Healing Circle', 1, 'heal'),
        ('Priest', 'Renew', None, 'regen'), ('Shaman', 'Arc of Healing', None, 'heal'),
        ('Shaman', 'Stoneskin', None, 'defense'), ('Arcanist', 'Arcane Link', 1, 'energy'),
    ]
    for caster, skill, energy, effect in skills:
        room = make_room(([caster] + PARTY[1:3] + ['Mage', 'Mage'], ['Warrior', 'Warrior', 'Rogue'] + ['Warlock'] * 2), place=True)
        target = next(h for h in room.session.heroes if h.archetype['name'] == 'Rogue' and h.team == 1)
        put(room, caster, 3, 3)
        put(room, target.name, 4, 4)
        target.figure.current_health, target.current_energy = 1, 0
        defense = target.figure.physical_def
        index = next(i for i, a in enumerate(hero(room, caster).abilities) if a.name == skill)
        room.command(0, 'activate', caster)
        ask = lambda picks, skip=False: room.command(0, 'cast_ability', caster, ability_index=index, energy=energy, picks=picks, skip=skip)
        choice = ask([])
        if choice:
            assert (4, 4) in {(c['x'], c['y']) for c in choice['valid_choices']}, skill
            choice = ask([(4, 4)])
        if skill == 'Spirit Link':
            assert ask([(4, 4), (4, 5)]) is None
            assert target.figure.position == Coords(4, 5)
        else:
            assert choice is None, skill
        assert {'heal': target.figure.current_health > 1, 'regen': target.figure.get_condition(Condition.REGEN),
                'defense': target.figure.physical_def == defense - 1, 'energy': target.current_energy == 1}[effect], skill


def test_big_boss_reach_and_movement():
    room = make_room()
    m, boss = room.session.map, sael_of(room)
    put(room, 'Warrior', 7, 6)
    put(room, 'Mage', 6, 10)
    room.command(0, 'activate', 'Warrior')
    choice = room.command(0, 'attack', 'Warrior')
    assert len(choice['valid_choices']) == 4  # any of her squares
    room.command(0, 'activate', 'Mage')
    assert room.command(0, 'attack', 'Mage')['valid_choices']  # range 4 to her nearest square, 5 to her position
    free = room.command(0, 'move', 'Warrior')['valid_choices']
    assert not {(c['x'], c['y']) for c in free} & {(5, 5), (6, 5), (5, 6), (6, 6)}
    # She walks up to a hero, all of her fitting, and can't get through a gap one square wide
    mage = hero(room, 'Mage').figure
    for f in m.get_figures_by_type(FigureType.HERO):
        if f.name not in ('Warrior', 'Mage'):
            m.remove_figure(f)
    put(room, 'Warrior', 0, 0)
    quiet(make_enemy_move, m, boss, mage)
    assert reach(m, boss, mage) == 1
    check_big_boss(m)
    from figure import Figure
    for x in range(12):
        if x != 4:
            for f in list(m.get_square_contents(Coords(x, 2))):
                m.remove_figure(f)
            m.add_figure(Figure('Wall', FigureType.OBSTACLE), Coords(x, 2))
    boss.impassible_types.append(FigureType.OBSTACLE)  # she walks over ice, but a wall is a good test
    path = quiet(make_enemy_move, m, boss, hero(room, 'Warrior').figure, move_range=50)
    assert boss.position.y == 3 and path, boss.position  # as close as she can get
    check_big_boss(m)


def test_boss_walks_over_ice():
    from figure import Figure
    room = make_room()
    m, boss = room.session.map, sael_of(room)
    warrior = hero(room, 'Warrior').figure
    put(room, 'Warrior', 6, 2)
    for f in m.get_figures_by_type(FigureType.HERO):
        if f is not warrior:
            m.remove_figure(f)
    for square in m.squares:  # everywhere but under the two of them
        if not any(f.solid for f in m.get_square_contents(square)):
            m.add_figure(Figure('ICEFALL', FigureType.OBSTACLE), square)
    ice = len(m.get_figures_by_name('ICEFALL'))
    hits = Attacks(m)
    quiet(sael_cards.sael_basic_action, m, boss)
    assert reach(m, boss, warrior) == 1 and hits.made[0] == ('Warrior', 5, 0)
    assert len(m.get_figures_by_name('ICEFALL')) == ice  # she doesn't break it
    check_big_boss(m)
    room.command(0, 'activate', 'Warrior')
    assert (6, 3) in {(c['x'], c['y']) for c in room.command(0, 'attack', 'Warrior')['valid_choices']}  # still hittable
    # Heroes still can't cross it, and nor can Sa'el in the regular fight
    assert {(c['x'], c['y']) for c in room.command(0, 'move', 'Warrior')['valid_choices']} <= {(6, 2)}
    solo = GameSession()
    solo.start_simple('sael', PARTY)
    assert FigureType.OBSTACLE in solo.map.get_figures_by_type(FigureType.BOSS)[0].impassible_types


def test_melee_on_the_first_turn():
    """From the front row, a hero with Move 3 can walk up to Sa'el and hit her."""
    room = make_room()
    assert {y for _, y in room.session.map.encounter.get_deployment_zone()} == {0, 1}
    put(room, 'Warrior', 6, 1)
    room.command(0, 'activate', 'Warrior')
    room.command(0, 'move', 'Warrior', picks=[(6, 4)])
    assert hero(room, 'Warrior').figure.position == Coords(6, 4)
    assert room.command(0, 'attack', 'Warrior')['valid_choices']


def test_hero_names():
    room = DuoRoom()
    room.join(), room.join()
    items = [[] for _ in PARTY]
    names = ['', 'Blizzard', '  Heal\n bot  ', 'x' * 50, 'Healbot']
    room.set_party(0, PARTY, items, True, names)
    refused(room.set_party, 1, PARTY, items, True, ['Bob'], says='Pick 5 heroes')
    room.set_party(1, PARTY, items, True, ['Healbot', '', '', '', 'WARRIOR'])
    mine, theirs = ([h.name for h in room.session.heroes if h.team == seat] for seat in (0, 1))
    assert mine == ['Warrior', 'Blizzard', 'Heal bot', 'x' * 16, 'Healbot'], mine
    assert theirs == ['Healbot 2', 'Paladin', 'Rogue', 'Ranger', 'WARRIOR 2'], theirs
    zone = iter(room.session.map.encounter.get_deployment_zone())
    for seat in [0, 1] * 5:
        x, y = next(zone)
        room.command(seat, 'place_hero', x=x, y=y)
    assert len(room.session.map.get_figures_by_name('Blizzard')) == 1  # the real one, not the hero
    room.command(1, 'activate', 'Healbot 2')
    refused(room.command, 1, 'activate', 'Healbot')
    figure = next(f for row in room.view(0, BOTH)['fight']['map']['cells'] for c in row for f in c['figures'] if f['name'] == 'Healbot')
    assert figure['archetype'] == 'Mage'
    for _ in range(2):  # and they survive a save
        saved, resumed = load_room(json.loads(json.dumps(dump_room(room))))
        assert resumed and [h.name for h in saved.session.heroes] == [h.name for h in room.session.heroes]
        for seat in (0, 1):
            room.command(seat, 'end_turn')
    pets = DuoRoom()
    pets.join(), pets.join()
    pets.set_party(0, ['Warlock'] + PARTY[1:], items, True)
    refused(pets.set_party, 1, PARTY, items, True, ['Voidwalker'] + [''] * 4, says="pet's name")


def test_frost_breath_reaches_the_edge():
    room = make_room()
    m, boss = room.session.map, sael_of(room)
    put(room, 'Warrior', 7, 6)
    put(room, 'Mage', 11, 7)
    put(room, 'Rogue', 0, 6)
    hits = Attacks(m)
    quiet(sael_cards.sael_frost_breath, m, boss)
    breath = {name for name, _, elemental in hits.made if elemental == 3}
    assert {'Warrior', 'Mage'} <= breath and 'Rogue' not in breath
    assert hits.made[-1] == ('Warrior', 3, 0)  # the tail lash; nobody else is near


def test_knock_back_from_a_big_boss():
    room = make_room()
    m, boss = room.session.map, sael_of(room)
    put(room, 'Warrior', 7, 6)
    warrior = hero(room, 'Warrior').figure
    m.knock_back(warrior, m.nearest_square_of(boss, warrior.position), 2)
    assert warrior.position == Coords(9, 6)


def test_big_figure_serialized():
    room = make_room()
    state = serialize_session(room.session)
    cells = [(c['x'], c['y']) for row in state['map']['cells'] for c in row for f in c['figures'] if f['type'] == 'boss']
    assert sorted(cells) == [(5, 5), (5, 6), (6, 5), (6, 6)]
    assert {f['team'] for row in state['map']['cells'] for c in row for f in c['figures'] if f['type'] == 'hero'} == {0, 1}


# ------------------------------------------------------------------ routes

def status(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except HTTPException as e:
        return e.status_code
    return 200


def test_routes():
    first = server.duo_create(player=None)
    code = first['duo']['code']
    second = server.duo_join(server.DuoJoinRequest(code=code), player=None)
    assert (first['duo']['seat'], second['duo']['seat']) == (0, 1)
    assert first['token'] not in json.dumps(second)  # nobody sees the other's token
    assert status(server.duo_join, server.DuoJoinRequest(code=code), player=None) == 409  # full
    back = server.duo_join(server.DuoJoinRequest(code=code, token=first['token']), player=None)
    assert back['duo']['seat'] == 0
    assert status(server.duo_join, server.DuoJoinRequest(code='nope'), player=None) == 404

    def ask(who, cls=server.DuoSeatRequest, **kwargs):
        return cls(code=code, token=who['token'], **kwargs)
    assert status(server.duo_state, server.DuoSeatRequest(code=code, token='x')) == 403
    party = {'heroes': PARTY, 'items': [[] for _ in PARTY], 'ready': True}
    assert status(server.duo_party, ask(first, server.DuoPartyRequest, **{**party, 'heroes': PARTY[:4]})) == 400
    assert server.duo_party(ask(first, server.DuoPartyRequest, **party))['fight'] is None
    bad = {**party, 'heroes': ['Nobody'] * 5}
    assert status(server.duo_party, ask(second, server.DuoPartyRequest, **bad)) == 400
    fight = server.duo_party(ask(second, server.DuoPartyRequest, **party))['fight']
    assert fight['phase'] == 'placement'
    res = server.duo_action(ask(second, server.DuoActionRequest, type='place_hero', since=0, **fight['placement_zone'][0]))
    assert res['fight']['placement_next_hero'] == 'Paladin 2' and res['choice'] is None
    assert status(server.duo_action, ask(second, server.DuoActionRequest, type='end_turn')) == 400
    # The other player left: their seat can be given to someone else
    assert server.duo_free_seat(ask(first))['duo']['taken'] == [True, False]
    assert status(server.duo_state, ask(second)) == 403
    third = server.duo_join(server.DuoJoinRequest(code=code), player=None)
    assert third['duo']['seat'] == 1 and third['fight']['placement_next_hero'] == 'Paladin 2'


def test_live_updates():
    async def run():
        room, listeners = DuoRoom(), Listeners()
        room.join(), room.join()
        streams = [listeners.stream(room.code, token, keepalive=0.01) for token in room.seats]
        assert await anext(streams[0]) == 'data: changed\n\n'
        assert listeners.online(room) == [True, False]
        assert await anext(streams[1]) == 'data: changed\n\n' == await anext(streams[0])
        assert listeners.online(room) == BOTH
        assert (await anext(streams[0])).startswith(':')
        await streams[1].aclose()
        assert listeners.online(room) == [True, False]
        assert await anext(streams[0]) == 'data: changed\n\n'
        listeners.close()
        async for _ in streams[0]:
            pass  # ends by itself
        assert listeners.online(room) == [False, False]
    asyncio.run(run())


if __name__ == '__main__':
    for name, test in list(globals().items()):
        if name.startswith('test_') and callable(test):
            print(name)
            test()
    print('All two-player tests passed')
