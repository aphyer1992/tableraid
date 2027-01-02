#!/usr/bin/env python3
"""
The server refuses illegal commands by itself, without relying on the web page to grey
out buttons, and a refused command leaves the game exactly as it was.

Run with:  python test_command_checks.py
"""

import base64
import json
import os
import sys
import threading
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ['TABLERAID_LOG_DIR'] = 'off'  # before api.main, which would log these fights to logs/
os.environ['TABLERAID_SAVE_DIR'] = 'off'  # ... and save them to saves/

from fastapi import HTTPException

import api.main as server
from api.campaign_session import CampaignSession
from api.game_session import GameSession
from figure import FigureType
from game_log import snapshot_state


def make_session(heroes=('Warrior', 'Mage', 'Ranger'), overtime=False, place=True):
    s = GameSession(allow_overtime=overtime)
    s.start_simple('sael', list(heroes))
    if place:
        for c in list(s.placement_zone)[:len(s.placement_queue)]:
            s.action_place_hero(c.x, c.y)
    return s


def picture(s):
    """Everything a refused command must not touch."""
    pi = s.controller.pending_interaction
    return json.dumps([snapshot_state(s), len(s.undo_stack), len(s.log_messages), s.phase,
                       pi and pi['valid_choices'], s.rng_state], default=str, sort_keys=True)


def refused(s, fn, *args, says=None):
    before = picture(s)
    try:
        fn(*args)
    except ValueError as e:
        assert says is None or says in str(e), f"refused with {e!r}, expected {says!r}"
    else:
        assert False, f"{fn.__name__}{args} should have been refused"
    assert picture(s) == before, f"{fn.__name__}{args} was refused but changed the game"


def ability(hero, name):
    return next(i for i, a in enumerate(hero.abilities) if a.name == name)


def hero_commands(s, name):
    return [(s.action_activate_hero, name), (s.action_basic_move, name), (s.action_basic_attack, name),
            (s.action_cast_ability, name, 0)]


def test_activation_needs_energy():
    s = make_session()
    s.action_activate_hero('Warrior')
    s.action_activate_hero('Mage')
    ranger = s._get_hero('Ranger')
    ranger.current_energy = 1  # third activation costs 2
    refused(s, s.action_activate_hero, 'Ranger', says='needs 2 energy')
    assert ranger.activate() is False and ranger.current_energy == 1  # the engine refuses too
    ranger.current_energy = 2  # exactly enough is fine
    s.action_activate_hero('Ranger')
    assert ranger.current_energy == 0 and ranger.activated
    print("✓ test_activation_needs_energy")


def test_choker_discount_still_counts():
    s = make_session()
    s.action_activate_hero('Warrior')
    mage = s._get_hero('Mage')
    mage.current_energy = 0
    refused(s, s.action_activate_hero, 'Mage')
    mage.low_hp_activation_discount = 1
    mage.figure.current_health = 1
    s.action_activate_hero('Mage')
    assert mage.activated and mage.current_energy == 0
    print("✓ test_choker_discount_still_counts")


def test_no_second_activation():
    s = make_session()
    s.action_activate_hero('Warrior')
    s._get_hero('Warrior').move_available = False
    refused(s, s.action_activate_hero, 'Warrior', says='already activated')
    print("✓ test_no_second_activation")


def test_entombed_hero_and_pet_cannot_activate():
    s = make_session(('Warrior', 'Warlock'))
    s._get_hero('Warrior').can_activate = False
    refused(s, s.action_activate_hero, 'Warrior')
    refused(s, s.action_activate_hero, 'Voidwalker', says='when Warlock activates')
    print("✓ test_entombed_hero_and_pet_cannot_activate")


def test_unactivated_hero():
    s = make_session()
    refused(s, s.action_basic_move, 'Mage')
    refused(s, s.action_basic_attack, 'Mage')
    refused(s, s.action_cast_ability, 'Mage', 0)
    # Quick Step says it can be used without activating
    ranger = s._get_hero('Ranger')
    s.action_cast_ability('Ranger', ability(ranger, 'Quick Step'))
    assert s.controller.pending_interaction['type'] == 'hero_move'
    print("✓ test_unactivated_hero")


def test_dead_hero_cannot_act():
    s = make_session()
    s.action_activate_hero('Ranger')
    ranger = s._get_hero('Ranger')
    ranger.figure.lose_health(ranger.figure.current_health)
    for fn, *args in hero_commands(s, 'Ranger'):
        refused(s, fn, *args, says='dead')
    refused(s, s.action_cast_ability, 'Ranger', ability(ranger, 'Quick Step'), says='dead')
    print("✓ test_dead_hero_cannot_act")


