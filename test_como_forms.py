#!/usr/bin/env python3
"""
Regression test: Comorragh's form swaps must not drift his defense stats.

Champion is 3 Physical / 5 Elemental, Inferno is 5 Physical / 3 Elemental
(from a base of 4/4; a lower defense number is better). Swapping
Inferno -> Champion used to apply the wrong sign when undoing Inferno, so his
stats walked off to 7 / 1 after a few swaps.

Run with:  python test_como_forms.py
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from api.game_session import GameSession
from figure import FigureType
import encounters.card_effects_como as como_cards

CHAMPION = (3, 5)
INFERNO = (5, 3)


def test_form_swaps_keep_defenses_stable():
    s = GameSession()
    s.log_dir = 'off'
    s.start('como', [('Warrior', 'Warrior')], seed=1)
    m = s.map
    como = m.get_figures_by_type(FigureType.BOSS)[0]
    defs = lambda: (como.physical_def, como.elemental_def)

    assert m.encounter.current_form == 'champion'
    assert defs() == CHAMPION, defs()
    for i in range(6):
        como_cards.como_form_swap(m)
        expected = INFERNO if i % 2 == 0 else CHAMPION
        assert defs() == expected, f"after swap {i + 1}: {defs()} != {expected}"
    print("✓ test_form_swaps_keep_defenses_stable")


if __name__ == "__main__":
    test_form_swaps_keep_defenses_stable()
