#!/usr/bin/env python3
"""
Tests for the Comorragh loot items (items/como_items.py).

Run with:  python test_como_items.py
"""

import sys
import os
import random
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from api.game_session import GameSession
from api.campaign_session import BOSS_LOOT_TABLES
from api.serializers import serialize_session
from coords import Coords
from figure import FigureType
from game_conditions import Condition
from game_events import GameEvent
from items import get_item
from items.como_items import ALL_ITEMS as COMO_ITEMS


def make_fight(heroes=('Warrior', 'Priest'), items=None):
    """Start a Comorragh fight, apply {hero_name: [item_id]} before placement (as the
    campaign does), then place everyone."""
    s = GameSession()
    s.start_simple('como', list(heroes))
    for hero_name, item_ids in (items or {}).items():
        for item_id in item_ids:
            get_item(item_id).apply(s._get_hero(hero_name), s.map)
    zone = list(s.placement_zone)
    for coords in zone:
        if not s.placement_queue:
            break
        s.action_place_hero(coords.x, coords.y)
    return s


def test_registry_and_loot_table():
    ids = [item.id for item in COMO_ITEMS]
    assert len(ids) == 6
    assert sorted(BOSS_LOOT_TABLES['como']) == sorted(ids)
    for item_id in ids:
        assert get_item(item_id).to_dict()['description']
    print("✓ test_registry_and_loot_table")


def test_ring_of_regeneration():
    s = make_fight(items={'Warrior': ['ring_of_regeneration']})
    warrior = s._get_hero('Warrior').figure

    from heroes.hero_archetypes import hero_archetypes
    warrior_hp = next(a['max_health'] for a in hero_archetypes if a['name'] == 'Warrior')
    assert warrior.max_health == warrior_hp + 1 and warrior.current_health == warrior_hp + 1
    assert warrior.get_condition(Condition.REGEN) is None, warrior.conditions  # no free Regen any more
    warrior.add_condition(Condition.REGEN, 2)
    assert warrior.get_condition(Condition.REGEN) == 3
    # Only the wearer's Regen is extended
    priest = s._get_hero('Priest').figure
    priest.add_condition(Condition.REGEN, 2)
    assert priest.get_condition(Condition.REGEN) == 2
    print("✓ test_ring_of_regeneration")


def test_ritualists_cape():
    s = make_fight(items={'Priest': ['ritualists_cape']})
    priest = s._get_hero('Priest').figure
    warrior = s._get_hero('Warrior').figure
    boss = s.map.get_figures_by_type(FigureType.BOSS)[0]
    warrior.add_condition(Condition.REGEN, 5, source=priest)
    assert warrior.get_condition(Condition.REGEN) == 6
    boss.add_condition(Condition.BURN, 2, source=priest)  # under 3: unchanged
    assert boss.get_condition(Condition.BURN) == 2
    boss.remove_condition(Condition.BURN)
    boss.add_condition(Condition.BURN, 3, source=warrior)  # someone else applied it
    assert boss.get_condition(Condition.BURN) == 3
    print("✓ test_ritualists_cape")


def test_cape_with_ring_and_renew():
    """Priest with the Cape casts Renew on a Ring wearer: 5 + 1 (cape) + 1 (ring)."""
    s = make_fight(items={'Priest': ['ritualists_cape'], 'Warrior': ['ring_of_regeneration']})
    warrior = s._get_hero('Warrior').figure
    warrior.remove_condition(Condition.REGEN)
    s.action_activate_hero('Priest')
    priest = s._get_hero('Priest')
    renew_idx = next(i for i, a in enumerate(priest.abilities) if a.name == 'Renew')
    s.action_cast_ability('Priest', renew_idx)
    s.action_select(warrior.position.x, warrior.position.y)
    assert warrior.get_condition(Condition.REGEN) == 7, warrior.conditions
    print("✓ test_cape_with_ring_and_renew")


def test_crown_of_agony():
    s = make_fight(items={'Warrior': ['crown_of_agony']})
    warrior = s._get_hero('Warrior').figure
    warrior.current_health = 5
    warrior.add_condition(Condition.BURN, 3)
    assert warrior.current_health == 6
    warrior.add_condition(Condition.BURN, 2)  # already Burning: not new, no heal
    assert warrior.current_health == 6
    warrior.add_condition(Condition.SLOWED, 1)
    assert warrior.current_health == 7
    warrior.add_condition(Condition.REGEN, 1)  # not a negative condition
    assert warrior.current_health == 7
    print("✓ test_crown_of_agony")


def _bleed_tick_at_one_hp(items):
    s = make_fight(items={'Warrior': items})
    warrior = s._get_hero('Warrior').figure
    warrior.physical_def = 7  # every defense roll fails
    warrior.add_condition(Condition.BLEED, 3)
    warrior.current_health = 1
    s.map.events.trigger(GameEvent.END_FIGURE_ACTION, figure=warrior)
    return warrior


def test_pain_and_suffering_set():
    assert _bleed_tick_at_one_hp(['crown_of_agony', 'choker_of_torment']).current_health == 1
    assert _bleed_tick_at_one_hp(['choker_of_torment', 'crown_of_agony']).current_health == 1
    # One piece isn't enough
    assert _bleed_tick_at_one_hp(['crown_of_agony']).current_health == 0
    # Non-condition damage still kills
    s = make_fight(items={'Warrior': ['crown_of_agony', 'choker_of_torment']})
    warrior = s._get_hero('Warrior').figure
    warrior.physical_def = 7
    warrior.current_health = 1
    boss = s.map.get_figures_by_type(FigureType.BOSS)[0]
    s.map.deal_damage(boss, warrior, 1, 0)
    assert warrior.current_health == 0
    print("✓ test_pain_and_suffering_set")