def test_hero_commands_only_in_hero_turn():
    s = make_session(place=False)
    for name in ('Warrior', 'Ranger'):
        for fn, *args in hero_commands(s, name):
            refused(s, fn, *args)
    refused(s, s.action_end_turn)
    refused(s, s.action_undo)
    refused(s, s.action_restart_round)
    refused(s, s.action_place_hero, 10, 10)  # Sa'el's side of the board
    refused(s, s.action_place_hero, None, None)

    # Boss beaten: choose to end the fight or keep going before acting again
    s = make_session(overtime=True)
    s.action_activate_hero('Warrior')
    boss = s.map.get_figures_by_type(FigureType.BOSS)[0]
    boss.lose_health(boss.max_health)
    assert s.phase == 'victory'
    for fn, *args in hero_commands(s, 'Warrior'):
        refused(s, fn, *args)
    s.action_continue_fight()
    s.action_basic_move('Warrior')  # and then play goes on as before
    print("✓ test_hero_commands_only_in_hero_turn")


def test_choices_must_be_offered():
    """Squares and targets out of reach can't be picked, whatever coordinates are sent."""
    s = make_session()
    s.action_activate_hero('Warrior')
    refused(s, s.action_select, 0, 0)  # nothing to choose yet
    s.action_basic_move('Warrior')
    offered = {(c['x'], c['y']) for c in s.controller.pending_interaction['valid_choices']}
    for x in range(-1, s.map.width + 1):
        for y in range(-1, s.map.height + 1):
            if (x, y) not in offered:
                refused(s, s.action_select, x, y, says='not a valid choice')
    refused(s, s.action_select, None, None)
    # and nothing else can be started while the choice is open
    for fn, *args in hero_commands(s, 'Mage') + [(s.action_end_turn,), (s.action_undo,)]:
        refused(s, fn, *args)
    print("✓ test_choices_must_be_offered")


def test_x_cost_limits():
    s = make_session()
    s.action_activate_hero('Mage')
    mage = s._get_hero('Mage')
    nova = ability(mage, 'Fire Nova')
    for x in (27, mage.current_energy + 1, 0, -3):
        refused(s, s.action_cast_ability, 'Mage', nova, x)
    for index in (None, -1, 99, ability(mage, 'Combustion')):  # Combustion is passive
        refused(s, s.action_cast_ability, 'Mage', index)
    s.action_cast_ability('Mage', nova, 5)
    assert mage.current_energy == 0
    refused(s, s.action_cast_ability, 'Mage', nova, 1)  # once per turn
    # A fixed-cost ability ignores the energy sent with it: it always costs its own price
    mage.current_energy = 1
    refused(s, s.action_cast_ability, 'Mage', ability(mage, 'Fireball'), 0)
    print("✓ test_x_cost_limits")


def test_undo_after_defeat_is_playable():
    s = make_session(('Warrior',))
    s.action_activate_hero('Warrior')
    fig = s._get_hero('Warrior').figure
    fig.lose_health(fig.current_health)
    assert s.phase == 'game_over'
    refused(s, s.action_basic_move, 'Warrior')
    s.action_undo()
    assert s.phase == 'hero_turn'
    s.action_activate_hero('Warrior')
    print("✓ test_undo_after_defeat_is_playable")


def test_enemy_turn_defeat_is_final():
    """No next round starts once the enemy turn has killed everyone, and it can't be undone."""
    s = make_session(('Warrior',))
    fig = s._get_hero('Warrior').figure
    s.map.encounter.perform_boss_turn = lambda: fig.lose_health(fig.current_health)
    s.action_end_turn()
    assert s.phase == 'game_over' and not s.victory
    assert s.log_messages[-1] == "Defeat. All heroes have fallen."
    refused(s, s.action_undo)
    refused(s, s.action_restart_round)
    assert s.phase == 'game_over'
    print("✓ test_enemy_turn_defeat_is_final")


