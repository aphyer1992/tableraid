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
from game_events import GameEvent
from game_targeting import TargetingContext
import encounters.card_effects_sael as sael_cards
import encounters.card_effects_como as como_cards
import encounters.card_effects_across as across_cards
from encounters.encounter_across import CharrMinionType
from encounters.encounter_como import como_special_cards
from encounters.encounter_sael import EncounterSael
from encounters.minions_across import activate_ash_walkers
from heroes.ability_effects import mage_fire_nova, warlock_drain_life, warlock_summon_voidwalker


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
        assert serialize_figure(terrain, m)['show_health'] is False
    assert serialize_figure(hero_fig(s, 'Warrior'), m)['show_health'] is True
    assert serialize_figure(m.get_figures_by_type(FigureType.BOSS)[0], m)['show_health'] is True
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


def test_eye_of_the_storm_biting_cold_kill():
    """The knockback has nobody to move if the Biting Cold it set off killed the hero. The
    others are still hit."""
    for mode in ('normal', 'heroic', 'duo'):
        s = GameSession()
        s.log_dir = 'off'
        party = ['Warrior', 'Mage', 'Priest', 'Rogue', 'Ranger']
        s.start_simple('sael', party * (2 if mode == 'duo' else 1), mode=mode)
        while s.placement_queue:
            s.action_place_hero(s.placement_zone[0].x, s.placement_zone[0].y)
        m = s.map
        sael = m.get_figures_by_type(FigureType.BOSS)[0]
        warrior, others = s.heroes[0].figure, [h.figure for h in s.heroes[1:]]
        warrior.current_health = 1
        for other in others:
            other.current_health = other.max_health = 50
        with patched(sael_cards, 'sael_basic_action', lambda *a: None), forced_rolls(1):
            sael_cards.sael_eye_of_the_storm(m, sael)
        assert warrior not in m.figures, f"{mode}: Biting Cold should have killed the Warrior"
        assert all(f in m.figures and f.current_health < 50 for f in others), f"{mode}: everyone else is hit too"
    print("✓ test_eye_of_the_storm_biting_cold_kill")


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


# ---------------------------------------------------------------------------
# Effects that carry on after a hero they involve has died
# ---------------------------------------------------------------------------

def across_session(heroes, spots):
    """Across the Wall with an empty board except for the heroes, and no card in play."""
    s = started_session('across', heroes, spots)
    for minion in s.map.get_figures_by_type(FigureType.MINION):
        s.map.remove_figure(minion)
    return s


def test_burn_kill_stops_bleed():
    """A hero killed by Burning isn't hit by their Bleed as well."""
    s = started_session('sael', ['Warrior', 'Mage'], [Coords(1, 1), Coords(9, 1)])
    m = s.map
    warrior = hero_fig(s, 'Warrior')
    warrior.current_health = 1
    warrior.conditions = {Condition.BURN.value: 3, Condition.BLEED.value: 3}
    hits = []
    m.events.register('damage_taken', lambda damage_source, **kwargs: hits.append(damage_source))
    with forced_rolls(1):
        m.end_hero_turn()
    assert warrior not in m.figures
    assert hits == ["Burning condition"], hits
    print("✓ test_burn_kill_stops_bleed")


def test_incendiary_bonds_kills_its_target_first():
    """The bonds still hit the heroes around a target who dies to them."""
    s = across_session(['Warrior', 'Mage'], [Coords(4, 4), Coords(5, 4)])
    m = s.map
    warrior, mage = hero_fig(s, 'Warrior'), hero_fig(s, 'Mage')
    boss = Figure("Bonfazz Burntfur", FigureType.BOSS, health=50)
    m.add_figure(boss, Coords(10, 9))
    with patched(random, 'choice', lambda options: warrior):
        across_cards.boss_incendiary_bonds(m, boss)
    warrior.current_health = 1
    hp = mage.current_health
    with forced_rolls(1):
        m.events.trigger('boss_turn_start')
    assert warrior not in m.figures
    assert mage.current_health == hp - 3 and mage.get_condition(Condition.BURN) == 3
    print("✓ test_incendiary_bonds_kills_its_target_first")


