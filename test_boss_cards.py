#!/usr/bin/env python3
"""
Regression tests for Sa'el / Comorragh card bugs found in playtesting:
Ice Collapse with a hero dying mid-collapse, Frozen Servants spawning on a hero,
Biting Cold bypassing the damage path, and Visage of Terror in the web app's
pending-choice flow.

Run with:  python test_boss_cards.py
"""

import sys
import os
import random
from contextlib import contextmanager
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from api.game_session import GameSession
from api.serializers import serialize_figure
from coords import Coords
from figure import Figure, FigureType
from game_conditions import Condition
import encounters.card_effects_sael as sael_cards
import encounters.card_effects_como as como_cards
from encounters.encounter_como import como_special_cards


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def started_session(encounter, heroes, spots, seed=1):
    """A session past placement, heroes moved to the given squares."""
    s = GameSession()
    s.log_dir = 'off'
    s.start(encounter, [(h, h) for h in heroes], seed=seed)
    zone = list(s.placement_zone)
    while s.placement_queue:
        c = zone.pop(0)
        s.action_place_hero(c.x, c.y)
    for hero, spot in zip(s.heroes, spots):
        s.map.move_figure(hero.figure, spot)
    return s


@contextmanager
def forced_rolls(value):
    """Every die roll (defense rolls included) comes up `value`."""
    original = random.randint
    random.randint = lambda a, b: value
    try:
        yield
    finally:
        random.randint = original


@contextmanager
def roll_sequence(*values):
    """Die rolls come up as `values`, in order; exactly that many must be rolled."""
    original = random.randint
    remaining = list(values)
    random.randint = lambda a, b: remaining.pop(0)
    try:
        yield
    finally:
        random.randint = original
    assert not remaining, f"dice never rolled: {remaining}"


@contextmanager
def patched(module, name, replacement):
    original = getattr(module, name)
    setattr(module, name, replacement)
    try:
        yield
    finally:
        setattr(module, name, original)


def hero_fig(session, name):
    return session._get_hero(name).figure


# ---------------------------------------------------------------------------
# Sa'el
# ---------------------------------------------------------------------------

def test_ice_collapse_hero_dies_on_marker():
    """A hero killed by one marker's impact is skipped for the rest of the collapse
    (used to crash on distance_between(marker, None))."""
    s = started_session('sael', ['Mage', 'Warrior'], [Coords(1, 1), Coords(9, 1)])
    m = s.map
    mage = hero_fig(s, 'Mage')
    mage.current_health = 1
    m.add_figure(Figure("Incoming Ice", FigureType.MARKER), Coords(1, 1), on_occupied='colocate')
    m.add_figure(Figure("Incoming Ice", FigureType.MARKER), Coords(1, 2), on_occupied='colocate')
    with forced_rolls(1):  # every defense roll fails
        sael_cards.sael_ice_collapse_listener(m)
    assert mage not in m.figures, "Mage should have died under the ice"
    assert len(m.get_figures_by_name("ICEFALL")) == 2
    assert not m.get_figures_by_name("Incoming Ice")
    for terrain in m.get_figures_by_name("Blizzard") + m.get_figures_by_name("ICEFALL"):
        assert serialize_figure(terrain, m)['show_health_bar'] is False
    assert serialize_figure(hero_fig(s, 'Warrior'), m)['show_health_bar'] is True
    assert serialize_figure(m.get_figures_by_type(FigureType.BOSS)[0], m)['show_health_bar'] is True
    print("✓ test_ice_collapse_hero_dies_on_marker")


def test_frozen_servants_on_occupied_spawns():
    """Frost Elementals spawn next to a hero standing on their spawn square."""
    s = started_session('sael', ['Warrior', 'Paladin'], [Coords(0, 8), Coords(10, 8)])
    m = s.map
    with patched(sael_cards, 'basic_action', lambda *a, **k: None):
        sael_cards.sael_frozen_servants(m, m.get_figures_by_type(FigureType.BOSS)[0])
    elementals = m.get_figures_by_name("Frost Elemental")
    assert len(elementals) == 2
    for e in elementals:
        others = [f for f in m.get_square_contents(e.position) if f is not e and f.figure_type != FigureType.MARKER]
        assert not others, f"Elemental shares {e.position} with {others}"
    assert hero_fig(s, 'Warrior').position == Coords(0, 8)
    assert hero_fig(s, 'Paladin').position == Coords(10, 8)
    print("✓ test_frozen_servants_on_occupied_spawns")


