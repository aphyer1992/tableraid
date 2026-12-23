#!/usr/bin/env python3
"""
Tests for overtime: after the boss is beaten the player may keep fighting for damage
milestones (boss max health, then every 50 more: 150, 200, ... for a 100 HP boss).

Run with:  python test_overtime.py
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

os.environ.setdefault('TABLERAID_LOG_DIR', 'off')

from api.game_session import GameSession
from api.serializers import serialize_session
from figure import FigureType


def make_session(allow_overtime=True, encounter='sael'):
    s = GameSession(allow_overtime=allow_overtime)
    s.log_dir = 'off'
    s.start_simple(encounter, ['Warrior', 'Ranger'])
    for c in list(s.placement_zone)[:len(s.placement_queue)]:
        s.action_place_hero(c.x, c.y)
    assert s.phase == 'hero_turn'
    return s


def boss(s):
    return s.map.get_figures_by_type(FigureType.BOSS)[0]


def test_without_overtime_boss_dies():
    """Headless sessions (playtest sim) keep the old behaviour: the kill ends the fight."""
    s = make_session(allow_overtime=False)
    b = boss(s)
    b.lose_health(b.max_health + 5)
    assert s.phase == 'game_over'
    assert s.victory
    assert not s.map.get_figures_by_type(FigureType.BOSS)
    print("✓ test_without_overtime_boss_dies")


def test_victory_pauses_for_choice():
    s = make_session()
    b = boss(s)
    b.lose_health(b.max_health + 7)  # overkill carries over
    assert s.phase == 'victory', s.phase
    assert b in s.map.figures, "boss stays on the board"
    assert b.current_health == -7
    r = serialize_session(s)['fight_result']
    assert r['victory'] and r['awaiting_choice'] and not r['overtime']
    assert r['boss_damage'] == 107 and r['milestone'] == 100 and r['next_milestone'] == 150, r
    # can't undo / restart out of a won fight
    for fn in (s.action_undo, s.action_restart_round, s.action_end_turn):
        try:
            fn()
            assert False, f"{fn.__name__} should be refused"
        except ValueError:
            pass
    print("✓ test_victory_pauses_for_choice")


def test_end_fight_at_victory():
    s = make_session()
    b = boss(s)
    b.lose_health(b.max_health)
    s.action_end_fight()
    assert s.phase == 'game_over' and s.victory and not s.overtime
    print("✓ test_end_fight_at_victory")


def test_overtime_milestones():
    s = make_session()
    b = boss(s)
    b.lose_health(b.max_health)
    s.action_continue_fight()
    assert s.phase == 'hero_turn' and s.overtime
    b.lose_health(49)
    assert s.damage_milestone() == 100 and s.next_damage_milestone() == 150
    assert s.phase == 'hero_turn', "further damage doesn't pause again"
    b.lose_health(1)
    assert s.damage_milestone() == 150 and s.next_damage_milestone() == 200
    b.heal(20)  # healing doesn't take a reached milestone away
    assert s.boss_damage() == 150
    b.lose_health(75)
    assert s.boss_damage() == 205 and s.damage_milestone() == 200
    # the fight keeps going through enemy turns
    s.action_end_turn()
    assert s.phase in ('hero_turn', 'enemy_turn', 'game_over'), s.phase
    if s.phase != 'game_over':
        s.controller.pending_interaction = None
        s.phase = 'hero_turn'
        s.action_end_fight()
    assert s.phase == 'game_over' and s.victory
    print("✓ test_overtime_milestones")


def test_heroes_dying_in_overtime_is_still_a_win():
    s = make_session()
    b = boss(s)
    b.lose_health(b.max_health + 60)
    s.action_continue_fight()
    for h in s.heroes:
        h.figure.lose_health(h.figure.current_health)
    assert s.phase == 'game_over' and s.victory
    assert s.damage_milestone() == 150
    print("✓ test_heroes_dying_in_overtime_is_still_a_win")


def test_undo_in_overtime_reverts_damage():
    s = make_session()
    b = boss(s)
    b.lose_health(b.max_health)
    s.action_continue_fight()
    s.undo_stack.append(s._take_snapshot())
    boss(s).lose_health(60)
    assert s.damage_milestone() == 150
    s.action_undo()
    assert s.boss_damage() == 100 and s.phase == 'hero_turn' and s.victory
    print("✓ test_undo_in_overtime_reverts_damage")


def test_campaign_records_overtime():
    from api.campaign_session import CampaignSession
    cs = CampaignSession()
    cs.create(['Warrior', 'Ranger'])
    cs.select_party([r['hero_id'] for r in cs.roster])
    cs.start_fight()
    f = cs.current_fight
    for c in list(f.placement_zone)[:len(f.placement_queue)]:
        f.action_place_hero(c.x, c.y)
    b = boss(f)
    b.lose_health(b.max_health + 55)
    assert f.phase == 'victory'
    f.action_continue_fight()
    f.action_end_fight()
    cs.handle_fight_outcome()
    assert cs.phase == 'loot', cs.phase
    assert 'milestone 150' in cs.log[-1], cs.log[-1]
    print("✓ test_campaign_records_overtime")


if __name__ == "__main__":
    test_without_overtime_boss_dies()
    test_victory_pauses_for_choice()
    test_end_fight_at_victory()
    test_overtime_milestones()
    test_heroes_dying_in_overtime_is_still_a_win()
    test_undo_in_overtime_reverts_damage()
    test_campaign_records_overtime()
    print("All overtime tests passed.")
