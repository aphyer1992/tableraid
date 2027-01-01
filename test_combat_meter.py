#!/usr/bin/env python3
"""
Tests for the Recount-style combat meter (combat_meter.py).

Run with:  python test_combat_meter.py
"""

import sys
import os
from math import isclose
from unittest.mock import patch
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from api.game_session import GameSession
from api.serializers import serialize_session
from conditions import condition_turn_end_listener, condition_turn_start_listener
from figure import FigureType
from game_conditions import Condition


def make_fight(heroes=('Warrior', 'Priest', 'Mage')):
    s = GameSession()
    s.start_simple('sael', list(heroes))
    zone = iter(list(s.placement_zone))
    while s.placement_queue:
        c = next(zone)
        s.action_place_hero(c.x, c.y)
    return s


def hero_fig(s, name):
    return next(h.figure for h in s.heroes if h.name == name)


def boss(s):
    return s.map.get_figures_by_type(FigureType.BOSS)[0]


def stats(s, name):
    return next(h for h in s.map.combat_meter.serialize()['heroes'] if h['name'] == name)


def test_heroes_start_at_zero():
    s = make_fight()
    meter = serialize_session(s)['meter']
    assert [h['name'] for h in meter['heroes']] == ['Warrior', 'Priest', 'Mage']
    assert all(h['damage_done'] == 0 and h['healing_done'] == 0 for h in meter['heroes'])
    assert meter['heroes'][0]['class'] == 'Warrior'
    print("✓ test_heroes_start_at_zero")


def test_damage_done_and_taken():
    s = make_fight()
    warrior, mage, b = hero_fig(s, 'Warrior'), hero_fig(s, 'Mage'), boss(s)
    b.lose_health(4, source=warrior)
    b.lose_health(2, source=mage)
    mage.lose_health(3, source=b)
    assert stats(s, 'Warrior')['damage_done'] == 4
    assert stats(s, 'Warrior')['damage_done_by'] == {b.name: 4}
    assert stats(s, 'Mage')['damage_done'] == 2
    assert stats(s, 'Mage')['damage_taken'] == 3
    assert stats(s, 'Mage')['damage_taken_by'] == {b.name: 3}
    print("✓ test_damage_done_and_taken")


def test_damage_dice_and_expected_damage():
    s = make_fight()
    warrior, b = hero_fig(s, 'Warrior'), boss(s)
    b.physical_def, b.elemental_def = 3, 5
    with patch('figure.random.randint', return_value=6):
        s.map.deal_damage(warrior, b, 3, 2)
    st = stats(s, 'Warrior')
    assert st['damage_done'] == 0
    assert st['damage_dice_rolled'] == 5
    assert st['damage_dice_rolled_by'] == {b.name: 5}
    assert isclose(st['expected_damage'], 7 / 3)
    assert isclose(st['expected_damage_by'][b.name], 7 / 3)
    # Direct HP loss has no defense dice; non-damaging rolls are excluded.
    b.lose_health(1, source=warrior)
    s.map.deal_damage(warrior, b, 2, 0, reduce_health=False)
    assert stats(s, 'Warrior')['damage_dice_rolled'] == 5
    print("✓ test_damage_dice_and_expected_damage")


def test_attacks_taken_and_defense_boundaries():
    s = make_fight()
    warrior, b = hero_fig(s, 'Warrior'), boss(s)
    warrior.physical_def, warrior.elemental_def = -1, 99
    warrior.add_condition(Condition.SHIELDED, 5)
    with patch('figure.random.randint', return_value=6):
        s.map.deal_damage(b, warrior, 2, 3)
        warrior.take_damage(1, 0, damage_source='Knockback collision')
        s.map.deal_damage(b, warrior, 0, 4, reduce_health=False)
        s.map.deal_damage(b, warrior, 0, 0)
    st = stats(s, 'Warrior')
    assert st['damage_taken'] == 0
    assert st['attacks_taken'] == 2
    assert st['attacks_taken_by'] == {b.name: 1, 'Knockback collision': 1}
    assert st['physical_dice_taken'] == 3 and st['elemental_dice_taken'] == 3
    # the best defense is 2+, so even at -1 each Physical die has a 1 in 6 chance to land
    assert abs(st['expected_damage_taken'] - 3.5) < 1e-9
    assert abs(st['expected_damage_taken_by'][b.name] - (3 + 2 / 6)) < 1e-9
    assert abs(st['expected_damage_taken_by']['Knockback collision'] - 1 / 6) < 1e-9
    print("✓ test_attacks_taken_and_defense_boundaries")