def test_biting_cold_can_kill():
    """A Biting Cold proc is real damage: a failed roll against it can kill."""
    s = started_session('sael', ['Warrior', 'Mage'], [Coords(1, 1), Coords(9, 1)])
    m = s.map
    m.encounter.biting_cold_counters = 6  # every Elemental defense roll procs
    sael = m.get_figures_by_type(FigureType.BOSS)[0]
    mage = hero_fig(s, 'Mage')
    mage.current_health = 1
    with roll_sequence(6, 1):  # blocks the hit itself, then fails against the proc
        dealt = m.deal_damage(sael, mage, physical_damage=0, elemental_damage=1)
    assert dealt == 0, "the proc is a separate hit"
    assert mage not in m.figures, "Mage brought to 0 by Biting Cold should be dead"
    assert mage.get_effect('biting_cold_pending') is None
    print("✓ test_biting_cold_can_kill")


def test_biting_cold_on_knockback_only_hits():
    """With reduce_health=False (Eye of the Storm) the procs still cost
    health if not defended, and don't add to the knockback amount."""
    s = started_session('sael', ['Warrior', 'Mage'], [Coords(1, 1), Coords(9, 1)])
    m = s.map
    m.encounter.biting_cold_counters = 6
    sael = m.get_figures_by_type(FigureType.BOSS)[0]
    warrior = hero_fig(s, 'Warrior')
    hp = warrior.current_health
    with roll_sequence(6, 6, 1, 1):
        dealt = m.deal_damage(sael, warrior, physical_damage=0, elemental_damage=2, reduce_health=False)
    assert dealt == 0, "all rolls blocked: no knockback, Biting Cold mustn't add any"
    assert warrior.current_health == hp - 2
    print("✓ test_biting_cold_on_knockback_only_hits")


def test_biting_cold_proc_is_defended_and_never_chains():
    """Each proc is 1 Elemental damage with its own defense roll: 6 blocks it, Shielded
    absorbs it, and rolling a 1 against it doesn't Slow or proc again."""
    for proc_roll, shield, expected_loss in ((6, 0, 0), (1, 0, 1), (1, 1, 0)):
        s = started_session('sael', ['Warrior', 'Mage'], [Coords(1, 1), Coords(9, 1)])
        m = s.map
        m.encounter.biting_cold_counters = 6
        sael = m.get_figures_by_type(FigureType.BOSS)[0]
        warrior = hero_fig(s, 'Warrior')
        if shield:
            warrior.add_condition(Condition.SHIELDED, shield)
        hp = warrior.current_health
        # roll_sequence also asserts exactly two dice: the hit and one proc, no chain
        with roll_sequence(6, proc_roll):
            m.deal_damage(sael, warrior, physical_damage=0, elemental_damage=1)
        assert warrior.current_health == hp - expected_loss
        assert warrior.get_condition(Condition.SLOWED) == 1
        assert warrior.get_effect('biting_cold_pending') is None
    print("✓ test_biting_cold_proc_is_defended_and_never_chains")


def test_eye_of_the_storm_knocks_back_4_without_health_loss():
    s = started_session('sael', ['Warrior', 'Mage'], [Coords(5, 4), Coords(9, 1)])
    m = s.map
    sael = m.get_figures_by_type(FigureType.BOSS)[0]
    warrior = hero_fig(s, 'Warrior')
    hp = warrior.current_health
    # rolls of 2 fail every defense without proccing the 1 counter Eye adds
    with patched(sael_cards, 'basic_action', lambda *a: None), forced_rolls(2):
        sael_cards.sael_eye_of_the_storm(m, sael)
    assert warrior.position == Coords(5, 0), warrior.position
    assert warrior.current_health == hp
    print("✓ test_eye_of_the_storm_knocks_back_4_without_health_loss")


def test_biting_cold_no_proc_without_counters():
    s = started_session('sael', ['Warrior', 'Mage'], [Coords(1, 1), Coords(9, 1)])
    m = s.map
    sael = m.get_figures_by_type(FigureType.BOSS)[0]
    warrior = hero_fig(s, 'Warrior')
    hp = warrior.current_health
    with forced_rolls(6):
        m.deal_damage(sael, warrior, physical_damage=0, elemental_damage=2)
    assert warrior.current_health == hp
    print("✓ test_biting_cold_no_proc_without_counters")


# ---------------------------------------------------------------------------
# Comorragh: Visage of Terror
# ---------------------------------------------------------------------------

