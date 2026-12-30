"""Normal/heroic modes: encounter tuning, single-fight setup (mode + items), and the
campaign's two runs per week ending in the heroic-only Heart of Corruption."""
import os
import base64
import json
os.environ.setdefault('TABLERAID_LOG_DIR', 'off')

from figure import FigureType
from api.game_session import GameSession, ENCOUNTER_REGISTRY
from api import campaign_session as camp
from api.campaign_session import CampaignSession, NORMAL, HEROIC
from api.campaign_serializer import serialize_campaign
from encounters.encounter_sael import EncounterSael


def boss(session):
    return session.map.get_figures_by_type(FigureType.BOSS)[0]


def place_all(session):
    for c in list(session.placement_zone)[:len(session.placement_queue)]:
        session.action_place_hero(c.x, c.y)


def win(cs):
    f = cs.current_fight
    place_all(f)
    b = boss(f)
    b.lose_health(b.max_health)
    f.action_end_fight()
    cs.handle_fight_outcome()
    if cs.phase == 'loot':
        cs.assign_loot([{'item_id': i, 'hero_id': cs.week_party[0]} for i in cs.pending_loot])


def new_campaign():
    cs = CampaignSession()
    cs.create(['Warrior', 'Priest'])
    cs.select_party([r['hero_id'] for r in cs.roster])
    return cs


def test_heroic_tuning():
    from coords import Coords
    for mode, hp, phys, cold, blizzards in [(NORMAL, 100, 4, 0, [Coords(5, 8)]),
                                           (HEROIC, 150, 5, 1, [Coords(8, 5), Coords(2, 5)])]:
        s = GameSession()
        s.start_simple('sael', ['Warrior'], mode=mode)
        sael = boss(s)
        enc = s.map.encounter
        assert sael.max_health == hp and sael.physical_dmg == phys, (sael.max_health, sael.physical_dmg)
        assert enc.biting_cold_counters == cold
        assert sorted((b.position.x, b.position.y) for b in s.map.get_figures_by_name('Blizzard')) == sorted((c.x, c.y) for c in blizzards)
        assert enc.heroic == (mode == HEROIC)
        enc.add_biting_cold(1)  # Eye of the Storm
        assert sael.physical_dmg == phys + (1 if mode == HEROIC else 0)
    heroic = GameSession()
    heroic.start_simple('sael', ['Warrior'], mode=HEROIC)
    cards = {c['id']: c['text'] for c in heroic.map.encounter.card_list}
    assert 'gains 15 Shield' in cards[2] and '7HP' in cards[5] and 'Frost Tomb has 8HP' in cards[6]
    from encounters.card_effects_sael import sael_frozen_servants, sael_storm_shield
    from game_conditions import Condition
    sael = boss(heroic)
    sael_frozen_servants(heroic.map, sael)
    assert all(e.max_health == 7 for e in heroic.map.get_figures_by_name('Frost Elemental'))
    sael_storm_shield(heroic.map, sael)
    assert sael.get_condition(Condition.SHIELDED) == 15
    s = GameSession()
    s.start_simple('como', ['Warrior'], mode=HEROIC)
    enc = s.map.encounter
    assert boss(s).max_health == 180 and enc.tuning['meteors_per_round'] == 2
    assert 'deal 7 Physical' in enc.forms[0]['text'] and 'deal 3 Physical and 3 Elemental' in enc.forms[1]['text']
    assert any('9HP' in c['text'] for c in enc.basic_cards)
    assert any('15 Shield' in c['text'] for c in enc.special_cards)
    try:
        GameSession().start_simple('across', ['Warrior'], mode=HEROIC)
        assert False, "across has no heroic mode"
    except ValueError:
        pass
    print("✓ test_heroic_tuning")


