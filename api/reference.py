"""
The game's rules as data: hero classes, conditions, the encyclopedia of bosses' cards and loot,
and the numbers the How to Play guide quotes. Everything here is read from the code that uses
it, so a balance change shows up in the guide by itself.
"""

import random

from api.campaign_session import (BASE_LOOT_ROLLS, BOSS_LOOT_TABLES, CAMPAIGN_FIGHTS, CRAFTABLE_ITEMS,
                                  fight_is_built)
from api.duo_campaign import BASE_LOOT_ROLLS as DUO_BASE_LOOT_ROLLS, CRAFTED_PER_WEEK as DUO_CRAFTED_PER_WEEK
from api.game_session import DUO_MILESTONES_PER_HEALTH_BAR, ENCOUNTER_REGISTRY, MAX_PARTY_SIZE, OVERTIME_MILESTONE_STEP, get_encounter_display_name
from encounters.encounter_base import DUO
from effects_display import EFFECTS_DISPLAY
from heroes.hero import Hero
from heroes.hero_archetypes import hero_archetypes


def _ability(ability):
    return {
        'name': ability.name,
        'description': ability.description,
        'energy_cost': ability.energy_cost,
        'variable_cost': ability.variable_cost,
        'move_cost': ability.move_cost,
        'attack_cost': ability.attack_cost,
        'passive': ability.passive,
        'usable_off_turn': ability.usable_off_turn,
        'hotkey': ability.hotkey,
    }


def _hero_class(archetype):
    return {
        'name': archetype['name'],
        'max_health': archetype['max_health'],
        'stats': {
            'physical_def': archetype['physical_def'],
            'elemental_def': archetype['elemental_def'],
            'base_move': archetype['move'],
            'move': archetype['move'],
            'attack': {'physical': archetype['physical_dmg'], 'elemental': archetype['elemental_dmg'],
                       'range': archetype['attack_range'], 'note': None},
            'targeting_priority': 0,
        },
        'abilities': [_ability(a) for a in archetype['abilities']],
        'pet': _hero_class(archetype['pet']) if archetype.get('pet') else None,
    }


def _boss_cards(encounter_class, mode):
    # Building an encounter shuffles its deck: leave the dice as they were
    state = random.getstate()
    try:
        sections = encounter_class(mode=mode).get_card_reference()
    finally:
        random.setstate(state)
    return [{'title': s['title'], 'note': s['note'],
             'cards': [{'name': c['name'], 'text': c['text'], 'copies': c.get('copies', 1)} for c in s['cards']]}
            for s in sections]


def _bosses():
    """Every fight that can be played, in campaign order and then the ones outside the campaign."""
    names = {f['id']: f['name'] for f in CAMPAIGN_FIGHTS}
    ids = [i for i in names if i in ENCOUNTER_REGISTRY] + [i for i in ENCOUNTER_REGISTRY if i not in names]
    return [{
        'id': i,
        'name': names.get(i) or get_encounter_display_name(i),
        'in_campaign': i in names,
        'tutorial': ENCOUNTER_REGISTRY[i].TUTORIAL,
        'unfinished': (getattr(ENCOUNTER_REGISTRY[i], 'PLACEHOLDER', False)
                       or getattr(ENCOUNTER_REGISTRY[i], 'IN_PROGRESS', False)
                       or ENCOUNTER_REGISTRY[i].EXPERIMENTAL),
        'cards': {mode: _boss_cards(ENCOUNTER_REGISTRY[i], mode) for mode in ENCOUNTER_REGISTRY[i].MODES + ENCOUNTER_REGISTRY[i].DUO_MODES},
        'loot': BOSS_LOOT_TABLES.get(i, []),
    } for i in ids]


def game_reference() -> dict:
    return {
        'hero_classes': [_hero_class(a) for a in hero_archetypes],
        'conditions': [
            {'key': key, 'name': d['name'], 'icon': d['icon'], 'description': d['description']}
            for key, d in EFFECTS_DISPLAY.items() if d['is_condition']
        ],
        'rules': {
            'max_energy': Hero(hero_archetypes[0]).max_energy,
            'max_party_size': MAX_PARTY_SIZE,
            'milestone_step': OVERTIME_MILESTONE_STEP,
            'base_loot_rolls': BASE_LOOT_ROLLS,
            'duo_base_loot_rolls': DUO_BASE_LOOT_ROLLS,
            'duo_crafted_per_week': DUO_CRAFTED_PER_WEEK,
            'duo_milestone_percent': 100 // DUO_MILESTONES_PER_HEALTH_BAR,
        },
        'campaign_fights': [
            {'id': f['id'], 'name': f['name'], 'modes': [m for m in f['modes'] if m != DUO],
             'built': fight_is_built(f), 'duo_built': fight_is_built(f, DUO),
             'final': f.get('final', False)}
            for f in CAMPAIGN_FIGHTS
        ],
        'bosses': _bosses(),
        'craftable_items': list(CRAFTABLE_ITEMS),
    }
