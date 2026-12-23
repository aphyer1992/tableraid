#!/usr/bin/env python3
"""
Hazards (lava) on moves that aren't a plain Move: Rogue's Vanish and fleeing from
Comorragh's Visage of Terror. Both must hurt like a normal move and send the same
move_cost / hazard_damage preview (pending_interaction['move_paths']).

Run with:  python test_hazard_moves.py
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from coords import Coords
from figure import FigureType
import encounters.card_effects_como as como_cards
from heroes.ability_effects import rogue_vanish
from test_boss_cards import started_session, forced_rolls, patched, hero_fig


def test_vanish_through_lava_hurts_and_is_previewed():
    # (2,2) is one of Comorragh's starting lava tiles.
    s = started_session('como', ['Rogue', 'Warrior'], [Coords(3, 3), Coords(8, 0)])
    m = s.map
    como = m.get_figures_by_type(FigureType.BOSS)[0]
    m.move_figure(como, Coords(4, 4))
    rogue = hero_fig(s, 'Rogue')
    rogue_vanish(rogue, 0, ui=s.controller)
    pi = s.controller.pending_interaction
    assert pi['type'] == 'hero_move'
    lava = pi['move_paths']['2,2']
    assert lava == {'move_cost': 1, 'hazard_damage': 1}, lava
    assert pi['move_paths']['3,3']['move_cost'] == 0  # staying put is still offered
    hp = rogue.current_health
    with forced_rolls(1):  # fail every defense roll
        s.action_select(2, 2)
    assert rogue.position == Coords(2, 2)
    assert rogue.current_health == hp - 1, (hp, rogue.current_health)
    print("✓ test_vanish_through_lava_hurts_and_is_previewed")


def test_visage_flee_preview_shows_lava():
    # Fleeing north from (5,6) with Comorragh at (5,5): (5,9) is lava, 3 squares away.
    s = started_session('como', ['Warrior', 'Mage'], [Coords(5, 6), Coords(10, 0)])
    m = s.map
    warrior = hero_fig(s, 'Warrior')
    with patched(como_cards, 'como_basic_action', lambda *a, **k: None):
        with forced_rolls(6):  # the Mage, cornered elsewhere, doesn't matter here
            como_cards.como_visage(m)
    pi = s.controller.pending_interaction
    while pi and pi['hero_name'] != 'Warrior':
        c = pi['valid_choices'][0]
        s.action_select(c['x'], c['y'])
        pi = s.controller.pending_interaction
    assert pi['type'] == 'visage_flee'
    assert pi['move_paths']['5,9'] == {'move_cost': 3, 'hazard_damage': 1}, pi['move_paths']
    hp = warrior.current_health
    with forced_rolls(1):
        s.action_select(5, 9)
    assert warrior.position == Coords(5, 9)
    assert warrior.current_health == hp - 1
    print("✓ test_visage_flee_preview_shows_lava")


if __name__ == "__main__":
    test_vanish_through_lava_hurts_and_is_previewed()
    test_visage_flee_preview_shows_lava()
    print("\n🎉 All hazard move tests passed!")