def test_heroic_hellfire_explosion():
    from game_conditions import Condition
    from coords import Coords
    s = GameSession()
    s.start_simple('como', ['Warrior', 'Priest', 'Mage'], mode=HEROIC)
    for x, y in [(0, 0), (1, 0), (5, 0)]:
        s.action_place_hero(x, y)
    m, enc = s.map, s.map.encounter
    heroes = {f.name: f for f in m.get_figures_by_type(FigureType.HERO)}
    warrior, priest, mage = heroes['Warrior'], heroes['Priest'], heroes['Mage']
    for f in (warrior, priest, mage):
        f.max_health = f.current_health = 50
        f.elemental_def = 7  # every defense roll fails: damage is exact
    warrior.add_condition(Condition.BURN, 3)
    como = boss(s)
    m.deal_damage(como, warrior, physical_damage=0, elemental_damage=3)  # Hellfire: Burning 3 -> 6
    assert warrior.get_condition(Condition.BURN) == 6 and warrior.get_effect('hellfire_explosion_pending')
    assert warrior.current_health == 47
    enc.resolve_hellfire_explosions()
    assert warrior.current_health == 41 and priest.current_health == 44 and mage.current_health == 50
    # the explosion's 6 Elemental doesn't proc Hellfire on anyone
    assert (priest.get_condition(Condition.BURN) or 0) == 0 and warrior.get_condition(Condition.BURN) == 6
    assert not warrior.get_effect('hellfire_explosion_pending')
    # any proc that leaves them on 6+ explodes again: 6 -> 9
    hp = warrior.current_health
    m.deal_damage(como, warrior, physical_damage=0, elemental_damage=3)
    enc.resolve_hellfire_explosions()
    assert warrior.get_condition(Condition.BURN) == 9 and warrior.current_health == hp - 3 - 6
    # normal mode never explodes
    n = GameSession()
    n.start_simple('como', ['Warrior'])
    n.action_place_hero(0, 0)
    w = n.map.get_figures_by_type(FigureType.HERO)[0]
    w.add_condition(Condition.BURN, 3)
    w.max_health = w.current_health = 50
    w.elemental_def = 7
    n.map.deal_damage(boss(n), w, physical_damage=0, elemental_damage=3)
    assert not w.get_effect('hellfire_explosion_pending')
    print("✓ test_heroic_hellfire_explosion")


def test_single_fight_items():
    s = GameSession()
    s.start_simple('sael', ['Warrior', 'Mage'], mode=HEROIC, items=[['storms_eye'], []])
    warrior = s._get_hero('Warrior')
    assert any(a.hotkey == '1' for a in warrior.abilities), "item active should get hotkey 1"
    logged = [e for e in s.game_log.entries if e['kind'] == 'items']
    assert logged and logged[0]['item_ids'] == ['storms_eye']
    start = next(e for e in s.game_log.entries if e['kind'] == 'fight_start')
    assert start['mode'] == HEROIC
    try:
        GameSession().start_simple('sael', ['Warrior'], items=[['no_such_item']])
        assert False
    except ValueError:
        pass
    print("✓ test_single_fight_items")


def test_two_runs_per_week():
    cs = new_campaign()
    cs.start_fight(NORMAL)
    assert cs.current_fight.map.encounter.mode == NORMAL
    win(cs)
    assert cs.progress == {NORMAL: 1, HEROIC: 0} and cs.phase == 'hub'
    cs.start_fight(HEROIC)
    assert boss(cs.current_fight).max_health == 150
    cs.resign_fight()
    assert cs.week == 1 and cs.run_status(HEROIC) == 'wiped'
    try:
        cs.start_fight(HEROIC)
        assert False, "heroic run is over this week"
    except ValueError:
        pass
    win_and_next = cs.next_fight(NORMAL)['id']
    assert win_and_next == 'como'
    cs.start_fight(NORMAL)
    win(cs)
    # Blazing Ramparts is in the campaign (no loot yet): win it, then the run waits at Aveliss
    assert cs.next_fight(NORMAL)['id'] == 'ramparts' and cs.run_status(NORMAL) == 'open'
    cs.start_fight(NORMAL)
    win(cs)
    assert cs.phase != 'loot' and cs.pending_loot == []
    assert cs.run_status(NORMAL) == 'unbuilt'
    s = serialize_campaign(cs)
    assert [f['state'] for f in s['runs'][0]['fights']][:4] == ['done', 'done', 'done', 'next']
    assert len(s['runs'][1]['fights']) == 6 and s['runs'][1]['fights'][-1]['final']
    cs.end_week()
    assert cs.phase == 'loot' and cs.loot_source == 'crafted'
    assert cs.week == 2 and cs.progress == {NORMAL: 0, HEROIC: 0} and not any(cs.runs_ended.values())
    print("✓ test_two_runs_per_week")