def test_condition_and_pet_dice_attribution():
    s = make_fight(heroes=('Warlock', 'Priest'))
    pet = next(h for h in s.heroes if h.is_pet)
    priest, b = hero_fig(s, 'Priest'), boss(s)
    b.physical_def = b.elemental_def = 7
    pet.figure.physical_def = 4
    b.add_condition(Condition.BURN, 1, source=pet.figure)
    with patch('figure.random.randint', return_value=1):
        condition_turn_end_listener(b)
        s.map.deal_damage(pet.figure, b, 2, 0)
        s.map.deal_damage(b, pet.figure, 2, 0)
        priest.add_condition(Condition.BLEED, 1, source=b)
        condition_turn_end_listener(priest)
    st = stats(s, 'Warlock')
    assert st['damage_dice_rolled_by'] == {f'{b.name} (via {pet.name})': 3}
    assert st['expected_damage_by'] == {f'{b.name} (via {pet.name})': 3}
    assert st['attacks_taken_by'] == {f'{b.name} (on {pet.name})': 1}
    assert st['physical_dice_taken_by'] == {f'{b.name} (on {pet.name})': 2}
    assert st['expected_damage_taken_by'] == {f'{b.name} (on {pet.name})': 1}
    assert stats(s, 'Priest')['attacks_taken_by'] == {'Bleeding': 1}
    print("✓ test_condition_and_pet_dice_attribution")


def test_overkill_not_counted_on_dying_hero():
    s = make_fight()
    mage, b = hero_fig(s, 'Mage'), boss(s)
    hp = mage.current_health
    mage.lose_health(hp + 5, source=b)
    assert stats(s, 'Mage')['damage_taken'] == hp
    print("✓ test_overkill_not_counted_on_dying_hero")


def test_healing_and_overhealing():
    s = make_fight()
    priest, warrior = hero_fig(s, 'Priest'), hero_fig(s, 'Warrior')
    warrior.lose_health(2, source=boss(s))
    warrior.heal(3, source=priest)   # 2 effective, 1 overheal
    st = stats(s, 'Priest')
    assert st['healing_done'] == 2 and st['overhealing'] == 1
    assert st['healing_done_by'] == {'Warrior': 2}
    boss(s).heal(1, source=priest)   # healing an enemy doesn't count
    assert stats(s, 'Priest')['healing_done'] == 2
    print("✓ test_healing_and_overhealing")


def test_condition_ticks_credit_the_applier():
    s = make_fight()
    mage, priest, warrior, b = hero_fig(s, 'Mage'), hero_fig(s, 'Priest'), hero_fig(s, 'Warrior'), boss(s)
    b.add_condition(Condition.BURN, 1, source=mage)
    b.physical_def = b.elemental_def = 99   # never blocks (roll >= def blocks)
    condition_turn_end_listener(b)
    assert stats(s, 'Mage')['damage_done'] == 1
    warrior.lose_health(2, source=b)
    warrior.add_condition(Condition.REGEN, 2, source=priest)
    condition_turn_start_listener(warrior)
    assert stats(s, 'Priest')['healing_done'] == 1
    print("✓ test_condition_ticks_credit_the_applier")


def test_restart_round_rolls_back_meter():
    s = make_fight()
    boss(s).lose_health(3, source=hero_fig(s, 'Warrior'))
    with patch('figure.random.randint', return_value=6):
        s.map.deal_damage(hero_fig(s, 'Warrior'), boss(s), 1, 0)
    assert stats(s, 'Warrior')['damage_done'] == 3
    assert stats(s, 'Warrior')['damage_dice_rolled'] == 1
    s.action_restart_round()
    assert stats(s, 'Warrior')['damage_done'] == 0
    assert stats(s, 'Warrior')['damage_dice_rolled'] == 0
    boss(s).lose_health(1, source=hero_fig(s, 'Warrior'))   # still records on the restored map
    assert stats(s, 'Warrior')['damage_done'] == 1
    print("✓ test_restart_round_rolls_back_meter")


