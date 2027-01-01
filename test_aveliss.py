#!/usr/bin/env python3
"""
Aveliss the Seducer: her Consorts and Spirits, Deathbolts, each card, Poison and the two-player version.

Run with:  python test_aveliss.py
"""

import contextlib
import io
import json
import os
import random
os.environ.setdefault('TABLERAID_LOG_DIR', 'off')

import combat_trace
from api.game_session import GameSession
from api.serializers import TraceStepRecorder, serialize_session
from coords import Coords as C
from encounters import encounter_aveliss as av
from encounters.encounter_aveliss import CONSORT_NAME, SPIRIT_NAME
from figure import FigureType
from game_conditions import Condition
from game_events import GameEvent
from game_targeting import TargetingContext

PARTY = ['Warrior', 'Paladin', 'Rogue', 'Ranger', 'Mage']
PRIORITY = TargetingContext.TARGETING_PRIORITY


def start(heroes=('Warrior', 'Priest', 'Mage'), mode='normal'):
    s = GameSession(allow_overtime=True)
    s.start_simple('aveliss', list(heroes), mode=mode)
    while s.placement_queue:
        c = s.placement_zone[0]
        s.action_place_hero(c.x, c.y)
    return s, s.map, s.map.encounter, s.map.encounter.boss()


def hero(m, name):
    return next(h for h in m.get_figures_by_type(FigureType.HERO) if h.name == name)


def consorts(m):
    return m.get_figures_by_name(CONSORT_NAME)


def spirits(m):
    return m.get_figures_by_name(SPIRIT_NAME)


def no_defense(*figures):
    """Every die rolled against them gets through."""
    for f in figures:
        f.physical_def = f.elemental_def = 7


def kill(figure):
    figure.lose_health(figure.current_health)


def card(enc, name):
    enc.next_card = next(c for c in enc.card_list if c['name'] == name)


def record_hits(m):
    """(source, target, physical, elemental) of everything that deals damage from now on."""
    hits = []
    m.events.register(GameEvent.DAMAGE_TAKEN, lambda figure, damage_dealt, damage_source=None, **kwargs: hits.append(
        (getattr(damage_source, 'name', damage_source), figure.name, damage_dealt['physical'], damage_dealt['elemental'])))
    return hits


def test_setup():
    for mode, heroes, size, big, hp, at, starts, consort in (
            ('normal', PARTY, 11, 1, 150, C(5, 9), [C(5, 4)], (25, 1)),
            ('heroic', PARTY, 11, 1, 225, C(5, 9), [C(5, 4)], (37, 1)),
            ('duo', PARTY * 2, 12, 2, 300, C(5, 9), [C(2, 4), C(9, 4)], (50, 3))):
        s, m, enc, boss = start(heroes, mode)
        assert (m.width, m.height, boss.size, boss.max_health, boss.position) == (size, size, big, hp, at)
        assert (boss.move, boss.physical_dmg, boss.physical_def, boss.elemental_def) == (3, 4, 4, 4)
        assert [c.position for c in consorts(m)] == starts
        assert all((c.max_health, c.physical_dmg, c.move, c.physical_def, c.elemental_def) == (*consort, 2, 4, 4) for c in consorts(m))


def test_consorts_improve_her_defenses():
    _, m, _, boss = start(PARTY * 2, 'duo')
    one, two = consorts(m)
    m.move_figure(one, C(5, 7))
    assert (boss.physical_def, boss.elemental_def) == (3, 3)
    m.move_figure(two, C(8, 10))  # 2 from her nearest square
    assert (boss.physical_def, boss.elemental_def) == (2, 2)
    m.move_figure(boss, C(0, 9))
    assert (boss.physical_def, boss.elemental_def) == (4, 4)
    m.move_figure(one, C(2, 9))
    assert boss.physical_def == 3
    kill(one)  # its replacement arrives at (5, 11), out of reach
    assert boss.physical_def == 4


