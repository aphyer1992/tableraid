#!/usr/bin/env python3
"""
Tests for the playtest classes from new_characters.txt: Shaman, Warlock (+ Voidwalker), Arcanist.

Run with:  python test_new_heroes.py
"""

import sys
import os
from unittest.mock import patch
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from api.game_session import GameSession
import combat_trace
from coords import Coords
from api.serializers import serialize_session, TraceStepRecorder
from figure import Figure, FigureType
from game_events import GameEvent


def make_session(heroes, encounter='sael'):
    s = GameSession()
    s.log_dir = 'off'
    s.start_simple(encounter, heroes)
    zone = iter(list(s.placement_zone))
    while s.placement_queue:
        c = next(zone)
        s.action_place_hero(c.x, c.y)
    return s


def boss(s):
    return s.map.get_figures_by_type(FigureType.BOSS)[0]


def empty_square_near(s, target_pos, dist, exclude=()):
    for sq in s.map.squares:
        if sq in exclude or s.map.distance_between(sq, target_pos) > dist or sq == target_pos:
            continue
        if not [f for f in s.map.get_square_contents(sq) if f.figure_type != FigureType.MARKER]:
            return sq
    raise AssertionError('no empty square')


def move_next_to(s, figure, target_pos, dist=1):
    s.map.move_figure(figure, empty_square_near(s, target_pos, dist))


def cast(s, hero_name, ability_name, x=None):
    hero = s._get_hero(hero_name)
    idx = [a.name for a in hero.abilities].index(ability_name)
    s.action_cast_ability(hero_name, idx, x)


def pick(s, figure_or_coords):
    pos = getattr(figure_or_coords, 'position', figure_or_coords)
    s.action_select(pos.x, pos.y)


def never_blocks(*figures):
    for f in figures:
        f.physical_def = 7
        f.elemental_def = 7


# ---------------------------------------------------------------------------

def test_selectable():
    names = GameSession().get_hero_archetypes()
    for n in ('Shaman', 'Warlock', 'Arcanist'):
        assert n in names
    assert 'Voidwalker' not in names
    print("✓ test_selectable")


def test_voidwalker_comes_with_warlock():
    s = GameSession()
    s.log_dir = 'off'
    s.start_simple('sael', ['Warlock', 'Shaman'])
    assert [h.name for h in s.heroes] == ['Warlock', 'Voidwalker', 'Shaman']
    assert len(s.placement_queue) == 3
    s2 = GameSession(); s2.log_dir = 'off'
    s2.start_simple('sael', ['Warlock', 'Warlock'])
    assert [h.name for h in s2.heroes] == ['Warlock', "Warlock's Voidwalker", 'Warlock 2', "Warlock 2's Voidwalker"]
    print("✓ test_voidwalker_comes_with_warlock")


def test_voidwalker_acts_with_warlock():
    s = make_session(['Warlock', 'Shaman'])
    vw = s._get_hero('Voidwalker')
    try:
        s.action_activate_hero('Voidwalker')
        assert False, 'pet should not activate on its own'
    except ValueError:
        pass
    s.action_activate_hero('Warlock')
    assert vw.activated and vw.move_available and vw.attack_available
    assert s.map.heroes_activated == 1  # the pet doesn't make the next hero dearer
    assert s._get_hero('Shaman').activation_cost() == 1
    serialize_session(s)
    print("✓ test_voidwalker_acts_with_warlock")