def test_activations_and_energy():
    s = make_fight()
    s.action_activate_hero('Warrior')    # first activation this round: free
    s.action_activate_hero('Mage')       # second: costs 1
    st = stats(s, 'Mage')
    assert stats(s, 'Warrior')['activations'] == 1 and stats(s, 'Warrior')['activation_energy'] == 0
    assert st['activations'] == 1 and st['activation_energy'] == 1
    assert st['activation_energy_by'] == {'Cost 1': 1}
    mage = next(h for h in s.heroes if h.name == 'Mage')
    idx = next((i for i, a in enumerate(mage.abilities)
                if a.is_castable() and not a.variable_cost and a.effective_cost() > 0), None)
    if idx is not None:
        ability = mage.abilities[idx]
        cost = ability.effective_cost()
        s.action_cast_ability('Mage', idx)
        assert stats(s, 'Mage')['ability_energy'] == cost
        assert stats(s, 'Mage')['ability_energy_by'] == {ability.name: cost}
    print("✓ test_activations_and_energy")


def test_shield_absorb_counts_as_damage_done():
    s = make_fight()
    warrior, mage, b = hero_fig(s, 'Warrior'), hero_fig(s, 'Mage'), boss(s)
    b.add_condition(Condition.SHIELDED, 3)
    b.physical_def = b.elemental_def = 99   # never blocks
    hp = b.current_health
    s.map.deal_damage(warrior, b, physical_damage=5, elemental_damage=0)
    st = stats(s, 'Warrior')
    assert hp - b.current_health == 2
    assert st['damage_done'] == 5
    assert st['damage_done_by'] == {b.name: 2, f'{b.name} (shield)': 3}
    # a Burn tick into a shield goes to whoever applied the Burn
    b.add_condition(Condition.SHIELDED, 1)
    b.add_condition(Condition.BURN, 2, source=mage)
    condition_turn_end_listener(b)
    assert stats(s, 'Mage')['damage_done_by'] == {f'{b.name} (shield)': 1}
    # shields on heroes don't count as damage taken
    warrior.add_condition(Condition.SHIELDED, 5)
    warrior.physical_def = 99
    s.map.deal_damage(b, warrior, physical_damage=2, elemental_damage=0)
    assert stats(s, 'Warrior')['damage_taken'] == 0
    print("✓ test_shield_absorb_counts_as_damage_done")


def test_pet_rolls_up_to_owner():
    s = make_fight(heroes=('Warlock', 'Priest'))
    names = [h['name'] for h in s.map.combat_meter.serialize()['heroes']]
    assert names == ['Warlock', 'Priest'], names
    pet = next(h for h in s.heroes if h.is_pet)
    warlock, priest, b = hero_fig(s, 'Warlock'), hero_fig(s, 'Priest'), boss(s)
    b.lose_health(3, source=warlock)
    b.lose_health(2, source=pet.figure)
    pet.figure.lose_health(1, source=b)
    pet.figure.heal(1, source=priest)
    st = stats(s, 'Warlock')
    assert st['damage_done'] == 5
    assert st['damage_done_by'] == {b.name: 3, f'{b.name} (via {pet.name})': 2}
    assert st['damage_taken_by'] == {f'{b.name} (on {pet.name})': 1}
    assert stats(s, 'Priest')['healing_done_by'] == {pet.name: 1}
    b.add_condition(Condition.BURN, 2, source=pet.figure)   # a pet's DoT is the owner's too
    b.physical_def = b.elemental_def = 99
    condition_turn_end_listener(b)
    assert stats(s, 'Warlock')['damage_done'] == 6
    print("✓ test_pet_rolls_up_to_owner")


if __name__ == "__main__":
    test_heroes_start_at_zero()
    test_damage_done_and_taken()
    test_damage_dice_and_expected_damage()
    test_attacks_taken_and_defense_boundaries()
    test_condition_and_pet_dice_attribution()
    test_overkill_not_counted_on_dying_hero()
    test_healing_and_overhealing()
    test_condition_ticks_credit_the_applier()
    test_restart_round_rolls_back_meter()
    test_activations_and_energy()
    test_shield_absorb_counts_as_damage_done()
    test_pet_rolls_up_to_owner()
    print("All combat meter tests passed.")