def test_week_ends_when_both_runs_wipe():
    cs = new_campaign()
    cs.start_fight(NORMAL)
    cs.resign_fight()
    assert cs.week == 1
    cs.select_party([r['hero_id'] for r in cs.roster])
    cs.start_fight(HEROIC)
    f = cs.current_fight
    place_all(f)
    for h in list(f.map.get_figures_by_type(FigureType.HERO)):
        h.lose_health(h.max_health)
    assert f.phase == 'game_over'
    cs.handle_fight_outcome()
    assert cs.week == 2 and cs.phase == 'loot' and cs.loot_source == 'crafted'
    print("✓ test_week_ends_when_both_runs_wipe")


def test_weekly_crafted_item():
    from items.crafted_items import ALL_ITEMS as CRAFTED
    cs = new_campaign()
    cs.start_fight(NORMAL)
    win(cs)  # boss loot to the party
    cs.end_week()
    assert cs.phase == 'loot' and len(cs.pending_loot) == 1
    assert cs.pending_loot[0] in {i.id for i in CRAFTED}
    try:
        cs.start_fight(NORMAL)
        assert False, "assign the crafted item first"
    except ValueError:
        pass
    # survives a save while unassigned
    loaded = CampaignSession.from_save(cs.export_save())
    assert loaded.phase == 'loot' and loaded.pending_loot == cs.pending_loot and loaded.loot_source == 'crafted'
    item = cs.pending_loot[0]
    priest = cs.roster[1]['hero_id']  # any roster hero, not just last week's party
    cs.assign_loot([{'item_id': item, 'hero_id': priest}])
    assert cs.phase == 'hub' and item in cs.roster[1]['loot'] and cs.week == 2
    assert cs.progress == {NORMAL: 0, HEROIC: 0}
    # the items work in a fight
    s = GameSession()
    s.start_simple('sael', ['Warrior', 'Priest'], items=[['enchanted_armor'], ['health_potion']])
    s.action_place_hero(0, 0)
    s.action_place_hero(1, 0)
    heroes = {f.name: f for f in s.map.get_figures_by_type(FigureType.HERO)}
    plain = GameSession()
    plain.start_simple('sael', ['Warrior'])
    base_hp = plain._get_hero('Warrior').figure.max_health
    assert heroes['Warrior'].max_health == heroes['Warrior'].current_health == base_hp + 1
    priest_hero = s._get_hero('Priest')
    potion = next(a for a in priest_hero.abilities if a.name == 'Health Potion')
    pf = heroes['Priest']
    pf.current_health -= 3
    before = pf.current_health
    potion.effect_fn(pf, 0)
    assert pf.current_health == before + 2 and potion.per_fight_used
    print("✓ test_weekly_crafted_item")