def test_voidwalker_death_and_resummon():
    s = make_session(['Warlock', 'Shaman'])
    wl, vw = s._get_hero('Warlock'), s._get_hero('Voidwalker')
    vw.figure.lose_health(10)
    assert vw.figure not in s.map.figures
    assert s.phase == 'hero_turn'  # the fight goes on
    s.action_activate_hero('Warlock')  # first activation: free
    summon = wl.abilities[2]
    wl.current_energy = 4
    assert not summon.is_castable()
    wl.current_energy = 5
    assert summon.is_castable()
    cast(s, 'Warlock', 'Summon Voidwalker')
    choice = s.controller.pending_interaction['valid_choices'][0]
    s.action_select(choice['x'], choice['y'])
    assert vw.figure in s.map.figures
    assert vw.figure.current_health == vw.figure.max_health == 4
    assert s.map.distance_between(vw.figure.position, wl.figure.position) == 1
    assert wl.current_energy == 0
    assert not summon.is_castable()
    # and it comes back activated with the Warlock from now on
    s.map.begin_hero_turn()
    s.action_activate_hero('Warlock')
    assert vw.activated
    print("✓ test_voidwalker_death_and_resummon")


def test_pet_alone_loses():
    s = make_session(['Warlock'])
    s._get_hero('Warlock').figure.lose_health(10)
    assert s.phase == 'game_over' and not s.victory
    print("✓ test_pet_alone_loses")


def test_drain_life():
    s = make_session(['Warlock'])
    wl, b = s._get_hero('Warlock'), boss(s)
    never_blocks(b)
    move_next_to(s, wl.figure, b.position, 4)
    wl.figure.current_health = 1
    s.action_activate_hero('Warlock')
    hp = b.current_health
    cast(s, 'Warlock', 'Drain Life', 2)
    pick(s, b)
    assert hp - b.current_health == 4  # 2 + X
    assert wl.figure.current_health == 5  # healed 4, capped at max 5
    assert wl.current_energy == 3 and not wl.attack_available and not wl.move_available

    s = make_session(['Warlock'])  # no Drain Life once the Move is spent
    wl = s._get_hero('Warlock')
    s.action_activate_hero('Warlock')
    assert wl.abilities[0].is_castable()
    wl.move_available = False
    assert 'Move' in wl.abilities[0].cast_blocker()
    print("✓ test_drain_life")


def test_life_tap():
    s = make_session(['Warlock'])
    wl = s._get_hero('Warlock')
    s.action_activate_hero('Warlock')
    wl.current_energy = 1
    cast(s, 'Warlock', 'Life Tap')
    assert wl.figure.current_health == 3 and wl.current_energy == 3
    s.map.begin_hero_turn()
    s.action_activate_hero('Warlock')
    wl.figure.current_health = 2
    assert not wl.abilities[1].is_castable()
    print("✓ test_life_tap")


def test_arcane_blast_stacks():
    # How stacks behave, not the damage and cost numbers, which are still being balanced
    s = make_session(['Arcanist'])
    ar, b = s._get_hero('Arcanist'), boss(s)
    never_blocks(b)
    move_next_to(s, ar.figure, b.position, 4)
    blast = ar.abilities[2]
    s.action_activate_hero('Arcanist')
    first_cost = blast.effective_cost()
    hp = b.current_health
    cast(s, 'Arcanist', 'Arcane Blast'); pick(s, b)
    first_damage = hp - b.current_health
    assert first_damage > 0
    assert ar.figure.get_effect('uncontrolled_power') == 1
    second_cost = blast.effective_cost()
    assert second_cost > first_cost
    assert serialize_session(s)['heroes'][0]['abilities'][2]['effective_cost'] == second_cost

    s.map.begin_hero_turn()
    ar.current_energy = 5
    s.action_activate_hero('Arcanist')
    hp = b.current_health
    cast(s, 'Arcanist', 'Arcane Blast'); pick(s, b)
    assert hp - b.current_health > first_damage
    assert ar.current_energy == 5 - second_cost and blast.effective_cost() > second_cost
    # cancelling the target pick doesn't add a stack
    s.map.begin_hero_turn()
    s.action_activate_hero('Arcanist')
    ar.current_energy = 5
    cast(s, 'Arcanist', 'Arcane Blast'); s.action_cancel()
    ar = s._get_hero('Arcanist')  # cancelling restores a snapshot: fresh objects
    b = s.map.get_figures_by_type(FigureType.BOSS)[0]
    blast = next(a for a in ar.abilities if a.name == 'Arcane Blast')
    assert ar.figure.get_effect('uncontrolled_power') == 2 and ar.current_energy == 5
    # a basic attack clears the stacks
    s.action_basic_attack('Arcanist'); pick(s, b)
    assert ar.figure.get_effect('uncontrolled_power', 0) == 0
    assert blast.effective_cost() == first_cost
    print("✓ test_arcane_blast_stacks")