def test_visage_prompts_flee_and_cornered_hero_loses_health():
    s = started_session('como', ['Warrior', 'Mage'], [Coords(5, 7), Coords(0, 5)])
    m = s.map
    warrior, mage = hero_fig(s, 'Warrior'), hero_fig(s, 'Mage')
    w_hp, m_hp = warrior.current_health, mage.current_health
    with patched(como_cards, 'como_basic_action', lambda *a, **k: None):
        como_cards.como_visage(m)
    # Mage (furthest, against the west edge) can't flee: loses 3 straight away.
    assert mage.current_health == m_hp - 3
    pi = s.controller.pending_interaction
    assert pi is not None and pi['type'] == 'visage_flee'
    assert pi['hero_name'] == 'Warrior' and pi['cancellable'] is False
    s.action_cancel()  # forced choice: cancel does nothing
    assert s.controller.pending_interaction is pi
    choice = pi['valid_choices'][0]
    assert pi['move_paths'][f"{choice['x']},{choice['y']}"]['move_cost'] == 3
    s.action_select(choice['x'], choice['y'])
    assert warrior.position == Coords(choice['x'], choice['y'])
    assert warrior.current_health == w_hp
    assert s.controller.pending_interaction is None
    assert m.encounter.visage_flee_queue is None
    print("✓ test_visage_prompts_flee_and_cornered_hero_loses_health")


def test_visage_pauses_enemy_turn_then_starts_round():
    """Through End Turn: the enemy turn waits for the flee choices, the meteor is
    aimed after them, and the next hero turn starts once they're done."""
    s = started_session('como', ['Warrior', 'Paladin', 'Ranger'],
                        [Coords(3, 3), Coords(7, 3), Coords(5, 1)], seed=7)
    m = s.map
    visage = next(c for c in como_special_cards if c['name'] == 'Visage of Terror')
    m.encounter.next_card = visage
    start_round = m.current_round
    s.action_end_turn()
    prompts = 0
    while s.phase == 'enemy_turn':
        pi = s.controller.pending_interaction
        assert pi['type'] == 'visage_flee'
        assert not m.get_figures_by_name("Incoming Meteor"), "meteor should wait for the fleeing"
        c = pi['valid_choices'][0]
        s.action_select(c['x'], c['y'])
        prompts += 1
        assert prompts < 10
    assert s.phase in ('hero_turn', 'game_over')
    if s.phase == 'hero_turn':
        assert s.controller.pending_interaction is None
        assert m.current_round == start_round + 1
        assert len(m.get_figures_by_name("Incoming Meteor")) == 1
        assert len(s.undo_stack) == 1
    print(f"✓ test_visage_pauses_enemy_turn_then_starts_round ({prompts} flee choices)")


def test_champion_pierce_stops_at_range_3():
    """Form of the Champion hits the line behind its target out to Range 3 of
    Comorragh, not 4."""
    s = started_session('como', ['Warrior', 'Paladin', 'Rogue', 'Ranger'],
                        [Coords(5, 5), Coords(6, 5), Coords(7, 5), Coords(8, 5)])
    m = s.map
    como = m.get_figures_by_type(FigureType.BOSS)[0]
    # Line east from (4,5): Warrior at 1, Paladin 2, Rogue 3, Ranger 4. No lava on it.
    m.move_figure(como, Coords(4, 5))
    figs = {n: hero_fig(s, n) for n in ['Warrior', 'Paladin', 'Rogue', 'Ranger']}
    hp = {n: f.current_health for n, f in figs.items()}
    with forced_rolls(1):
        como_cards.como_form_champion_attack(m, como)
    for n in ['Warrior', 'Paladin', 'Rogue']:
        assert figs[n].current_health < hp[n], f"{n} (within Range 3) should be hit"
    assert figs['Ranger'].current_health == hp['Ranger'], "Ranger at Range 4 should not be hit"
    print("✓ test_champion_pierce_stops_at_range_3")


if __name__ == "__main__":
    test_ice_collapse_hero_dies_on_marker()
    test_frozen_servants_on_occupied_spawns()
    test_biting_cold_can_kill()
    test_biting_cold_on_knockback_only_hits()
    test_biting_cold_proc_is_defended_and_never_chains()
    test_eye_of_the_storm_knocks_back_4_without_health_loss()
    test_biting_cold_no_proc_without_counters()
    test_visage_prompts_flee_and_cornered_hero_loses_health()
    test_visage_pauses_enemy_turn_then_starts_round()
    test_champion_pierce_stops_at_range_3()
    print("\n🎉 All boss card tests passed!")
