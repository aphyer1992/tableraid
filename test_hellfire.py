#!/usr/bin/env python3
"""
Comorragh's Hellfire passive: a hero hit by 3+ Elemental damage in one go gains
Burning 3. It counts the damage dealt, before defense rolls and Shielded.

Run with:  python test_hellfire.py
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from coords import Coords
from figure import FigureType
from game_conditions import Condition
from test_boss_cards import started_session, forced_rolls, hero_fig


def _setup():
    s = started_session('como', ['Warrior', 'Paladin'], [Coords(3, 4), Coords(7, 4)])
    como = s.map.get_figures_by_type(FigureType.BOSS)[0]
    return s, como, hero_fig(s, 'Warrior')


def test_burns_even_when_every_die_is_blocked():
    s, como, warrior = _setup()
    hp = warrior.current_health
    with forced_rolls(6):  # every defense roll succeeds
        s.map.deal_damage(como, warrior, physical_damage=0, elemental_damage=3)
    assert warrior.current_health == hp
    assert warrior.get_condition(Condition.BURN) == 3, warrior.conditions
    print("✓ test_burns_even_when_every_die_is_blocked")


def test_burns_through_shielded():
    s, como, warrior = _setup()
    warrior.add_condition(Condition.SHIELDED, 5)
    hp = warrior.current_health
    with forced_rolls(1):  # every die fails, Shielded soaks all 3
        s.map.deal_damage(como, warrior, physical_damage=0, elemental_damage=3)
    assert warrior.current_health == hp
    assert warrior.get_condition(Condition.BURN) == 3, warrior.conditions
    print("✓ test_burns_through_shielded")


def test_two_elemental_does_not_burn():
    s, como, warrior = _setup()
    with forced_rolls(1):  # both land, plus physical damage that doesn't count
        s.map.deal_damage(como, warrior, physical_damage=3, elemental_damage=2)
    assert warrior.get_condition(Condition.BURN) is None, warrior.conditions
    print("✓ test_two_elemental_does_not_burn")


if __name__ == "__main__":
    test_burns_even_when_every_die_is_blocked()
    test_burns_through_shielded()
    test_two_elemental_does_not_burn()
    print("\n🎉 All Hellfire tests passed!")