def test_evocation_and_arcane_link():
    s = make_session(['Arcanist', 'Mage'])
    ar, mage = s._get_hero('Arcanist'), s._get_hero('Mage')
    move_next_to(s, mage.figure, ar.figure.position, 3)
    s.action_activate_hero('Arcanist')
    ar.current_energy = 2
    cast(s, 'Arcanist', 'Evocation')
    assert ar.current_energy == 3 and not ar.move_available
    mage.current_energy = 1
    cast(s, 'Arcanist', 'Arcane Link', 2)
    choices = s.controller.pending_interaction['valid_choices']
    assert {'x': ar.figure.position.x, 'y': ar.figure.position.y} not in choices  # not yourself
    pick(s, mage.figure)
    assert mage.current_energy == 3 and ar.current_energy == 1
    print("✓ test_evocation_and_arcane_link")


def test_stoneskin_stacks_with_bastion():
    s = make_session(['Shaman', 'Warrior'])
    sh, wa = s._get_hero('Shaman'), s._get_hero('Warrior')
    move_next_to(s, wa.figure, sh.figure.position, 3)
    s.action_activate_hero('Shaman')
    cast(s, 'Shaman', 'Stoneskin'); pick(s, wa.figure)
    assert (wa.figure.physical_def, wa.figure.elemental_def) == (2, 4)
    s.action_activate_hero('Warrior')
    cast(s, 'Warrior', 'Bastion')
    assert (wa.figure.physical_def, wa.figure.elemental_def) == (1, 3)
    # 1+ counts, and shows, as 2+: a roll of 1 always fails
    shown = next(h for h in serialize_session(s)['heroes'] if h['name'] == 'Warrior')
    assert (shown['stats']['physical_def'], shown['stats']['elemental_def']) == (2, 3)
    for roll, damage in ((1, 2), (2, 0)):
        with patch('figure.random.randint', return_value=roll):
            assert wa.figure.take_damage(2, 0, reduce_health=False) == damage
    s.map.events.trigger(GameEvent.HERO_TURN_START)
    assert (wa.figure.physical_def, wa.figure.elemental_def) == (3, 5)
    print("✓ test_stoneskin_stacks_with_bastion")


def test_shaman_range():
    """All three abilities reach 5 squares and no further."""
    for skill in ('Arc of Lightning', 'Arc of Healing', 'Stoneskin'):
        for dist in (5, 6):
            s = make_session(['Shaman', 'Warrior'])
            sh, wa, b = s._get_hero('Shaman'), s._get_hero('Warrior'), boss(s)
            target = b if skill == 'Arc of Lightning' else wa.figure
            s.map.move_figure(sh.figure, square_at(s, target, dist))
            s.action_activate_hero('Shaman')
            cast(s, 'Shaman', skill)
            pending = s.controller.pending_interaction
            offered = {(c['x'], c['y']) for c in pending['valid_choices']} if pending else set()
            squares = {(c.x, c.y) for c in s.map.squares_of(target)}
            assert bool(offered & squares) == (dist == 5), (skill, dist)
    print("✓ test_shaman_range")