def test_choker_of_torment():
    s = make_fight(items={'Warrior': ['choker_of_torment']})
    warrior = s._get_hero('Warrior')
    s.map.heroes_activated = 2
    assert warrior.activation_cost() == 2
    warrior.figure.current_health = warrior.figure.max_health // 2 - 1
    assert warrior.activation_cost() == 1
    assert s._get_hero('Priest').activation_cost() == 2  # only the wearer
    hero_state = next(h for h in serialize_session(s)['heroes'] if h['name'] == 'Warrior')
    assert hero_state['activation_cost'] == 1
    energy = warrior.current_energy
    s.action_activate_hero('Warrior')
    assert warrior.current_energy == energy - 1
    s.map.heroes_activated = 0
    assert warrior.activation_cost() == 0  # min 0
    print("✓ test_choker_of_torment")


def _adjacent_free_square(game_map, figure):
    pos = figure.position
    for n in game_map.get_horver_neighbors(pos) + game_map.get_diag_neighbors(pos):
        if not [f for f in game_map.get_square_contents(n) if f.figure_type != FigureType.MARKER]:
            return n
    raise AssertionError("no free square next to the boss")


def test_doomfists():
    s = make_fight(items={'Warrior': ['doomfists']})
    warrior = s._get_hero('Warrior').figure
    boss = s.map.get_figures_by_type(FigureType.BOSS)[0]

    def roll(value=6):
        roll_data = {'value': value}
        s.map.events.trigger(GameEvent.DEFENSE_ROLL, figure=boss, roll_data=roll_data,
                             damage_type='Physical', damage_source=warrior)
        return roll_data

    # Not adjacent: no re-roll
    if s.map.distance_between(warrior.position, boss.position) > 1:
        assert roll()['value'] == 6 and not warrior.get_effect('_doomfists_used')
    s.map.move_figure(warrior, _adjacent_free_square(s.map, boss))
    random.seed(3)
    roll()
    assert warrior.get_effect('_doomfists_used')
    assert roll()['value'] == 6  # once per turn
    s.action_end_turn()
    assert not warrior.get_effect('_doomfists_used')
    print("✓ test_doomfists")


def test_hellchargers():
    s = make_fight(heroes=('Warrior',), items={'Warrior': ['hellchargers']})
    hero = s._get_hero('Warrior')
    fig = hero.figure
    s.action_activate_hero('Warrior')
    idx = next(i for i, a in enumerate(hero.abilities) if a.name == 'Hellchargers')
    start = fig.position
    s.action_cast_ability('Warrior', idx)
    pi = s.controller.pending_interaction
    assert pi['type'] == 'hero_move'
    assert not hero.move_available and not hero.attack_available
    choices = [Coords(c['x'], c['y']) for c in pi['valid_choices']]
    for c in choices:  # every destination is on a straight line from the start
        dx, dy = c.x - start.x, c.y - start.y
        assert dx == 0 or dy == 0 or abs(dx) == abs(dy), c
    # Move +1: the warrior (move 3) can charge 4 squares orthogonally
    assert max(abs(c.x - start.x) + abs(c.y - start.y) for c in choices
               if c.x == start.x or c.y == start.y) == 4

    # Cancelling the move refunds the action
    s.action_cancel()
    hero = s._get_hero('Warrior')  # cancelling restores a snapshot: fresh objects
    fig = hero.figure
    assert hero.move_available and hero.attack_available and not hero.abilities[idx].used

    attacks = []
    s.controller.hero_attack = lambda h, **kw: attacks.append(kw)
    s.action_cast_ability('Warrior', idx)
    far = max(choices, key=lambda c: s.controller.pending_interaction['move_paths'][f"{c.x},{c.y}"]['move_cost'])
    cost = s.controller.pending_interaction['move_paths'][f"{far.x},{far.y}"]['move_cost']
    assert cost >= 3
    s.action_select(far.x, far.y)
    assert fig.position == far
    assert attacks == [{'range': 1, 'physical_damage': 2, 'elemental_damage': 1}], attacks

    # A short charge gets no bonus
    s.action_undo()
    hero = s._get_hero('Warrior')
    s.controller.hero_attack = lambda h, **kw: attacks.append(kw)
    s.action_cast_ability('Warrior', idx)
    paths = s.controller.pending_interaction['move_paths']
    near = next(k for k, v in paths.items() if v['move_cost'] == 1)
    x, y = map(int, near.split(','))
    s.action_select(x, y)
    assert attacks[-1] == {'range': 1, 'physical_damage': 2, 'elemental_damage': 0}, attacks
    print("✓ test_hellchargers")


if __name__ == "__main__":
    test_registry_and_loot_table()
    test_ring_of_regeneration()
    test_ritualists_cape()
    test_cape_with_ring_and_renew()
    test_crown_of_agony()
    test_pain_and_suffering_set()
    test_choker_of_torment()
    test_doomfists()
    test_hellchargers()
    print("\n🎉 All Comorragh item tests passed!")
