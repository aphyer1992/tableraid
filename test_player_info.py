#!/usr/bin/env python3
"""
Tests for what the game tells players: hover explanations and the How to Play guide's data.

Run with:  python test_player_info.py
"""

import json
import random
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from api.game_session import GameSession, ENCOUNTER_REGISTRY
from api.reference import game_reference
from api.serializers import serialize_session
from effects_display import EFFECTS_DISPLAY
from figure import FigureType
from game_conditions import Condition
from heroes.hero_archetypes import hero_archetypes
from items import ITEM_REGISTRY


def start(encounter, heroes=('Warrior', 'Mage'), mode='normal', items=None):
    s = GameSession(allow_overtime=True)
    s.start_simple(encounter, list(heroes), mode=mode, items=items)
    for coords in list(s.placement_zone)[:len(s.placement_queue)]:
        s.action_place_hero(coords.x, coords.y)
    return s


def end_turn(s):
    s.action_end_turn()
    while s.controller.pending_interaction:
        choice = s.controller.pending_interaction['valid_choices'][0]
        s.action_select(choice['x'], choice['y'])


def hero_state(s, name):
    return next(h for h in serialize_session(s)['heroes'] if h['name'] == name)


def test_conditions_explained():
    for condition in Condition:
        assert EFFECTS_DISPLAY[condition.value]['description'], condition
    assert {c['key'] for c in game_reference()['conditions']} == {c.value for c in Condition}
    print("✓ test_conditions_explained")


def test_reference_matches_heroes():
    reference = json.loads(json.dumps(game_reference()))
    assert [h['name'] for h in reference['hero_classes']] == [a['name'] for a in hero_archetypes]
    for shown, archetype in zip(reference['hero_classes'], hero_archetypes):
        assert shown['stats']['physical_def'] == archetype['physical_def']
        assert shown['stats']['attack']['range'] == archetype['attack_range']
        assert [a['description'] for a in shown['abilities']] == [a.description for a in archetype['abilities']]
    print("✓ test_reference_matches_heroes")


def test_every_fight_explains_itself():
    """Every fight, in every mode, serializes for several rounds, and its boss has notes."""
    for encounter, cls in ENCOUNTER_REGISTRY.items():
        for mode in cls.MODES:
            s = start(encounter, mode=mode)
            for figure in s.map.get_figures_by_type(FigureType.HERO):
                figure.max_health = figure.current_health = 500
            for _ in range(12):
                if s.phase != 'hero_turn':
                    break
                end_turn(s)
                state = json.loads(json.dumps(serialize_session(s)))
                for boss in s.map.get_figures_by_type(FigureType.BOSS):
                    if encounter != 'across':
                        assert state['figure_notes'][str(boss.id)], (encounter, mode)
    print("✓ test_every_fight_explains_itself")


def test_shown_attack_is_the_real_one():
    """Comorragh's shown attack follows his form, and is what he actually rolls."""
    s = start('como', heroes=['Warrior'])
    boss = s.map.get_figures_by_type(FigureType.BOSS)[0]
    hero = s.heroes[0].figure
    hero.max_health = hero.current_health = 500
    from encounters.card_effects_como import como_basic_action, como_form_swap
    from game_events import GameEvent
    dealt = []
    s.map.events.register(GameEvent.DAMAGE_TAKEN, lambda damage_dealt, damage_source=None, **kwargs:
                          dealt.append(damage_dealt) if damage_source is boss else None)
    for _ in range(2):
        for _ in range(5):  # give him time to walk over
            como_basic_action(s.map, boss, s.map.encounter)
        shown = s.map.encounter.get_figure_attack(boss)
        assert dealt and dealt[-1] == {'physical': shown['physical'], 'elemental': shown['elemental']}
        como_form_swap(s.map)
    print("✓ test_shown_attack_is_the_real_one")


def test_ability_blockers():
    s = start('sael')
    fireball = next(a for a in s._get_hero('Mage').abilities if a.name == 'Fireball')
    assert 'activate' in fireball.cast_blocker()
    s.action_activate_hero('Mage')
    assert fireball.cast_blocker() is None and fireball.is_castable()
    s._get_hero('Mage').current_energy = 1
    assert 'energy' in fireball.cast_blocker() and not fireball.is_castable()
    s._get_hero('Mage').current_energy = 5
    s._get_hero('Mage').attack_available = False
    assert 'Attack' in fireball.cast_blocker()
    for hero in serialize_session(s)['heroes']:
        for ability in hero['abilities']:
            assert ability['is_castable'] == (ability['cast_blocker'] is None)
    print("✓ test_ability_blockers")


def test_live_stats_and_items():
    s = start('sael', items=[['frozen_crown'], []])
    assert [i['name'] for i in hero_state(s, 'Warrior')['items']] == ['Frozen Crown']
    warrior = s._get_hero('Warrior')
    before = hero_state(s, 'Warrior')['stats']['physical_def']
    s.action_activate_hero('Warrior')
    s.action_cast_ability('Warrior', next(i for i, a in enumerate(warrior.abilities) if a.name == 'Bastion'))
    assert hero_state(s, 'Warrior')['stats']['physical_def'] == before - 1
    s._get_hero('Warrior').figure.add_condition(Condition.SLOWED, 1)
    assert hero_state(s, 'Warrior')['stats']['move'] == 1
    print("✓ test_live_stats_and_items")


def test_encyclopedia():
    reference = json.loads(json.dumps(game_reference()))
    bosses = {b['id']: b for b in reference['bosses']}
    assert set(bosses) == set(ENCOUNTER_REGISTRY)
    for boss_id, cls in ENCOUNTER_REGISTRY.items():
        assert list(bosses[boss_id]['cards']) == list(cls.MODES + cls.DUO_MODES)
        assert all(i in ITEM_REGISTRY for i in bosses[boss_id]['loot'])

    def text(boss_id, mode, name):
        return next(c['text'] for s in bosses[boss_id]['cards'][mode] for c in s['cards'] if c['name'] == name)
    assert '10 Shield' in text('sael', 'normal', 'Storm Shield') and '15 Shield' in text('sael', 'heroic', 'Storm Shield')
    assert '5 Physical' in text('como', 'normal', 'Form of the Champion')
    assert '7 Physical' in text('como', 'heroic', 'Form of the Champion')
    print("✓ test_encyclopedia")


def test_encyclopedia_lists_every_card_played():
    """Any card a fight shows is in the encyclopedia with the same words, and looking it up
    doesn't touch the dice."""
    bosses = {b['id']: b for b in game_reference()['bosses']}
    for boss_id in ('sael', 'como', 'aveliss'):
        for mode in ENCOUNTER_REGISTRY[boss_id].MODES:
            listed = {(c['name'], c['text']) for s in bosses[boss_id]['cards'][mode] for c in s['cards']}
            encounter = ENCOUNTER_REGISTRY[boss_id](mode=mode)
            for _ in range(20):
                assert (encounter.next_card['name'], encounter.next_card['text']) in listed
                encounter.get_next_card()
    state = random.getstate()
    game_reference()
    assert random.getstate() == state
    print("✓ test_encyclopedia_lists_every_card_played")


if __name__ == "__main__":
    test_encyclopedia()
    test_encyclopedia_lists_every_card_played()
    test_conditions_explained()
    test_reference_matches_heroes()
    test_every_fight_explains_itself()
    test_shown_attack_is_the_real_one()
    test_ability_blockers()
    test_live_stats_and_items()
    print("\nAll player info tests passed!")