def test_undo_placement():
    from api.replay import Replay, import_replay, replay_text
    from api.serializers import serialize_session
    act = lambda s, kind, **args: server._run_game_action(s, server.ActionRequest(type=kind, **args))

    def whole(s):  # everything a page shows, apart from the messages, and the dice
        return json.dumps([{k: v for k, v in serialize_session(s).items() if k != 'log'}, s.rng_state], default=str)

    for encounter in ('sael', 'como', 'across', 'ramparts', 'aveliss'):
        s = GameSession()
        s.start(encounter, [(n, n) for n in ('Warrior', 'Warlock', 'Rogue', 'Shaman')], seed=5)  # and a Voidwalker
        s.equip_items('Warrior', ['icicle_shards'])
        refused(s, s.action_undo_placement)
        seen = [whole(s)]
        while s.phase == 'placement':
            spot = s.placement_zone[len(seen)]
            act(s, 'place_hero', x=spot.x, y=spot.y)
            seen.append(whole(s))
        assert len(seen) == 6 and serialize_session(s)['undo_available']
        for before in reversed(seen[:-1]):  # all the way back, from the started fight
            act(s, 'undo')
            assert whole(s) == before, encounter
        assert not serialize_session(s)['undo_available']
        while s.phase == 'placement':
            spot = s.placement_zone[0]
            act(s, 'place_hero', x=spot.x, y=spot.y)
        refused(s, s.action_undo)  # as in fights logged before placements could be taken back
        s.action_activate_hero('Warrior')
        refused(s, s.action_undo_placement)
        act(s, 'undo')
        assert s.phase == 'hero_turn'  # one step at a time
        act(s, 'undo')
        assert s.phase == 'placement' and s.placement_queue[0].name == 'Shaman'
        spot = s.placement_zone[-1]
        act(s, 'place_hero', x=spot.x, y=spot.y)
        s.action_end_turn()
        refused(s, s.action_undo_placement)
        for replay in (Replay(entries=s.game_log.entries), import_replay(replay_text(s.game_log.entries))):
            replay.seek(len(replay.actions))
            assert replay.diverged_at is None and snapshot_state(replay.session) == snapshot_state(s), encounter
    print("✓ test_undo_placement")


def test_cancel_fully_undoes():
    from coords import Coords
    from game_targeting import TargetingContext
    s = make_session(('Warrior', 'Rogue', 'Mage'))
    s.action_activate_hero('Warrior')
    s.action_activate_hero('Rogue')
    boss = s.map.get_figures_by_type(FigureType.BOSS)[0].position
    s.map.move_figure(s._get_hero('Warrior').figure, Coords(boss.x + 1, boss.y))
    s.map.move_figure(s._get_hero('Rogue').figure, Coords(boss.x, boss.y - 1))
    s._get_hero('Rogue').figure.add_effect('combo_points', 2, overwrite=True)
    s._get_hero('Rogue').current_energy = 5

    def board():
        return json.dumps([snapshot_state(s), len(s.undo_stack), s.map.combat_meter.serialize(),
                           [(h.energy_spent_abilities, h.figure.targeting_parameters[TargetingContext.TARGETING_PRIORITY])
                            for h in s.heroes], s.rng_state], default=str, sort_keys=True)
    before = board()
    for hero, name, x in (('Warrior', 'Shield Bash', 3), ('Rogue', 'Vanish', None), ('Rogue', 'Eviscerate', None)):
        for _ in range(2):
            s.action_cast_ability(hero, ability(s._get_hero(hero), name), x)
            assert s.controller.pending_interaction is not None, name
            assert board() != before
            s.action_cancel()
            assert board() == before, f"cancelling {name} left something behind"
    for start in (s.action_basic_move, s.action_basic_attack):
        start('Warrior')
        s.action_cancel()
        assert board() == before
    s.action_cast_ability('Warrior', ability(s._get_hero('Warrior'), 'Shield Bash'), 3)  # still castable
    s.action_select(boss.x, boss.y)
    assert s._get_hero('Warrior').figure.conditions['Shielded'] == 3
    print("✓ test_cancel_fully_undoes")


def test_cancel_later_choice_only_declines_it():
    s = make_session(('Warrior', 'Ranger'))
    s.action_activate_hero('Ranger')
    warrior = s._get_hero('Warrior').figure
    warrior.current_health -= 2
    s.action_cast_ability('Ranger', ability(s._get_hero('Ranger'), 'Spirit Link'))
    s.action_select(warrior.position.x, warrior.position.y)
    s.action_cancel()  # heal happened; decline the move
    assert s.controller.pending_interaction is None
    assert s._get_hero('Warrior').figure.current_health == warrior.max_health - 1
    assert s._get_hero('Ranger').current_energy == 4
    s.action_undo()
    assert s._get_hero('Warrior').figure.current_health == warrior.max_health - 2
    assert s._get_hero('Ranger').current_energy == 5
    print("✓ test_cancel_later_choice_only_declines_it")


