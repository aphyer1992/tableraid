#!/usr/bin/env python3
"""
Tests for the Sa'el loot items (items/sael_items.py).

Run with:  python test_sael_items.py
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from api.game_session import GameSession
from figure import FigureType
from game_conditions import Condition
from game_events import GameEvent
from items import get_item


def test_icicle_shards_bleed_does_not_stack():
    s = GameSession()
    s.start_simple('sael', ['Rogue', 'Priest'])
    rogue = s._get_hero('Rogue')

    # Every defense roll is a 1 (registered first, so the item sees the changed roll)
    def roll_one(roll_data, **kwargs):
        roll_data['value'] = 1
    s.map.events.register(GameEvent.DEFENSE_ROLL, roll_one)

    get_item('icicle_shards').apply(rogue, s.map)
    for coords in list(s.placement_zone):
        if not s.placement_queue:
            break
        s.action_place_hero(coords.x, coords.y)
    boss = s.map.get_figures_by_type(FigureType.BOSS)[0]
    boss.max_health = boss.current_health = 100

    def hit():
        s.map.deal_damage(rogue.figure, boss, physical_damage=3, elemental_damage=0)
        return boss.get_condition(Condition.BLEED)

    assert hit() == 5
    assert hit() == 5  # refreshed, not 10
    boss.conditions[Condition.BLEED.value] = 2
    assert hit() == 5  # topped back up to 5
    boss.conditions[Condition.BLEED.value] = 8
    assert hit() == 8  # never shortens a longer Bleed
    print("✓ test_icicle_shards_bleed_does_not_stack")


def test_mana_storm_potion_uses_up_only_itself():
    """Whatever order the items are in, drinking the potion uses up the potion, and not
    another item's ability (Storm's Eye after the potion used to be used up instead)."""
    for items in (['mana_storm_potion', 'storms_eye'], ['storms_eye', 'mana_storm_potion']):
        s = GameSession()
        s.log_dir = 'off'
        s.start_simple('sael', ['Mage', 'Priest'], items=[items, []])
        while s.placement_queue:
            s.action_place_hero(s.placement_zone[0].x, s.placement_zone[0].y)
        s.action_activate_hero('Mage')

        def ability(name):
            return next(a for a in s._get_hero('Mage').abilities if a.name == name)

        def drink():
            s.action_cast_ability('Mage', s._get_hero('Mage').abilities.index(ability('Mana Storm Potion')))

        drink()
        assert ability('Mana Storm Potion').per_fight_used, items
        assert not ability("Storm's Eye").per_fight_used, items

        # Undo gives the potion back
        s.action_undo()
        assert ability('Mana Storm Potion').is_castable(), items
        drink()

        # Next turn: the potion is still gone, Storm's Eye is ready
        mage = s._get_hero('Mage')
        mage.reset_turn()
        mage.activated = mage.move_available = True
        assert ability('Mana Storm Potion').cast_blocker() == "Already used this fight", items
        assert ability("Storm's Eye").is_castable(), items
        try:
            drink()
        except ValueError:
            pass
        else:
            raise AssertionError(f"{items}: drank the potion twice")
    print("✓ test_mana_storm_potion_uses_up_only_itself")


if __name__ == "__main__":
    test_icicle_shards_bleed_does_not_stack()
    test_mana_storm_potion_uses_up_only_itself()
    print("\n🎉 All Sa'el item tests passed!")
