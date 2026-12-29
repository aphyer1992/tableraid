#!/usr/bin/env python3
"""
Tests for the one-item-per-slot rule: which of a hero's items they use, and swapping.

Run with:  python test_item_slots.py
"""

import os
import sys
os.environ.setdefault('TABLERAID_SAVE_DIR', 'off')
os.environ.setdefault('TABLERAID_LOG_DIR', 'off')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from api.campaign_serializer import serialize_campaign
from api.campaign_session import CampaignSession
from api.game_session import GameSession
from api.session_store import dump_campaign, dump_fight, load_campaign, load_fight
from items import ITEM_REGISTRY, active_item_ids


def refused(fn, *args):
    try:
        fn(*args)
    except ValueError as e:
        return str(e)
    raise AssertionError(f"{fn.__name__}{args} should have been refused")


def campaign(loot):
    """A campaign at the hub whose Warrior owns `loot`."""
    cs = CampaignSession()
    cs.create(['Warrior', 'Priest'])
    cs.roster[0]['loot'] = list(loot)
    cs.select_party([r['hero_id'] for r in cs.roster])
    return cs


def worn(session, hero='Warrior'):
    return [i.id for i in session._get_hero(hero).items]


def test_latest_item_in_a_slot_wins():
    assert active_item_ids([]) == []
    assert active_item_ids(['frozen_crown', 'storms_eye', 'crown_of_agony']) == ['storms_eye', 'crown_of_agony']
    assert active_item_ids(['crown_of_agony', 'frozen_crown']) == ['frozen_crown']
    assert active_item_ids(['health_potion', 'health_potion']) == ['health_potion']
    # The Pain and Suffering set is two different slots
    assert active_item_ids(['crown_of_agony', 'choker_of_torment']) == ['crown_of_agony', 'choker_of_torment']
    for item_id in ITEM_REGISTRY:
        assert active_item_ids([item_id]) == [item_id]
    print("✓ test_latest_item_in_a_slot_wins")


def test_two_handed_weapon_fills_both_hands():
    assert active_item_ids(['icicle_shards', 'glacial_bulwark']) == ['glacial_bulwark']
    assert active_item_ids(['glacial_bulwark', 'icicle_shards']) == ['icicle_shards']
    print("✓ test_two_handed_weapon_fills_both_hands")


def test_campaign_fight_uses_active_items():
    """An old save whose hero has two chest pieces loads, keeps both, and uses the later one."""
    cs = CampaignSession.from_save(campaign(['robes_of_true_ice', 'enchanted_armor', 'enchanted_armor']).export_save())
    assert len(cs.roster[0]['loot']) == 3
    assert [i['active'] for i in serialize_campaign(cs)['roster'][0]['loot']] == [False, False, True]
    cs.start_fight('normal')
    assert worn(cs.current_fight) == ['enchanted_armor']
    bare = GameSession()
    bare.start_simple('sael', ['Warrior'])
    assert cs.current_fight._get_hero('Warrior').figure.max_health == bare._get_hero('Warrior').figure.max_health + 1
    print("✓ test_campaign_fight_uses_active_items")


def test_new_loot_is_put_on():
    cs = campaign(['robes_of_true_ice'])
    cs.pending_loot, cs.loot_source, cs.phase = ['enchanted_armor'], 'crafted', 'loot'
    cs.assign_loot([{'item_id': 'enchanted_armor', 'hero_id': cs.roster[0]['hero_id']}])
    cs.start_fight('normal')
    assert worn(cs.current_fight) == ['enchanted_armor']
    print("✓ test_new_loot_is_put_on")


def test_swapping():
    cs = campaign(['robes_of_true_ice', 'storms_eye', 'enchanted_armor'])
    warrior, priest = (r['hero_id'] for r in cs.roster)
    cs.equip_item(warrior, 'robes_of_true_ice')
    assert sorted(cs.roster[0]['loot']) == ['enchanted_armor', 'robes_of_true_ice', 'storms_eye']
    assert active_item_ids(cs.roster[0]['loot']) == ['storms_eye', 'robes_of_true_ice']
    cs = CampaignSession.from_save(cs.export_save())  # the choice is saved
    before = list(cs.roster[0]['loot'])
    cs.equip_item(warrior, 'storms_eye')  # already in use
    refused(cs.equip_item, priest, 'storms_eye')
    refused(cs.equip_item, warrior, 'frozen_crown')
    refused(cs.equip_item, 'nobody', 'storms_eye')
    cs.start_fight('normal')
    assert 'hub' in refused(cs.equip_item, warrior, 'enchanted_armor')
    assert cs.roster[0]['loot'] == before
    print("✓ test_swapping")


def test_single_encounter_items():
    s = GameSession()
    s.start_simple('sael', ['Warrior'], items=[['frozen_crown', 'crown_of_agony']])
    assert worn(s) == ['crown_of_agony']
    print("✓ test_single_encounter_items")


def test_fights_from_before_the_rule_resume():
    """A fight saved when both items counted is rebuilt with both, so it carries on unchanged."""
    s = GameSession(allow_overtime=True)
    s.start('sael', [('Warrior', 'Warrior')])
    s.equip_items('Warrior', ['robes_of_true_ice', 'enchanted_armor'])
    spot = s.placement_zone[0]
    s.action_place_hero(spot.x, spot.y)
    again, resumed = load_fight(dump_fight(s))
    assert resumed and worn(again) == ['robes_of_true_ice', 'enchanted_armor']

    cs = campaign(['robes_of_true_ice', 'enchanted_armor'])
    cs.start_fight('normal')
    loaded, resumed = load_campaign(dump_campaign(cs))
    assert resumed and worn(loaded.current_fight) == ['enchanted_armor']
    print("✓ test_fights_from_before_the_rule_resume")


if __name__ == "__main__":
    test_latest_item_in_a_slot_wins()
    test_two_handed_weapon_fills_both_hands()
    test_campaign_fight_uses_active_items()
    test_new_loot_is_put_on()
    test_swapping()
    test_single_encounter_items()
    test_fights_from_before_the_rule_resume()
    print("\nAll item slot tests passed!")
