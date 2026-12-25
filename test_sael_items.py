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


if __name__ == "__main__":
    test_icicle_shards_bleed_does_not_stack()
    print("\n🎉 All Sa'el item tests passed!")