def test_heart_wins_campaign():
    """Stand Sa'el in for the unbuilt fights to walk a full heroic run."""
    stand_ins = ['ramparts', 'aveliss', 'twin_dragons', 'heart']
    originals = {fid: ENCOUNTER_REGISTRY[fid] for fid in stand_ins if fid in ENCOUNTER_REGISTRY}
    for fid in stand_ins:
        ENCOUNTER_REGISTRY[fid] = EncounterSael
    try:
        cs = new_campaign()
        assert len(camp.fights_for_mode(NORMAL)) == 5
        for _ in range(5):
            cs.start_fight(HEROIC)
            win(cs)
        assert cs.next_fight(HEROIC)['id'] == 'heart'
        cs.start_fight(HEROIC)
        f = cs.current_fight
        place_all(f)
        boss(f).lose_health(boss(f).max_health)
        f.action_end_fight()
        cs.handle_fight_outcome()
        assert cs.phase == 'finished' and cs.pending_loot == [], cs.phase
        assert 'Campaign won' in cs.log[-1]
        # Normal run clears after 5 fights without Heart, and doesn't end the week alone
        cs2 = new_campaign()
        for _ in range(5):
            cs2.start_fight(NORMAL)
            win(cs2)
        assert cs2.run_status(NORMAL) == 'cleared' and cs2.week == 1
    finally:
        for fid in stand_ins:
            ENCOUNTER_REGISTRY.pop(fid, None)
        ENCOUNTER_REGISTRY.update(originals)  # e.g. the placeholder Ramparts/Aveliss
    print("✓ test_heart_wins_campaign")


def win_with_damage(cs, extra):
    """Win the current fight, pushing `extra` damage past the boss's max HP in overtime."""
    f = cs.current_fight
    place_all(f)
    b = boss(f)
    b.lose_health(b.max_health)
    f.action_continue_fight()
    boss(f).lose_health(extra)
    f.action_end_fight()
    cs.handle_fight_outcome()


def test_milestone_loot_rolls():
    from api.campaign_session import loot_rolls_for_milestone, roll_loot
    assert [loot_rolls_for_milestone(m, 100) for m in (0, 100, 150, 200)] == [0, 2, 3, 4]
    assert loot_rolls_for_milestone(150, 150) == 2  # heroic Sa'el: the kill itself is 2
    drops = roll_loot(['a', 'b'], 3)
    assert len(drops) == 3 and set(drops[:2]) == {'a', 'b'}
    cs = new_campaign()
    cs.start_fight(NORMAL)
    win_with_damage(cs, 120)  # 220 damage: milestone 200 -> 4 rolls
    assert cs.phase == 'loot' and len(cs.pending_loot) == 4, cs.pending_loot
    assert cs.best_kills[NORMAL]['sael'] == 4
    print("✓ test_milestone_loot_rolls")


def test_farming():
    cs = new_campaign()
    assert cs.farm_rolls(NORMAL) is None
    try:
        cs.farm_fight(NORMAL)
        assert False, "can't farm a boss never beaten"
    except ValueError:
        pass
    cs.start_fight(NORMAL)
    win_with_damage(cs, 60)  # 160 -> 3 rolls
    cs.assign_loot([{'item_id': i, 'hero_id': cs.week_party[0]} for i in cs.pending_loot])
    cs.end_week()
    cs.assign_loot([{'item_id': i, 'hero_id': cs.roster[0]['hero_id']} for i in cs.pending_loot])  # crafted
    cs.select_party([r['hero_id'] for r in cs.roster])
    # week 2: farm Sa'el instead of fighting her
    assert cs.farm_rolls(NORMAL) == 3 and cs.farm_rolls(HEROIC) is None
    cs.farm_fight(NORMAL)
    assert cs.phase == 'loot' and len(cs.pending_loot) == 3 and cs.current_fight is None
    cs.assign_loot([{'item_id': i, 'hero_id': cs.week_party[0]} for i in cs.pending_loot])
    assert cs.next_fight(NORMAL)['id'] == 'como' and cs.week == 2
    assert cs.farm_rolls(NORMAL) is None  # Comorragh never beaten
    # a worse kill later doesn't lower the farm record
    cs.end_week()
    cs.assign_loot([{'item_id': i, 'hero_id': cs.roster[0]['hero_id']} for i in cs.pending_loot])
    cs.select_party([r['hero_id'] for r in cs.roster])
    cs.start_fight(NORMAL)
    win(cs)
    assert cs.best_kills[NORMAL]['sael'] == 3
    # saved with the campaign
    assert CampaignSession.from_save(cs.export_save()).best_kills[NORMAL] == {'sael': 3}
    s = serialize_campaign(cs)
    assert s['runs'][0]['fights'][0]['best_rolls'] == 3
    print("✓ test_farming")