def test_arc_of_lightning_chains():
    s = make_session(['Shaman'])
    sh, b = s._get_hero('Shaman'), boss(s)
    imp = Figure('Imp', FigureType.MINION, health=10, physical_def=7, elemental_def=7, move=0)
    s.map.add_figure(imp, empty_square_near(s, b.position, 1))
    never_blocks(b)
    move_next_to(s, sh.figure, b.position, 4)
    s.action_activate_hero('Shaman')
    hp = b.current_health
    cast(s, 'Shaman', 'Arc of Lightning'); pick(s, b)
    assert hp - b.current_health == 4
    assert imp.current_health == 8
    assert not sh.attack_available
    print("✓ test_arc_of_lightning_chains")


def test_arc_of_healing_bounces():
    s = make_session(['Shaman', 'Warrior', 'Mage'])
    sh, wa, mg = (s._get_hero(n) for n in ('Shaman', 'Warrior', 'Mage'))
    move_next_to(s, wa.figure, sh.figure.position, 3)
    s.map.move_figure(mg.figure, empty_square_near(s, wa.figure.position, 1))
    wa.figure.current_health = 1
    mg.figure.current_health = 1
    s.action_activate_hero('Shaman')
    cast(s, 'Shaman', 'Arc of Healing'); pick(s, wa.figure)
    assert wa.figure.current_health == 5
    assert mg.figure.current_health == 3
    assert sh.current_energy == 3 and not sh.move_available
    print("✓ test_arc_of_healing_bounces")


def square_at(s, target, dist):
    """An empty square exactly `dist` from the nearest square of a figure."""
    return next(sq for sq in s.map.squares if s.map.distance_to_figure(sq, target) == dist
                and not [f for f in s.map.get_square_contents(sq) if f.figure_type != FigureType.MARKER])


def traced_pick(s, figure):
    recorder = TraceStepRecorder(s)
    with combat_trace.recording(recorder):
        pick(s, figure)
    return recorder.steps


def xy(coords):
    return {'x': coords.x, 'y': coords.y}


def test_arc_of_lightning_jump_range_and_origin():
    for dist, dies in ((2, False), (2, True), (3, False)):
        s = make_session(['Shaman'])
        sh, b = s._get_hero('Shaman'), boss(s)
        first = Figure('First', FigureType.MINION, health=1 if dies else 10, physical_def=7, elemental_def=7)
        second = Figure('Second', FigureType.MINION, health=10, physical_def=7, elemental_def=7)
        s.map.add_figure(first, square_at(s, b, 5))
        s.map.add_figure(second, next(sq for sq in s.map.squares if s.map.distance_between(sq, first.position) == dist
                                      and s.map.distance_to_figure(sq, b) > 2 and not s.map.get_square_contents(sq)))
        move_next_to(s, sh.figure, first.position, 4)
        first_pos = first.position
        s.action_activate_hero('Shaman')
        cast(s, 'Shaman', 'Arc of Lightning')
        attacks = [st for st in traced_pick(s, first) if st['kind'] == 'attack']
        assert attacks[0]['source']['position'] == xy(sh.figure.position)
        assert second.current_health == (8 if dist == 2 else 10)
        assert len(attacks) == (2 if dist == 2 else 1)
        if dist == 2:  # drawn from the first target, even one the hit killed
            assert attacks[1]['source']['position'] == xy(first_pos)
            assert attacks[1]['target']['position'] == xy(second.position)
    print("✓ test_arc_of_lightning_jump_range_and_origin")


def test_arc_of_healing_jump_range_and_origin():
    for dist in (2, 3):
        s = make_session(['Shaman', 'Warrior', 'Mage'])
        sh, wa, mg = (s._get_hero(n) for n in ('Shaman', 'Warrior', 'Mage'))
        move_next_to(s, wa.figure, sh.figure.position, 3)
        s.map.move_figure(mg.figure, square_at(s, wa.figure, dist))
        wa.figure.current_health = mg.figure.current_health = 1
        s.action_activate_hero('Shaman')
        cast(s, 'Shaman', 'Arc of Healing')
        heals = [st for st in traced_pick(s, wa.figure) if st['kind'] == 'heal']
        assert heals[0]['source']['position'] == xy(sh.figure.position)
        assert mg.figure.current_health == (3 if dist == 2 else 1)
        assert [h['source']['position'] for h in heals[1:]] == ([xy(wa.figure.position)] if dist == 2 else [])
    print("✓ test_arc_of_healing_jump_range_and_origin")