def test_no_take_backs_during_enemy_turn():
    from encounters.encounter_como import como_special_cards
    s = GameSession()
    s.start('como', [('Warrior', 'Warrior'), ('Paladin', 'Paladin'), ('Mage', 'Mage')], seed=7)
    for c in list(s.placement_zone)[:3]:
        s.action_place_hero(c.x, c.y)
    from coords import Coords
    for hero, spot in zip(s.heroes, (Coords(3, 3), Coords(7, 3), Coords(5, 1))):
        s.map.move_figure(hero.figure, spot)  # with room to flee
    s.map.encounter.next_card = next(c for c in como_special_cards if c['name'] == 'Visage of Terror')
    s.action_end_turn()
    assert s.phase == 'enemy_turn'
    refused(s, s.action_restart_round, says='enemy turn')
    refused(s, s.action_undo)
    refused(s, s.action_end_turn)
    before = picture(s)
    s.action_cancel()  # a forced choice: ignored
    assert picture(s) == before
    while s.phase == 'enemy_turn':
        c = s.controller.pending_interaction['valid_choices'][0]
        s.action_select(c['x'], c['y'])
    assert s.phase == 'hero_turn'
    s.action_restart_round()  # fine again on the hero turn
    print("✓ test_no_take_backs_during_enemy_turn")


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

def http_refused(fn, *args):
    try:
        fn(*args)
    except HTTPException as e:
        assert e.status_code in (400, 404), e.status_code
    else:
        assert False, f"{fn.__name__} should have been refused"


def test_refused_start_keeps_old_game():
    server.start_game(server.StartRequest(encounter='sael', heroes=['Warrior']), 'tab')
    before = server.sessions['tab']
    for bad in (dict(encounter='nope', heroes=['Warrior']), dict(encounter='sael', heroes=['Nope']),
                dict(encounter='sael', heroes=[]), dict(encounter='sael', heroes=['Mage'], mode='nope'),
                dict(encounter='sael', heroes=['Mage'], items=[['nope']]),
                dict(encounter='sael', heroes=['Mage'] * 7)):  # at most 6 heroes
        http_refused(server.start_game, server.StartRequest(**bad), 'tab')
        assert server.sessions['tab'] is before
    server.campaign_create(server.CampaignCreateRequest(roster=['Warrior']), 'tab')
    before = server.campaign_sessions['tab']
    http_refused(server.campaign_create, server.CampaignCreateRequest(roster=['Nope']), 'tab')
    http_refused(server.campaign_import, server.CampaignImportRequest(save_string='junk'), 'tab')
    assert server.campaign_sessions['tab'] is before
    # an action with no fight running (e.g. after a server restart) is a clean refusal
    for kind in ('activate', 'move', 'attack', 'cast_ability', 'select', 'place_hero', 'end_turn', 'undo',
                 'restart_round', 'continue_fight', 'end_fight', 'nope'):
        http_refused(server.submit_action, server.ActionRequest(type=kind), 'fresh tab')
    print("✓ test_refused_start_keeps_old_game")