def test_suffering_splash_after_target_dies():
    """An Ash Walker's Suffering splash is centred on where its target stood, even if they died."""
    s = across_session(['Warrior', 'Mage'], [Coords(4, 4), Coords(6, 4)])
    m = s.map
    warrior, mage = hero_fig(s, 'Warrior'), hero_fig(s, 'Mage')
    kind = CharrMinionType.ASH_WALKER
    m.encounter.spawn_minion(m, kind, Coords(2, 5))
    across_cards.across_suffering(m)
    warrior.current_health = 1
    hp = mage.current_health
    with forced_rolls(1):
        activate_ash_walkers(m.encounter, m, kind.value)
    assert warrior not in m.figures
    assert mage.current_health == hp - 3
    print("✓ test_suffering_splash_after_target_dies")


def test_riposte_kills_attacker_mid_attack():
    """Fire Nova hits two Blade Storms, and the first one's Riposte kills the Mage. Drain Life
    doesn't heal a Warlock who died to it."""
    kind = CharrMinionType.BLADE_STORM
    s = across_session(['Mage'], [Coords(4, 4)])
    m, mage = s.map, hero_fig(s, 'Mage')
    storms = [m.encounter.spawn_minion(m, kind, c) for c in (Coords(4, 5), Coords(5, 4))]
    across_cards.across_riposte(m)
    across_cards.across_whirling_defense(m)
    mage.current_health = 1
    with forced_rolls(1):
        mage_fire_nova(mage, 2, ui=s.controller)
    assert mage not in m.figures
    assert all(storm.current_health == 8 for storm in storms), "the whole blast still lands"

    s = across_session(['Warlock', 'Warrior'], [Coords(4, 4), Coords(1, 1), Coords(9, 1)])
    m, warlock = s.map, hero_fig(s, 'Warlock')
    m.encounter.spawn_minion(m, kind, Coords(4, 5))
    across_cards.across_riposte(m)
    warlock.current_health = 1
    with forced_rolls(1):
        warlock_drain_life(warlock, 1, ui=s.controller)
        s.controller.resolve_selection(4, 5)
    assert warlock not in m.figures and warlock.current_health == 0
    print("✓ test_riposte_kills_attacker_mid_attack")


def test_two_ignite_arrows_after_target_dies():
    """Once Ignite Arrows has been played twice, the first explosion can kill the target of the second."""
    s = across_session(['Warrior', 'Mage'], [Coords(4, 4), Coords(9, 1)])
    m, warrior = s.map, hero_fig(s, 'Warrior')
    stalker = m.encounter.spawn_minion(m, CharrMinionType.STALKER, Coords(4, 7))
    across_cards.across_ignite_arrows(m)
    across_cards.across_ignite_arrows(m)
    warrior.current_health = 1
    with forced_rolls(1):
        m.deal_damage(stalker, warrior, physical_damage=1, elemental_damage=0)
    assert warrior not in m.figures
    print("✓ test_two_ignite_arrows_after_target_dies")


def test_voidwalker_killed_in_frost_tomb_comes_back_targetable():
    s = started_session('sael', ['Warlock', 'Mage'], [Coords(1, 1)])
    m = s.map
    warlock = hero_fig(s, 'Warlock')
    pet = warlock.hero.pets[0].figure
    sael_cards.entomb(m, pet)
    pet.lose_health(pet.current_health)
    assert pet not in m.figures and not m.get_figures_by_name("Frost Tomb")
    warlock_summon_voidwalker(warlock, 1, ui=s.controller)
    square = s.controller.pending_interaction['valid_choices'][0]
    s.controller.resolve_selection(square['x'], square['y'])
    assert pet in m.figures
    assert pet.targeting_parameters[TargetingContext.ENEMY_TARGETABLE]
    assert pet.targeting_parameters[TargetingContext.AOE_ABILITY_HITTABLE]
    print("✓ test_voidwalker_killed_in_frost_tomb_comes_back_targetable")


