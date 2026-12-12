#!/usr/bin/env python3
"""
Regression tests for Undo / Restart Round (game_state_snapshot.py).

The snapshot deep-copies the whole fight, so these check the things the old
field-by-field snapshot got wrong: minions killed this round coming back,
event listeners (closures) being reverted and rebound to the restored
figures, and restoring the same snapshot more than once.

Run with:  python test_restart.py
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from api.game_session import GameSession
from figure import FigureType
from game_events import GameEvent
from encounters.card_effects_sael import sael_frozen_servants, sael_frost_tomb


def make_fight_with_elementals_and_tomb():
    """Sa'el fight, heroes placed, with two Frost Elementals and a Frost Tomb
    already on the board at the start of the round (the baseline)."""
    s = GameSession()
    s.start_simple('sael', ['Warrior', 'Ranger'])
    zone = list(s.placement_zone)
    for coords in zone[:2]:
        s.action_place_hero(coords.x, coords.y)
    sael = s.map.get_figures_by_type(FigureType.BOSS)[0]
    sael_frozen_servants(s.map, sael)
    sael_frost_tomb(s.map, sael)
    for h in s.heroes:  # the two card effects also ran Sa'el's basic attack; top heroes up so none die mid-test
        h.figure.current_health = h.figure.max_health
    s.undo_stack = [s._take_snapshot()]  # treat this as the round-start baseline
    return s


def minions(s, name):
    return [f for f in s.map.figures if f.name == name]


def entombed_hero(s):
    return next(h for h in s.heroes if h.figure.get_effect('entombed'))


def test_killed_elemental_reappears_on_restart():
    s = make_fight_with_elementals_and_tomb()
    elementals = minions(s, 'Frost Elemental')
    assert len(elementals) == 2
    elementals[0].lose_health(elementals[0].current_health)
    assert len(minions(s, 'Frost Elemental')) == 1

    s.action_restart_round()

    restored = minions(s, 'Frost Elemental')
    assert len(restored) == 2, f"expected 2 elementals after restart, got {len(restored)}"
    assert all(e.current_health == e.max_health for e in restored)
    assert all(e.map is s.map for e in restored)
    print("✓ test_killed_elemental_reappears_on_restart")


def test_destroyed_tomb_and_its_listeners_restored():
    s = make_fight_with_elementals_and_tomb()
    hero = entombed_hero(s)
    tomb = minions(s, 'Frost Tomb')[0]

    tomb.lose_health(tomb.current_health)  # frees the hero, deregisters tomb listeners
    assert not hero.figure.get_effect('entombed')
    assert hero.can_activate

    s.action_restart_round()

    hero = entombed_hero(s)  # hero objects are fresh copies now
    assert not hero.can_activate
    assert len(minions(s, 'Frost Tomb')) == 1

    # The tomb's HERO_TURN_START listener must be back, and its closure must
    # point at the *restored* hero/map, not the stale pre-restart objects.
    # (Record DAMAGE_TAKEN rather than checking HP, since defense rolls can block the 1 damage.)
    restored_tomb = minions(s, 'Frost Tomb')[0]
    hits = []
    s.map.events.register(GameEvent.DAMAGE_TAKEN, lambda figure, damage_source, **_: hits.append((figure, damage_source)))
    s.map.events.trigger(GameEvent.HERO_TURN_START)
    assert any(f is hero.figure and src is restored_tomb for f, src in hits), \
        "restored tomb listener didn't hit the restored hero"

    # And destroying the restored tomb frees the restored hero.
    restored_tomb.lose_health(restored_tomb.current_health)
    assert hero.can_activate
    print("✓ test_destroyed_tomb_and_its_listeners_restored")


def test_restart_twice():
    s = make_fight_with_elementals_and_tomb()
    for _ in range(2):
        for e in minions(s, 'Frost Elemental'):
            e.lose_health(e.current_health)
        assert not minions(s, 'Frost Elemental')
        s.action_restart_round()
        assert len(minions(s, 'Frost Elemental')) == 2
    print("✓ test_restart_twice")


def test_undo_restores_killed_minion():
    s = make_fight_with_elementals_and_tomb()
    s.undo_stack.append(s._take_snapshot())  # as an action would
    e = minions(s, 'Frost Elemental')[0]
    e.lose_health(e.current_health)
    s.action_undo()
    assert len(minions(s, 'Frost Elemental')) == 2
    assert len(s.undo_stack) == 1
    print("✓ test_undo_restores_killed_minion")


def test_session_listener_still_live_after_restart():
    """GameSession's win/loss listener closes over the session; it must keep
    pointing at the live session (pinned), not a copy of it."""
    s = make_fight_with_elementals_and_tomb()
    s.action_restart_round()
    boss = s.map.get_figures_by_type(FigureType.BOSS)[0]
    s.map.remove_figure(boss)
    assert s.phase == 'game_over', "victory check didn't fire on the live session after restart"
    print("✓ test_session_listener_still_live_after_restart")


def test_restart_restores_rng():
    # Each fight runs on its own RNG stream (session.rng_state, swapped in around
    # every action), so check that stream: restarting puts it back to the
    # round-start state, so the same dice come up again.
    import random
    s = make_fight_with_elementals_and_tomb()
    baseline = s.undo_stack[0].rng_state
    random.setstate(s.rng_state); random.random()  # consume some of the fight's stream
    s.rng_state = random.getstate()
    s.action_restart_round()
    assert s.rng_state == baseline
    print("✓ test_restart_restores_rng")


if __name__ == "__main__":
    test_killed_elemental_reappears_on_restart()
    test_destroyed_tomb_and_its_listeners_restored()
    test_restart_twice()
    test_undo_restores_killed_minion()
    test_session_listener_still_live_after_restart()
    test_restart_restores_rng()
    print("\n🎉 All restart tests passed!")