def test_consort_death():
    _, m, _, boss = start()
    consort = consorts(m)[0]
    consort.physical_def = consort.elemental_def = 2
    assert m.deal_damage(boss, consort, 3, 2) == 5  # true damage, every time
    square = consort.position
    kill(consort)
    assert [f.position for f in spirits(m)] == [square] and spirits(m)[0].current_health == 1
    new, = consorts(m)
    assert new is not consort and new.position == C(5, 10) and new.current_health == 25
    m.move_figure(new, C(0, 5))
    m.move_figure(boss, C(5, 10))  # someone in the way: it arrives next to them
    kill(new)
    assert m.distance_between(consorts(m)[0].position, C(5, 10)) == 1 and len(spirits(m)) == 2


def test_spirit():
    _, m, _, boss = start()
    kill(consorts(m)[0])
    spirit, = spirits(m)
    warrior = hero(m, 'Warrior')
    no_defense(spirit)

    def strength():
        return spirit.current_health, spirit.physical_dmg, spirit.move
    m.deal_damage(boss, spirit, 0, 4)
    assert strength() == (5, 5, 5)
    m.deal_damage(boss, spirit, 4, 4)
    assert strength() == (10, 10, 10)
    assert m.deal_damage(warrior, spirit, 3, 0) == 3 and strength() == (7, 7, 7)
    assert m.deal_damage(warrior, spirit, 9, 3) == 6 and strength() == (1, 1, 1)
    spirit.lose_health(5)
    assert spirit.current_health == 1 and spirit in m.figures
    spirit.physical_def = spirit.elemental_def = 4
    random.seed(1)
    healed = 0
    for _ in range(300):  # it does roll its 4+ against her
        spirit.current_health = 1
        m.deal_damage(boss, spirit, 0, 1)
        healed += spirit.current_health - 1
    assert 110 < healed < 190, healed


def test_deathbolt():
    _, m, enc, boss = start()
    consort, mage = consorts(m)[0], hero(m, 'Mage')
    no_defense(mage)
    m.move_figure(mage, C(5, 2))
    for name, x in (('Warrior', 0), ('Priest', 10)):
        m.move_figure(hero(m, name), C(x, 0))
    hits = record_hits(m)
    enc._mark([mage])
    assert enc.death_bolt_hit(mage) is consort  # at (5, 4), between them
    enc.resolve_death_bolts()
    assert hits == [(boss.name, CONSORT_NAME, 0, 4)] and consort.current_health == 21
    assert not enc.death_bolt_targets and not mage.get_effect('death_bolt')
    enc._mark([mage])
    m.move_figure(mage, C(8, 3))  # it follows her to where she is when it flies
    enc.resolve_death_bolts()
    assert hits[-1] == (boss.name, 'Mage', 0, 4)
    enc._mark([mage])
    mage.current_health = 1
    kill(mage)
    enc.resolve_death_bolts()
    assert len(hits) == 2
    enc.aim_death_bolts()
    assert len(enc.death_bolt_targets) == 1
    av.deathbolt_volley(enc, boss)
    enc.aim_death_bolts()
    assert len(enc.death_bolt_targets) == 2
    enc.aim_death_bolts()
    assert len(enc.death_bolt_targets) == 1  # only for the one round


def test_deathbolt_kills_consort_then_hits_spirit():
    """Two bolts down the same line: the first kills the Consort in the way, the second feeds its Spirit."""
    _, m, enc, boss = start()
    consort = consorts(m)[0]
    mage, warrior = hero(m, 'Mage'), hero(m, 'Warrior')
    m.move_figure(mage, C(5, 2))
    m.move_figure(warrior, C(5, 1))
    consort.current_health = 3
    enc.frenzy = 2
    hits = record_hits(m)
    enc._mark([mage, warrior])
    enc.resolve_death_bolts()
    assert [h[1] for h in hits] == [CONSORT_NAME, SPIRIT_NAME] and enc.frenzy == 0


def test_big_boss_deathbolt():
    """From the middle of a 2x2 Aveliss, the same on both sides, and she never blocks it herself."""
    _, m, enc, boss = start(PARTY * 2, 'duo')
    mage = hero(m, 'Mage')
    for c in consorts(m):
        m.move_figure(c, C(c.position.x, 11))
    for square in [C(x, y) for x in range(12) for y in range(2, 9)]:
        m.move_figure(mage, square)
        assert enc.death_bolt_hit(mage) is mage, square
    for x, mirrored in ((5, 6), (3, 8), (0, 11)):
        m.move_figure(mage, C(x, 3))
        left = enc.death_bolt_hit(mage), [h['coords'] for h in highlights(enc, mage)]
        m.move_figure(mage, C(mirrored, 3))
        right = [h['coords'] for h in highlights(enc, mage)]
        assert {(c.x, c.y) for c in left[1][0]} == {(11 - c.x, c.y) for c in right[0]}


