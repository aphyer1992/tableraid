#!/usr/bin/env python3
"""
Checks for the playtest harness. Plain script like the repo's other tests:

    python -m playtest.test_playtest
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from playtest.sim import PlaytestGame, play, replay  # noqa: E402
from playtest.agents import AGENTS  # noqa: E402
from map import Map  # noqa: E402

PARTY = ['Warrior', 'Paladin', 'Rogue', 'Ranger', 'Mage', 'Priest']


def test_fast_distance_matches_bfs():
    """Map.distance_between's closed-form fast path (no impassables) must equal
    the engine's BFS on every pair of squares, on every encounter's board."""
    for enc in ('sael', 'como', 'across'):
        game = PlaytestGame(enc, ['Warrior'], seed=0)
        m = game.map
        for a in m.squares:
            visited = m.bfs(a)
            for b in m.squares:
                assert m.distance_between(a, b) == visited.get(b, float('inf')), (enc, a, b)
    print("ok  fast distance == BFS distance on all square pairs")


def test_replay_is_deterministic():
    for enc in ('sael', 'como'):
        game = play(PlaytestGame(enc, PARTY, seed=7, max_rounds=8), AGENTS['balanced'](7))
        again = replay(enc, PARTY, 7, game.history, max_rounds=8)
        assert again.summary() == game.summary(), (enc, again.summary(), game.summary())
        assert again.hp_table() == game.hp_table()
    print("ok  replaying a game's action list reproduces it exactly")


def test_every_agent_finishes_a_game():
    for enc in ('sael', 'como', 'across'):
        for name in AGENTS:
            game = play(PlaytestGame(enc, PARTY, seed=3, max_rounds=6), AGENTS[name](3))
            assert game.result in ('victory', 'defeat', 'timeout'), (enc, name, game.result, game.error)
    print("ok  every agent plays every encounter to an end state")


def test_legal_actions_all_apply():
    """Every action the harness offers at the start of a turn is accepted."""
    for enc in ('sael', 'como'):
        base = play(PlaytestGame(enc, PARTY, seed=11, max_rounds=2), AGENTS['balanced'](11))
        prefix = base.history[:len(PARTY)]  # placements only
        probe = replay(enc, PARTY, 11, prefix)
        for action in probe.legal_actions():
            g = replay(enc, PARTY, 11, prefix)
            g.apply(action)
            assert g.result != 'error', (enc, action.key, g.error)
    print("ok  every offered first action applies cleanly")


def test_cancel_refunds_the_action():
    """Cancelling a cast puts the fight back to just before it, and the game still replays."""
    base = play(PlaytestGame('sael', PARTY, seed=11, max_rounds=2), AGENTS['balanced'](11))
    game = replay('sael', PARTY, 11, base.history[:len(PARTY)] + ['activate:Priest'])
    priest = game.hero_by_name('Priest')
    before = (priest.current_energy, priest.move_available, priest.attack_available, game.hp_table(), list(game.history))
    cast = next(a for a in game.legal_actions() if a.kind == 'cast' and 'Renew' in a.label)
    game.apply(cast)
    assert game.pending is not None
    game.apply('cancel')
    priest = game.hero_by_name('Priest')
    assert game.result is None and game.pending is None, game.error
    assert before == (priest.current_energy, priest.move_available, priest.attack_available, game.hp_table(), game.history)
    assert cast.key in {a.key for a in game.legal_actions()}
    print("ok  cancelling refunds the action")


if __name__ == '__main__':
    test_fast_distance_matches_bfs()
    test_replay_is_deterministic()
    test_every_agent_finishes_a_game()
    test_legal_actions_all_apply()
    test_cancel_refunds_the_action()
    print("all playtest checks passed")