def test_arc_of_lightning_hits_three():
    s = make_session(['Shaman'])
    sh, b = s._get_hero('Shaman'), boss(s)
    # A row of four, 2 apart: each jump only reaches the next one along
    row = next([Coords(x + 2 * i, y) for i in range(4)] for y in range(s.map.height) for x in range(s.map.width - 6)
               if all(s.map.distance_to_figure(Coords(x + 2 * i, y), b) > 2
                      and not s.map.get_square_contents(Coords(x + 2 * i, y)) for i in range(4)))
    imps = [Figure(f'Imp {i}', FigureType.MINION, health=10, physical_def=7, elemental_def=7) for i in range(4)]
    for imp, square in zip(imps, row):
        s.map.add_figure(imp, square)
    move_next_to(s, sh.figure, row[0], 4)
    s.action_activate_hero('Shaman')
    cast(s, 'Shaman', 'Arc of Lightning')
    attacks = [st for st in traced_pick(s, imps[0]) if st['kind'] == 'attack']
    assert [i.current_health for i in imps] == [6, 8, 9, 10]
    assert [a['source']['position'] for a in attacks] == [xy(sh.figure.position), xy(row[0]), xy(row[1])]
    print("✓ test_arc_of_lightning_hits_three")


def test_arc_of_healing_prefers_lowest_percent():
    for _ in range(5):  # never random
        s = make_session(['Shaman', 'Warrior', 'Mage', 'Priest', 'Rogue'])
        sh, wa, mg, pr, ro = (s._get_hero(n).figure for n in ('Shaman', 'Warrior', 'Mage', 'Priest', 'Rogue'))
        for f in (mg, pr, ro):
            s.map.move_figure(f, empty_square_near(s, wa.position, 1))
        for f, health, most in ((wa, 1, 10), (mg, 4, 20), (pr, 3, 10), (ro, 2, 5)):  # Mage: most HP, lowest %
            f.current_health, f.max_health = health, most
        move_next_to(s, sh, wa.position, 4)
        s.action_activate_hero('Shaman')
        cast(s, 'Shaman', 'Arc of Healing'); pick(s, wa)
        assert [f.current_health for f in (wa, mg, pr, ro)] == [5, 6, 4, 2]
    print("✓ test_arc_of_healing_prefers_lowest_percent")


def test_undo_restores_pet_link():
    s = make_session(['Warlock'])
    s.action_activate_hero('Warlock')
    s.action_undo()
    wl, vw = s._get_hero('Warlock'), s._get_hero('Voidwalker')
    assert vw.owner is wl and wl.pets == [vw]
    assert not vw.activated
    s.action_activate_hero('Warlock')
    assert vw.activated
    print("✓ test_undo_restores_pet_link")


if __name__ == '__main__':
    test_selectable()
    test_voidwalker_comes_with_warlock()
    test_voidwalker_acts_with_warlock()
    test_voidwalker_death_and_resummon()
    test_pet_alone_loses()
    test_drain_life()
    test_life_tap()
    test_arcane_blast_stacks()
    test_evocation_and_arcane_link()
    test_stoneskin_stacks_with_bastion()
    test_shaman_range()
    test_arc_of_lightning_chains()
    test_arc_of_healing_bounces()
    test_arc_of_lightning_jump_range_and_origin()
    test_arc_of_healing_jump_range_and_origin()
    test_arc_of_lightning_hits_three()
    test_arc_of_healing_prefers_lowest_percent()
    test_undo_restores_pet_link()
    print("\nAll new-hero tests passed.")