def highlights(enc, target):
    enc._mark([target])
    return [h for h in enc.get_cell_highlights() if h['kind'] == 'zone']


def test_chain_of_demise():
    """Hits everyone in reach once, 1 more damage each jump, each streak from the target before."""
    struck = set()
    for seed in range(10):
        random.seed(seed)
        s, m, enc, boss = start()
        m.move_figure(consorts(m)[0], C(1, 2))
        kill(consorts(m)[0])
        m.move_figure(consorts(m)[0], C(2, 3))
        recorder = TraceStepRecorder(s)
        with combat_trace.recording(recorder):
            av.chain_of_demise(enc, boss)
        attacks = [st for st in recorder.steps if st['kind'] == 'attack']
        assert len(attacks) > 1  # not always everyone: it can jump past someone
        assert [a['elemental'] for a in attacks] == list(range(1, len(attacks) + 1))
        assert len({a['target']['id'] for a in attacks}) == len(attacks)
        struck |= {a['target']['name'] for a in attacks}
        for before, after in zip(attacks, attacks[1:]):
            assert after['source']['id'] == boss.id and after['source']['position'] == before['target']['position']
    assert struck == {'Warrior', 'Priest', 'Mage', CONSORT_NAME, SPIRIT_NAME}


def test_soul_binding():
    _, m, enc, boss = start()
    warrior, priest, mage = (hero(m, n) for n in ('Warrior', 'Priest', 'Mage'))
    for h in (warrior, priest, mage):
        h.max_health = h.current_health = 100
    no_defense(warrior, priest, mage)
    m.move_figure(warrior, C(0, 0)), m.move_figure(priest, C(1, 0)), m.move_figure(mage, C(6, 0))
    av.soul_binding(enc, boss)
    link, = enc.soul_links
    assert set(link['heroes']) in ({warrior, priest}, {mage, priest})  # the closest to whoever was picked
    enc.soul_links = [{'heroes': (warrior, priest), 'damage': 1}]
    hits = record_hits(m)
    for _ in range(3):
        enc.resolve_soul_links()
    assert [h[3] for h in hits] == [1, 1, 2, 2, 3, 3] and {h[1] for h in hits} == {'Warrior', 'Priest'}
    m.move_figure(priest, C(7, 0))
    assert enc.soul_links and priest.get_effect('soul_bound') == 4
    m.move_figure(priest, C(8, 0))
    assert not enc.soul_links and not priest.get_effect('soul_bound') and not warrior.get_effect('soul_bound')
    enc.soul_links = [{'heroes': (warrior, priest), 'damage': 1}]
    kill(priest)
    assert not enc.soul_links
    # Two players: two links, nobody in both, and a third card only links whoever is left
    _, m, enc, boss = start(PARTY * 2, 'duo')
    av.soul_binding(enc, boss)
    assert len(enc.soul_links) == 2 and len({h for l in enc.soul_links for h in l['heroes']}) == 4
    for _ in range(4):
        av.soul_binding(enc, boss)
    assert len(enc.soul_links) == 5


