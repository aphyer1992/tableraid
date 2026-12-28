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
from figure import Figure, FigureType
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


def _hero_by_lava(move):
    """Andrew's layout:  . . .   hero left of a lava square, an enemy right below
                          H L .   the lava, so the only lava-free way to the far side
                          . E .   is over the top: two diagonals, 1 + 2 = 3 move."""
    from map import Map
    from figure import Figure
    from encounters.encounter_base import EncounterBase
    from heroes.hero import Hero
    from heroes.hero_archetypes import hero_archetypes
    from api.game_controller import GameController

    class Empty(EncounterBase):
        def setup_map(self, m): pass
        def get_deployment_zone(self): return []
    m = Map(Empty())
    hero = Hero(hero_archetypes[0])
    hero.figure.base_move = move
    m.add_figure(hero.figure, Coords(4, 5))
    m.add_figure(Figure("LAVA", FigureType.MARKER, hazard_damage=1), Coords(5, 5))
    m.add_figure(Figure("Enemy", FigureType.MINION, health=5), Coords(5, 4))
    return m, hero, GameController(m, [hero])


def test_walks_around_lava_when_it_has_the_move():
    for move in (3, 4):
        m, hero, controller = _hero_by_lava(move)
        controller.hero_move(hero)
        preview = controller.pending_interaction['move_paths']['6,5']
        assert preview == {'move_cost': 3, 'hazard_damage': 0}, (move, preview)
        hp = hero.figure.current_health
        with forced_rolls(1):  # any lava would hurt
            controller.resolve_selection(6, 5)
        assert hero.figure.position == Coords(6, 5)
        assert hero.figure.current_health == hp, (move, hp, hero.figure.current_health)
    # With only 2 move, straight through the lava is the only way.
    m, hero, controller = _hero_by_lava(2)
    controller.hero_move(hero)
    assert controller.pending_interaction['move_paths']['6,5'] == {'move_cost': 2, 'hazard_damage': 1}
    print("✓ test_walks_around_lava_when_it_has_the_move")


def test_pathing_matches_brute_force():
    """On random boards, every square a hero can reach is offered, by the route with
    the least lava (bfs_with_hazards against an exhaustive search over every route,
    keeping track of whether the next diagonal costs 1 or 2)."""
    import random
    from map import Map
    from figure import Figure
    from encounters.encounter_base import EncounterBase
    from heroes.hero import Hero
    from heroes.hero_archetypes import hero_archetypes

    class Empty(EncounterBase):
        def setup_map(self, m): pass
        def get_deployment_zone(self): return []

    def brute(m, fig, start, max_move):
        best, seen, stack = {}, set(), [(start, 0, 0, False)]
        while stack:
            state = stack.pop()
            if state in seen:
                continue
            seen.add(state)
            c, cost, hazard, expensive = state
            best[c] = min(best.get(c, hazard), hazard)
            blocked = lambda n: any(f.figure_type in fig.impassible_types for f in m.cell_contents[n.y][n.x])
            for n in m.get_horver_neighbors(c):
                if not blocked(n) and cost + 1 <= max_move:
                    stack.append((n, cost + 1, hazard + m._get_hazard_damage(n, fig), expensive))
            for n in m.get_diag_neighbors(c):
                ok, crossing = m.can_move_diagonal(c, n, fig.impassible_types)
                step = 2 if expensive else 1
                if ok and not blocked(n) and cost + step <= max_move:
                    stack.append((n, cost + step, hazard + m._get_hazard_damage(n, fig) + crossing, not expensive))
        return best

    rng = random.Random(1)
    for _ in range(150):
        m = Map(Empty())
        hero = Hero(hero_archetypes[0])
        start = Coords(5, 5)
        m.add_figure(hero.figure, start)
        for _ in range(rng.randint(3, 12)):
            c = Coords(rng.randint(2, 8), rng.randint(2, 8))
            if m.cell_contents[c.y][c.x]:
                continue
            if rng.random() < 0.6:
                m.add_figure(Figure("LAVA", FigureType.MARKER, hazard_damage=1), c)
            else:
                m.add_figure(Figure("Enemy", FigureType.MINION, health=5), c)
        max_move = rng.choice([2, 3, 4])
        got = m.bfs_with_hazards(start, impassible_types=hero.figure.impassible_types,
                                 max_distance=max_move, figure=hero.figure)
        expected = brute(m, hero.figure, start, max_move)
        assert set(got) == set(expected), (max_move, set(expected) ^ set(got))
        for c, hazard in expected.items():
            assert got[c]['hazard_damage'] == hazard, (c, got[c], hazard)
            assert got[c]['move_cost'] <= max_move
    print("✓ test_pathing_matches_brute_force")


