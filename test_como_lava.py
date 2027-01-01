#!/usr/bin/env python3
"""
Comorragh's lava: a hero standing on lava when the heroes' turn ends takes 3 Elemental
damage (one hit, so Hellfire counts it), and a square never holds more than one lava.

Run with:  python test_como_lava.py
"""

from test_duo import BOTH, PARTY, quiet  # first: it turns logs and saves off

from api.duo import DuoRoom
from coords import Coords
from figure import Figure, FigureType
from game_conditions import Condition
from game_events import GameEvent
import encounters.card_effects_como as cards
from test_boss_cards import started_session, forced_rolls, hero_fig

LAVA_SQUARE = Coords(2, 2)  # one of Comorragh's starting lava tiles


def _setup():
    s = started_session('como', ['Warrior', 'Paladin'], [LAVA_SQUARE, Coords(4, 0)])
    return s, hero_fig(s, 'Warrior'), hero_fig(s, 'Paladin')


def _end_turn_and_catch(s, watched):
    """End the turn; return each watched hero's (HP, Burn) as the enemy turn starts,
    before the boss can do anything."""
    seen = {}
    s.map.events.register(GameEvent.BOSS_TURN_START, lambda **_: seen.update(
        {f.name: (f.current_health, f.get_condition(Condition.BURN)) for f in watched}))
    with forced_rolls(1):  # every defense die fails
        s.action_end_turn()
    return seen


def test_end_turn_on_lava_burns_and_sets_off_hellfire():
    s, warrior, paladin = _setup()
    assert cards.lava_at(s.map, warrior.position) is not None
    w_hp, p_hp = warrior.current_health, paladin.current_health
    seen = _end_turn_and_catch(s, [warrior, paladin])
    assert seen[warrior.name] == (w_hp - 3, 3), seen  # 3 Elemental, and Hellfire's Burning 3
    assert seen[paladin.name] == (p_hp, None), seen   # not on lava: nothing
    print("✓ test_end_turn_on_lava_burns_and_sets_off_hellfire")


def test_blocked_lava_still_sets_off_hellfire():
    s, warrior, _ = _setup()
    hp = warrior.current_health
    with forced_rolls(6):  # every die blocked
        cards.como_lava_end_of_hero_turn(s.map)
    assert warrior.current_health == hp and warrior.get_condition(Condition.BURN) == 3
    print("✓ test_blocked_lava_still_sets_off_hellfire")


def test_walking_off_lava_avoids_it():
    s, warrior, _ = _setup()
    s.map.move_figure(warrior, Coords(3, 3))
    hp = warrior.current_health
    seen = _end_turn_and_catch(s, [warrior])
    assert seen[warrior.name] == (hp, None), seen
    print("✓ test_walking_off_lava_avoids_it")


def test_still_burns_after_restart_round():
    s, warrior, _ = _setup()
    s.action_restart_round()
    warrior = hero_fig(s, 'Warrior')  # a fresh copy, back where the round started
    s.map.move_figure(warrior, LAVA_SQUARE)
    hp = warrior.current_health
    seen = _end_turn_and_catch(s, [warrior])
    assert seen[warrior.name] == (hp - 3, 3), seen  # once: no second listener left behind
    print("✓ test_still_burns_after_restart_round")


def test_lava_is_in_the_tooltips():
    s, warrior, _ = _setup()
    lava = cards.lava_at(s.map, LAVA_SQUARE)
    notes = ' '.join(s.map.encounter.get_figure_notes(lava))
    assert '3 Elemental' in notes and 'turn ends' in notes and '1 Elemental' in notes, notes
    rules = {c['name']: c['text'] for section in s.map.encounter.get_card_reference() for c in section['cards']}
    assert rules['Lava'] == cards.LAVA_TEXT
    print("✓ test_lava_is_in_the_tooltips")


def test_meteor_on_lava_leaves_one_lava():
    s, warrior, _ = _setup()
    m = s.map
    for square in (LAVA_SQUARE, Coords(7, 7)):  # one with lava already, one without
        m.add_figure(Figure("Incoming Meteor", FigureType.MARKER), square, on_occupied='colocate')
    with forced_rolls(6):
        quiet(cards.como_meteor_falls_listener, m, m.encounter)
    for square in (LAVA_SQUARE, Coords(7, 7)):
        lavas = [f for f in m.get_square_contents(square) if f.is_called('LAVA')]
        assert len(lavas) == 1, (square, lavas)
    # Two meteors on the same square in one turn don't double it either
    for _ in range(2):
        m.add_figure(Figure("Incoming Meteor", FigureType.MARKER), Coords(8, 6), on_occupied='colocate')
    quiet(cards.como_meteor_falls_listener, m, m.encounter)
    assert len([f for f in m.get_square_contents(Coords(8, 6)) if f.is_called('LAVA')]) == 1
    print("✓ test_meteor_on_lava_leaves_one_lava")


def test_two_players_end_turn_on_lava():
    room = DuoRoom()
    room.join(), room.join()
    room.set_encounter('como')
    for seat in (0, 1):
        room.set_party(seat, list(PARTY), [[] for _ in PARTY], True)
    while room.session.phase == 'placement':
        for seat in (0, 1):
            zone = room.view(seat, BOTH)['fight']['placement_zone']
            if zone:
                room.command(seat, 'place_hero', **zone[0])
    s = room.session
    hero = s.heroes[0].figure
    cards.add_lava(s.map, hero.position)
    hp = s.heroes[0].figure.current_health
    seen = {}
    s.map.events.register(GameEvent.BOSS_TURN_START, lambda **_: seen.update(
        hp=hero.current_health, burn=hero.get_condition(Condition.BURN)))
    with forced_rolls(1):
        for seat in (0, 1):
            quiet(room.command, seat, 'end_turn')
    assert seen == {'hp': hp - 3, 'burn': 3}, seen
    print("✓ test_two_players_end_turn_on_lava")


if __name__ == "__main__":
    test_end_turn_on_lava_burns_and_sets_off_hellfire()
    test_blocked_lava_still_sets_off_hellfire()
    test_walking_off_lava_avoids_it()
    test_still_burns_after_restart_round()
    test_lava_is_in_the_tooltips()
    test_meteor_on_lava_leaves_one_lava()
    test_two_players_end_turn_on_lava()
    print("\n🎉 All Comorragh lava tests passed!")