def test_sweet_venom_and_poison():
    s, m, enc, boss = start()
    warrior = hero(m, 'Warrior')
    no_defense(warrior)
    m.deal_damage(boss, warrior, 2, 0)
    assert not warrior.get_condition(Condition.POISON)
    av.sweet_venom(enc, boss)
    warrior.add_condition(Condition.SHIELDED, 1)
    m.deal_damage(boss, warrior, 2, 0)
    m.deal_damage(consorts(m)[0], warrior, 0, 1)
    assert warrior.get_condition(Condition.POISON) == 2  # not for what the shield took
    enc.sweet_venom = False
    warrior.physical_def = warrior.elemental_def = 2  # no help against Poison
    warrior.current_health = 10
    for left in (1, None):
        m.events.trigger(GameEvent.END_FIGURE_ACTION, figure=warrior)
        assert warrior.get_condition(Condition.POISON) == left
    assert warrior.current_health == 8
    # The whole enemy turn: a Consort's hit and a Deathbolt count too
    s, m, enc, boss = start()
    for h in m.get_figures_by_type(FigureType.HERO):
        h.max_health = h.current_health = 100
        no_defense(h)
    m.move_figure(consorts(m)[0], C(0, 3))
    m.move_figure(hero(m, 'Mage'), C(8, 6))
    enc._mark([hero(m, 'Mage')])
    card(enc, 'Sweet Venom')
    s.action_end_turn()
    for h in s.map.get_figures_by_type(FigureType.HERO):
        assert (h.get_condition(Condition.POISON) or 0) == 100 - h.current_health
    assert hero(s.map, 'Mage').current_health == 92  # Deathbolt and her attack
    assert not s.map.encounter.sweet_venom


def test_unholy_ground():
    s, m, enc, boss = start()
    av.queen_of_decay(enc, boss)
    center = next(c for c in enc.unholy_ground if all(m.distance_between(c, o) <= 1 for o in enc.unholy_ground)
                  and any(h.position == c for h in m.get_figures_by_type(FigureType.HERO)))
    assert set(enc.unholy_ground) == set(m.get_squares_within_distance(center, 1))
    kill(consorts(m)[0])
    spirit, consort, warrior, mage = spirits(m)[0], consorts(m)[0], hero(m, 'Warrior'), hero(m, 'Mage')
    enc.unholy_ground = [spirit.position, consort.position, warrior.position, boss.position]
    no_defense(spirit, warrior, boss)
    before = warrior.current_health, boss.current_health, mage.current_health
    enc.resolve_unholy_ground(boss)
    assert (warrior.current_health, boss.current_health, mage.current_health) == (before[0] - 1, before[1], before[2])  # not Aveliss
    assert spirit.current_health == 2 and consort.current_health == 24
    assert warrior.move == 1 and mage.move > 1 and boss.move == 3
    enc.resolve_unholy_ground(boss)
    assert warrior.get_condition(Condition.SLOWED) == 1  # it doesn't pile up
    # Slowed lasts through each one's next turn
    for figure in (spirit, consort, boss):
        m.events.trigger(GameEvent.END_FIGURE_ACTION, figure=figure)
    assert consort.move == 1 and boss.move == 3


def test_everything_she_does_comes_after_her_minions():
    """Deathbolts, Unholy Ground, Chain of Demise, her attack and Soul Binding, in that order."""
    s, m, enc, boss = start()
    for h in m.get_figures_by_type(FigureType.HERO):
        h.max_health = h.current_health = 100
    warrior, priest, mage = (hero(m, n) for n in ('Warrior', 'Priest', 'Mage'))
    kill(consorts(m)[0])
    m.move_figure(spirits(m)[0], C(1, 3)), m.move_figure(consorts(m)[0], C(0, 3))
    m.move_figure(warrior, C(0, 2)), m.move_figure(priest, C(10, 0)), m.move_figure(mage, C(8, 8))
    card(enc, 'Chain of Demise')
    order = []
    for name in ('resolve_death_bolts', 'resolve_unholy_ground', 'play_card', 'activate', 'resolve_soul_links'):
        def wrapped(*args, _name=name, _real=getattr(enc, name)):
            order.append(args[0].name if _name == 'activate' else _name)
            return _real(*args)
        setattr(enc, name, wrapped)
    enc.perform_boss_turn()
    assert order == [CONSORT_NAME, SPIRIT_NAME, 'resolve_death_bolts', 'resolve_unholy_ground', 'play_card', boss.name,
                     'resolve_soul_links'], order