def _visage_setup(move=3, lava=()):
    """Andrew's flee picture, with Comorragh directly west of the hero:
         H . . A      Fleeing east (E, NE or SE steps) 3 spaces: A is straight
         . . . B      along the row, B one row off, C two diagonals.
         . . C .      Same again mirrored on the other side of the row."""
    s = started_session('como', ['Warrior', 'Mage'], [Coords(3, 5), Coords(10, 0)])
    m = s.map
    como = m.get_figures_by_type(FigureType.BOSS)[0]
    m.move_figure(como, Coords(2, 5))
    for c in lava:
        m.add_figure(Figure("LAVA", FigureType.MARKER, hazard_damage=1), c, on_occupied='colocate')
    warrior = hero_fig(s, 'Warrior')
    warrior.base_move = move
    return s, m, como, warrior


def test_flee_goes_straight_through_lava():
    """H L L A: fleeing to A can't detour (that would cost 4 move), so it takes 2 lava,
    whatever the hero's own move."""
    for move in (3, 4):
        s, m, como, warrior = _visage_setup(move, lava=[Coords(4, 5), Coords(5, 5)])
        destinations, unspent = como_cards._visage_flee_options(m, warrior, como)
        assert unspent == 0
        # A, B and C (both sides of the row) are all 3 spaces away
        assert set(destinations) == {Coords(6, 5), Coords(6, 4), Coords(6, 6), Coords(5, 3), Coords(5, 7)}, destinations
        assert destinations[Coords(6, 5)]['move_cost'] == 3
        assert destinations[Coords(6, 5)]['hazard_damage'] == 2
        with patched(como_cards, 'como_basic_action', lambda *a, **k: None):
            with forced_rolls(6):  # the cornered Mage
                como_cards.como_visage(m)
        pi = s.controller.pending_interaction
        assert pi['type'] == 'visage_flee' and pi['hero_name'] == 'Warrior'
        assert pi['move_paths']['6,5'] == {'move_cost': 3, 'hazard_damage': 2}, pi['move_paths']['6,5']
        hp = warrior.current_health
        with forced_rolls(1):
            s.action_select(6, 5)
        assert warrior.position == Coords(6, 5)
        assert warrior.current_health == hp - 2, (move, hp, warrior.current_health)
    print("✓ test_flee_goes_straight_through_lava")


def test_flee_counts_distance_not_move_spent():
    """With lava at (4,5), the lava-free way to (5,5) is NE then SE: 3 move, but (5,5)
    is only 2 spaces away, so it isn't a full flee and isn't offered."""
    s, m, como, warrior = _visage_setup(3, lava=[Coords(4, 5)])
    destinations, unspent = como_cards._visage_flee_options(m, warrior, como)
    assert unspent == 0
    assert Coords(5, 5) not in destinations
    assert all(m.distance_between(Coords(3, 5), c) == 3 for c in destinations), destinations
    # Next to the east edge only 1 space is possible: 2 unspent, so 2 health lost.
    s, m, como, warrior = _visage_setup(3)
    m.move_figure(como, Coords(8, 5))
    m.move_figure(warrior, Coords(9, 5))
    destinations, unspent = como_cards._visage_flee_options(m, warrior, como)
    assert unspent == 2, (unspent, destinations)
    assert all(m.distance_between(Coords(9, 5), c) == 1 for c in destinations), destinations
    print("✓ test_flee_counts_distance_not_move_spent")


def test_regular_move_round_lava_needs_the_move():
    """H L L A as a normal move: 3 move goes through both lava squares, 4 goes around."""
    from map import Map
    from encounters.encounter_base import EncounterBase
    from heroes.hero import Hero
    from heroes.hero_archetypes import hero_archetypes
    from api.game_controller import GameController

    class Empty(EncounterBase):
        def setup_map(self, m): pass
        def get_deployment_zone(self): return []
    for move, expected in ((3, {'move_cost': 3, 'hazard_damage': 2}), (4, {'move_cost': 4, 'hazard_damage': 0})):
        m = Map(Empty())
        hero = Hero(hero_archetypes[0])
        hero.figure.base_move = move
        m.add_figure(hero.figure, Coords(2, 5))
        for c in (Coords(3, 5), Coords(4, 5)):
            m.add_figure(Figure("LAVA", FigureType.MARKER, hazard_damage=1), c)
        controller = GameController(m, [hero])
        controller.hero_move(hero)
        assert controller.pending_interaction['move_paths']['5,5'] == expected, (move, controller.pending_interaction['move_paths']['5,5'])
        hp = hero.figure.current_health
        with forced_rolls(1):
            controller.resolve_selection(5, 5)
        assert hero.figure.current_health == hp - expected['hazard_damage']
    print("✓ test_regular_move_round_lava_needs_the_move")


if __name__ == "__main__":
    test_vanish_through_lava_hurts_and_is_previewed()
    test_visage_flee_preview_shows_lava()
    test_walks_around_lava_when_it_has_the_move()
    test_pathing_matches_brute_force()
    test_flee_goes_straight_through_lava()
    test_flee_counts_distance_not_move_spent()
    test_regular_move_round_lava_needs_the_move()
    print("\n🎉 All hazard move tests passed!")