def test_entombed_heroes_ignore_sael_attacks():
    """Nothing Sa'el, her elementals or the blizzard does reaches a hero in a Frost Tomb, in any mode."""
    party = ['Warrior', 'Paladin', 'Rogue', 'Ranger', 'Mage']
    for mode, heroes in (('normal', party), ('heroic', party), ('duo', party + [f'{h} 2' for h in party])):
        for card in EncounterSael(mode).card_list:
            s = GameSession()
            s.log_dir = 'off'
            s.start('sael', [(h.removesuffix(' 2'), h) for h in heroes], seed=1, mode=mode)
            zone = list(s.placement_zone)
            while s.placement_queue:
                c = zone.pop(0)
                s.action_place_hero(c.x, c.y)
            m = s.map
            warrior, mage = hero_fig(s, 'Warrior'), hero_fig(s, 'Mage')
            m.move_figure(warrior, Coords(4, 5))  # next to her, and the only one in reach
            m.move_figure(mage, Coords(5, 3))  # within 2
            sael_cards.entomb(m, warrior)
            hits = []
            m.events.register(GameEvent.DAMAGE_TAKEN, lambda figure, damage_source, **kwargs: hits.append((figure, damage_source)))
            m.add_figure(Figure("Frost Elemental", FigureType.MINION, health=5, move=1, physical_dmg=1), Coords(3, 5))
            m.encounter.next_card = card
            square = warrior.position
            with forced_rolls(4):  # blocks everything, so that nobody dies
                m.encounter.perform_boss_turn()
                m.events.trigger(GameEvent.BOSS_TURN_START)  # Ice Collapse lands, Storm Shield pulses again
            context = f"{mode}: {card['name']}"
            sources = {getattr(source, 'name', source) for figure, source in hits if figure is warrior}
            assert sources == {'Frost Tomb'}, f"{context}: {sources}"  # the tomb's own damage
            assert warrior.position == square, context
            assert set(warrior.conditions) == {'Stunned'}, f"{context}: {warrior.conditions}"
            if card['name'] in ('Whirlwind', 'Storm Shield'):
                assert any(figure is mage for figure, _ in hits), f"{context} still hits everyone else"

    # Once freed, they can be hit again
    s = started_session('sael', ['Warrior', 'Mage'], [Coords(4, 5), Coords(0, 0)])
    m, warrior = s.map, hero_fig(s, 'Warrior')
    sael_cards.entomb(m, warrior)
    tomb = m.get_figures_by_name('Frost Tomb')[0]
    tomb.lose_health(tomb.current_health)
    with forced_rolls(1):
        sael_cards.sael_whirlwind(m, m.get_figures_by_type(FigureType.BOSS)[0])
    assert warrior.current_health == warrior.max_health - 5
    print("✓ test_entombed_heroes_ignore_sael_attacks")


def test_bonfazz_arrives_on_occupied_square():
    """He appears on the nearest empty square, and whoever is on his stays put."""
    s = across_session(['Warrior', 'Mage'], [Coords(10, 5), Coords(1, 1)])
    m, warrior = s.map, hero_fig(s, 'Warrior')
    m.encounter.spawn_boss(m)
    boss = m.get_figures_by_type(FigureType.BOSS)[0]
    assert warrior.position == Coords(10, 5)
    assert m.distance_between(boss.position, Coords(10, 5)) == 1
    print("✓ test_bonfazz_arrives_on_occupied_square")


if __name__ == "__main__":
    test_ice_collapse_hero_dies_on_marker()
    test_frozen_servants_on_occupied_spawns()
    test_biting_cold_can_kill()
    test_biting_cold_on_knockback_only_hits()
    test_biting_cold_proc_is_defended_and_never_chains()
    test_eye_of_the_storm_knocks_back_4_without_health_loss()
    test_eye_of_the_storm_biting_cold_kill()
    test_biting_cold_no_proc_without_counters()
    test_visage_prompts_flee_and_cornered_hero_loses_health()
    test_visage_pauses_enemy_turn_then_starts_round()
    test_champion_pierce_stops_at_range_3()
    test_burn_kill_stops_bleed()
    test_incendiary_bonds_kills_its_target_first()
    test_suffering_splash_after_target_dies()
    test_riposte_kills_attacker_mid_attack()
    test_two_ignite_arrows_after_target_dies()
    test_voidwalker_killed_in_frost_tomb_comes_back_targetable()
    test_entombed_heroes_ignore_sael_attacks()
    test_bonfazz_arrives_on_occupied_square()
    print("\n🎉 All boss card tests passed!")