def test_frenzy():
    for mode, heroes in (('normal', PARTY), ('duo', PARTY * 2)):
        s, m, enc, boss = start(heroes, mode)
        for h in m.get_figures_by_type(FigureType.HERO):
            h.max_health = h.current_health = 1000
        m.move_figure(boss, C(5, 2))
        for i, c in enumerate(consorts(m)):
            m.move_figure(c, C(1 + 2 * i, 2))
        stats = {h.name: (h.physical_def, h.elemental_def, h.targeting_parameters[PRIORITY])
                 for h in m.get_figures_by_type(FigureType.HERO)}
        for actions in (2, 3, 4):
            card(s.map.encounter, 'Stolen Power' if actions == 2 else 'Deathbolt Volley')
            hits = record_hits(s.map)
            s.action_end_turn()
            by = lambda name: sum(h[0] == name and h[2] > 0 for h in hits)
            assert by(boss.name) == actions, (mode, actions, hits)
            count = len(consorts(s.map))
            assert by(CONSORT_NAME) == (actions * count if mode == 'duo' else count), (mode, actions, hits)
            assert stats == {h.name: (h.physical_def, h.elemental_def, h.targeting_parameters[PRIORITY])
                             for h in s.map.get_figures_by_type(FigureType.HERO)}
        m, enc = s.map, s.map.encounter
        assert enc.frenzy == 5 and enc.boss().get_effect('frenzy') == 5
        kill(consorts(m)[0])
        assert enc.frenzy == 0 and not any(f.get_effect('frenzy') for f in m.figures)
        card(enc, 'Deathbolt Volley')
        hits = record_hits(m)
        s.action_end_turn()
        assert sum(h[0] == boss.name and h[2] > 0 for h in hits) == 1


def test_frenzied_attacks_spread_out():
    """Each strike makes its target less of one, and easier to hurt, until she's done."""
    for seed in range(20):
        random.seed(seed)
        _, m, enc, boss = start()
        warrior, priest, mage = (hero(m, n) for n in ('Warrior', 'Priest', 'Mage'))
        for h in (warrior, priest, mage):
            h.max_health = h.current_health = 100
        m.move_figure(warrior, C(4, 8)), m.move_figure(priest, C(6, 8)), m.move_figure(mage, C(0, 0))
        warrior.targeting_parameters[PRIORITY] = 1
        enc.frenzy = 4
        seen = []
        defense = warrior.physical_def
        m.events.register(GameEvent.DAMAGE_TAKEN, lambda figure, **kwargs: seen.append((figure.name, figure.physical_def)))
        enc.activate(boss)
        names = [n for n, _ in seen]
        assert names[0] == 'Warrior' and sorted(names[1:3]) in (['Priest', 'Warrior'], ['Priest', 'Priest'])
        assert [d for n, d in seen if n == 'Warrior'] == [defense + i for i in range(names.count('Warrior'))]
        assert warrior.physical_def == defense and warrior.targeting_parameters[PRIORITY] == 1


def test_deck():
    _, _, enc, _ = start()
    for _ in range(5):
        names = []
        while enc.next_card['name'] != 'Stolen Power':
            names.append(enc.next_card['name'])
            enc.get_next_card()
        assert sorted(names) == ['Chain of Demise', 'Deathbolt Volley', 'Queen of Decay', 'Soul Binding', 'Sweet Venom']
        enc.get_next_card()


def test_whole_fights():
    """Many rounds with everyone hard to kill and Consorts dying along the way; undo restores it all."""
    for mode, heroes in (('normal', PARTY), ('heroic', PARTY), ('duo', PARTY * 2)):
        for seed in range(2):
            random.seed(seed)
            s, m, _, _ = start(heroes, mode)
            for h in m.get_figures_by_type(FigureType.HERO):
                h.max_health = h.current_health = 400
            s._take_snapshot()
            for r in range(20):
                if s.phase != 'hero_turn':
                    break
                if r % 4 == 3:
                    kill(consorts(s.map)[0])
                recorder = TraceStepRecorder(s)
                with combat_trace.recording(recorder):
                    s.action_end_turn()
                json.dumps([recorder.steps[-1], serialize_session(s)])
                occupied = [(c.x, c.y) for f in s.map.figures if f.solid for c in s.map.squares_of(f)]
                assert len(occupied) == len(set(occupied))
                assert len(consorts(s.map)) == (2 if mode == 'duo' else 1)
            assert s.map.current_round > 10, (mode, seed, s.map.current_round)
            s.action_restart_round()
            serialize_session(s)


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith('test_'):
            with contextlib.redirect_stdout(io.StringIO()):
                test()
            print(f"✓ {name}")
    print("\nAll Aveliss tests passed!")