def test_save_round_trip_and_old_saves():
    cs = new_campaign()
    cs.start_fight(NORMAL)
    win(cs)
    cs.start_fight(HEROIC)
    cs.resign_fight()
    loaded = CampaignSession.from_save(cs.export_save())
    assert loaded.progress == {NORMAL: 1, HEROIC: 0} and loaded.runs_ended[HEROIC]
    old = base64.b64encode(json.dumps({'week': 3, 'boss_index': 1, 'phase': 'hub', 'roster': cs.roster}).encode()).decode()
    loaded = CampaignSession.from_save(old)
    assert loaded.week == 3 and loaded.progress == {NORMAL: 1, HEROIC: 0}
    print("✓ test_save_round_trip_and_old_saves")


def test_hero_names():
    cs = CampaignSession()
    cs.create(['Priest', 'Warlock', 'Warrior', 'Priest'], ['Healbot', '', '', 'healbot'])
    names = lambda: [r['display_name'] for r in cs.roster]
    assert names() == ['Healbot', 'Warlock', 'Warrior', 'healbot 2']
    cs.add_roster_hero('Mage', ' Pyro ')
    cs.add_roster_hero('Warrior')
    assert names()[-2:] == ['Pyro', 'Warrior 2']
    cs.rename_hero(cs.roster[2]['hero_id'], 'Fire')
    cs.rename_hero(cs.roster[5]['hero_id'], '')  # back to its class, which is free now
    cs.rename_hero(cs.roster[4]['hero_id'], 'Pyro')  # its own name isn't taken
    assert names() == ['Healbot', 'Warlock', 'Fire', 'healbot 2', 'Pyro', 'Warrior']
    assert [r['display_name'] for r in CampaignSession.from_save(cs.export_save()).roster] == names()
    # A pet's name can't be used in the same fight, and saying so leaves the campaign as it was
    cs.rename_hero(cs.roster[0]['hero_id'], 'Voidwalker')
    cs.select_party([r['hero_id'] for r in cs.roster])
    try:
        cs.start_fight(NORMAL)
        assert False
    except ValueError as e:
        assert "pet's name" in str(e) and cs.phase == 'hub'
    cs.rename_hero(cs.roster[0]['hero_id'], 'Healbot')
    cs.start_fight(NORMAL)
    assert [h.name for h in cs.current_fight.heroes if not h.is_pet] == names()
    try:
        cs.rename_hero(cs.roster[0]['hero_id'], 'Nope')
        assert False
    except ValueError:
        pass
    print("✓ test_hero_names")


def test_a_hero_can_share_an_enemys_name():
    s = GameSession()
    s.start_simple('smite', ['Warrior', 'Paladin', 'Priest', 'Mage'], names=['', '', '', 'Fire'])
    place_all(s)
    mage = next(h for h in s.heroes if h.name == 'Fire').figure
    assert s.map.encounter.fire_at(mage.position) is None and not s.map.get_figures_by_name('Fire')
    assert not s.map.encounter.get_figure_notes(mage)
    print("✓ test_a_hero_can_share_an_enemys_name")


if __name__ == "__main__":
    test_heroic_tuning()
    test_heroic_hellfire_explosion()
    test_single_fight_items()
    test_two_runs_per_week()
    test_week_ends_when_both_runs_wipe()
    test_weekly_crafted_item()
    test_heart_wins_campaign()
    test_milestone_loot_rolls()
    test_farming()
    test_save_round_trip_and_old_saves()
    test_hero_names()
    test_a_hero_can_share_an_enemys_name()
    print("\n🎉 All campaign mode tests passed!")