def test_double_key_press_activates_once():
    server.start_game(server.StartRequest(encounter='sael', heroes=['Warrior']), 'double')
    s = server.sessions['double']
    s.action_place_hero(s.placement_zone[0].x, s.placement_zone[0].y)
    results = []

    def press():
        try:
            server.submit_action(server.ActionRequest(type='activate', hero='Warrior'), 'double')
            results.append('ok')
        except HTTPException:
            results.append('refused')
    threads = [threading.Thread(target=press) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ['ok', 'refused', 'refused', 'refused'], results
    assert s.map.heroes_activated == 1
    print("✓ test_double_key_press_activates_once")


# ---------------------------------------------------------------------------
# Campaign
# ---------------------------------------------------------------------------

def campaign_refused(cs, fn, *args):
    before = json.dumps([cs.export_save(), cs.phase, cs.pending_loot, cs.loot_source])
    try:
        fn(*args)
    except ValueError:
        pass
    else:
        assert False, f"{fn.__name__}{args} should have been refused"
    assert json.dumps([cs.export_save(), cs.phase, cs.pending_loot, cs.loot_source]) == before


def test_loot_assignment():
    cs = CampaignSession()
    cs.create(['Warrior', 'Mage', 'Priest'])
    warrior, mage, priest = (r['hero_id'] for r in cs.roster)
    cs.select_party([warrior, mage])
    cs.fight_mode = 'normal'
    cs._award_loot(cs.next_fight('normal'), 2)
    a, b = cs.pending_loot
    give = lambda *pairs: [{'item_id': i, 'hero_id': h} for i, h in pairs]
    campaign_refused(cs, cs.assign_loot, give((a, warrior), (b, 'nobody')))  # used to hand out the first item
    campaign_refused(cs, cs.assign_loot, give((a, warrior), (b, priest)))    # wasn't in the fight
    campaign_refused(cs, cs.assign_loot, give((a, warrior)))
    campaign_refused(cs, cs.assign_loot, give((a, warrior), (a, mage)))
    campaign_refused(cs, cs.assign_loot, [{}, {'item_id': a}])
    for fn, *args in ((cs.start_fight,), (cs.farm_fight,), (cs.end_week,), (cs.resign_fight,),
                      (cs.add_roster_hero, 'Mage'), (cs.select_party, [warrior])):
        campaign_refused(cs, fn, *args)
    cs.assign_loot(give((a, warrior), (b, mage)))
    assert cs.phase == 'hub' and cs.roster[0]['loot'] == [a] and cs.roster[1]['loot'] == [b]
    print("✓ test_loot_assignment")


def test_loot_discard():
    cs = CampaignSession()
    cs.create(['Warrior', 'Mage'])
    warrior, mage = (r['hero_id'] for r in cs.roster)
    cs.select_party([warrior, mage])
    cs.fight_mode = 'normal'
    cs._award_loot(cs.next_fight('normal'), 2)
    a, b = cs.pending_loot
    cs.assign_loot([{'item_id': a, 'hero_id': 'discard'}, {'item_id': b, 'hero_id': mage}])
    assert cs.phase == 'hub' and cs.roster[0]['loot'] == [] and cs.roster[1]['loot'] == [b]
    assert cs.log[-1].startswith('Discarded') or any(m.startswith('Discarded') for m in cs.log)
    print("✓ test_loot_discard")


def test_party_limit():
    make_session(['Warlock'] * 6)  # pets don't count towards the 6
    cs = CampaignSession()
    cs.create(['Warrior', 'Paladin', 'Rogue', 'Ranger', 'Mage', 'Priest', 'Shaman'])  # a roster can be bigger
    ids = [r['hero_id'] for r in cs.roster]
    campaign_refused(cs, cs.select_party, ids)
    cs.week_party = ids  # however it got there, the fight itself refuses
    campaign_refused(cs, cs.start_fight)
    assert cs.current_fight is None
    loaded = CampaignSession.from_save(cs.export_save())  # an older save with a big party still loads
    assert len(loaded.roster) == 7 and loaded.week_party == []
    cs.select_party(ids[:6])
    cs.start_fight()
    assert len(cs.current_fight.heroes) == 6
    print("✓ test_party_limit")


def test_bad_saves_refused():
    cs = CampaignSession()
    cs.create(['Warrior', 'Mage'])
    good = json.loads(base64.b64decode(cs.export_save()))
    encode = lambda p: base64.b64encode(json.dumps(p).encode()).decode()
    CampaignSession.from_save(encode(good))
    hero = good['roster'][0]
    for change in ({'week': 'x'}, {'week': 0}, {'phase': 'fight'}, {'progress': {'normal': 99}},
                   {'progress': {'normal': -1}}, {'roster': []}, {'roster': 'x'}, {'roster': [hero, hero]},
                   {'roster': [{**hero, 'archetype': 'Nope'}]}, {'roster': [{**hero, 'loot': ['nope']}]},
                   {'roster': [{}]}, {'week_party': ['nobody']},
                   {'phase': 'loot', 'loot_source': 'crafted', 'pending_loot': ['nope']}):
        try:
            CampaignSession.from_save(encode({**good, **change}))
        except ValueError:
            continue
        assert False, f"save with {change} should have been refused"
    for payload in ([], {}, 5):
        try:
            CampaignSession.from_save(encode(payload))
        except ValueError:
            continue
        assert False, payload
    print("✓ test_bad_saves_refused")


if __name__ == "__main__":
    test_activation_needs_energy()
    test_choker_discount_still_counts()
    test_no_second_activation()
    test_entombed_hero_and_pet_cannot_activate()
    test_unactivated_hero()
    test_dead_hero_cannot_act()
    test_hero_commands_only_in_hero_turn()
    test_choices_must_be_offered()
    test_x_cost_limits()
    test_undo_after_defeat_is_playable()
    test_enemy_turn_defeat_is_final()
    test_undo_placement()
    test_cancel_fully_undoes()
    test_cancel_later_choice_only_declines_it()
    test_no_take_backs_during_enemy_turn()
    test_refused_start_keeps_old_game()
    test_double_key_press_activates_once()
    test_loot_assignment()
    test_loot_discard()
    test_party_limit()
    test_bad_saves_refused()
    print("\n🎉 All command check tests passed!")
