"""Placeholder scaffolding for campaign fights 3 and 4 (Blazing Ramparts, Aveliss)
plus the engine pieces they added (line_of_sight.py, off-board sprite highlights).
Plain script like the other tests: run the whole file."""
import os
import random
os.environ.setdefault('TABLERAID_LOG_DIR', 'off')

from coords import Coords
from figure import Figure, FigureType
from api.game_session import GameSession, ENCOUNTER_REGISTRY
from api.campaign_session import CAMPAIGN_FIGHTS, fight_is_built
from api.serializers import serialize_session
from line_of_sight import squares_on_line, first_figure_on_line, has_line_of_sight
from encounters.encounter_ramparts import GATE_ROWS, GATE_NAME
from game_targeting import TargetingContext
from encounters.encounter_aveliss import CONSORT_NAME


def C(x, y):
    return Coords(x, y)


def start(encounter, heroes=('Warrior', 'Priest', 'Mage'), mode='normal'):
    s = GameSession()
    s.start_simple(encounter, list(heroes), mode=mode)
    for c in list(s.placement_zone)[:len(s.placement_queue)]:
        s.action_place_hero(c.x, c.y)
    return s


def boss(s):
    return s.map.get_figures_by_type(FigureType.BOSS)[0]


def hero(s, name):
    return next(h for h in s.map.get_figures_by_type(FigureType.HERO) if h.name == name)


def put(s, figure, coords):
    """Teleport a figure (test setup only)."""
    s.map.move_figure(figure, coords)


# ---------------------------------------------------------------- line of sight

def test_squares_on_line():
    assert squares_on_line(C(0, 0), C(3, 0)) == [C(1, 0), C(2, 0), C(3, 0)]
    # A perfect diagonal slips between diagonal neighbours unless corners block
    assert squares_on_line(C(0, 0), C(2, 2)) == [C(1, 1), C(2, 2)]
    assert C(0, 1) in squares_on_line(C(0, 0), C(2, 2), corners_block=True)
    # Symmetric (same squares either way), ordered from the origin
    there = squares_on_line(C(5, 5), C(1, 3))
    back = squares_on_line(C(1, 3), C(5, 5))
    assert set(there[:-1]) == set(back[:-1]) and there[0] == C(4, 5) and there[-1] == C(1, 3)
    assert squares_on_line(C(4, 4), C(4, 4)) == []
    print("✓ test_squares_on_line")


def test_first_figure_on_line():
    s = start('aveliss')
    av = boss(s)
    target = hero(s, 'Mage')
    for f in s.map.get_figures_by_type([FigureType.HERO, FigureType.MINION]):
        put(s, f, C(f.position.x, f.position.y))  # no-op, keeps positions valid
    consort = s.map.get_figures_by_name(CONSORT_NAME)[0]
    put(s, av, C(5, 8))
    put(s, consort, C(5, 6))
    put(s, target, C(5, 2))
    assert first_figure_on_line(s.map, av.position, target.position, ignore=(av,)) is consort
    assert not has_line_of_sight(s.map, av.position, target.position)
    put(s, consort, C(6, 6))
    other = [f for f in s.map.figures if f.position and f.position.x == 5 and 2 < f.position.y < 8 and f is not av]
    for f in other:
        put(s, f, C(0, f.position.y))
    assert first_figure_on_line(s.map, av.position, target.position, ignore=(av,)) is target
    print("✓ test_first_figure_on_line")


# ---------------------------------------------------------------- registry / campaign

def test_placeholders_registered_but_not_in_campaign():
    for fid in ('ramparts', 'aveliss'):
        assert fid in ENCOUNTER_REGISTRY
    assert fight_is_built(next(f for f in CAMPAIGN_FIGHTS if f['id'] == 'ramparts'))
    assert not fight_is_built(next(f for f in CAMPAIGN_FIGHTS if f['id'] == 'aveliss'))
    assert fight_is_built(next(f for f in CAMPAIGN_FIGHTS if f['id'] == 'como'))
    print("✓ test_placeholders_registered_but_not_in_campaign")


# ---------------------------------------------------------------- Ramparts

def test_ramparts_setup():
    s = start('ramparts')
    enc = s.map.encounter
    ss = boss(s)
    assert (s.map.width, s.map.height) == (11, 22)
    assert ss.max_health == 120 and ss.physical_dmg == 5 and ss.base_move == 3 and ss.position == C(5, 9)
    kinds = {f.get_effect('cult_type'): f.position for f in s.map.get_figures_by_type(FigureType.MINION)}
    assert kinds['pyromancer'] == C(3, 9) and kinds['sniper'] == C(7, 9), kinds
    assert kinds['legionnaire'].y == 5 and kinds['assassin'].y == 5
    assert kinds['legionnaire'].x <= 2 and kinds['assassin'].x >= 8
    # Gates block rows 11 and 17; edges have drops
    for row in GATE_ROWS:
        assert all(enc.is_drop(C(x, row)) or s.map.get_square_contents(C(x, row))[0].name == GATE_NAME for x in range(11))
    assert enc.is_drop(C(0, 0)) and enc.is_drop(C(10, 0)) and not enc.is_drop(C(2, 0))
    print("✓ test_ramparts_setup")


def test_ramparts_gates():
    s = start('ramparts')
    enc = s.map.encounter
    ss = boss(s)
    ss.lose_health(38)  # 120 -> 82: nothing yet
    assert enc.gates_open == 0
    minions = len(s.map.get_figures_by_type(FigureType.MINION))
    ss.lose_health(8)   # 82 -> 74: the whole hit counts, gate 1 opens
    assert ss.current_health == 74 and enc.gates_open == 1
    assert not [g for g in s.map.get_figures_by_name(GATE_NAME) if g.position.y == GATE_ROWS[0]]
    assert ss.position == C(5, 9) and len(s.map.get_figures_by_type(FigureType.MINION)) == minions + 4
    ss.lose_health(34)
    assert enc.gates_open == 2 and ss.position == C(5, 9) and enc.next_gate_threshold() is None
    big = start('ramparts')
    boss(big).lose_health(90)
    assert big.map.encounter.gates_open == 2 and boss(big).current_health == 30
    heroic = start('ramparts', mode='heroic')
    assert boss(heroic).max_health == 180 and heroic.map.encounter.next_gate_threshold() == 120
    print("✓ test_ramparts_gates")


def test_ramparts_round_schedule():
    random.seed(5)
    s = start('ramparts')
    enc = s.map.encounter
    assert enc.upcoming_card(1)['name'] == 'Sound the Horns'
    assert enc.upcoming_card(3)['name'].endswith('Deep Breath')
    assert enc.upcoming_card(2) in enc.card_list
    for x, allowed in [(0, {0}), (1, {1}), (9, {8}), (10, {9}), (5, {4, 5})]:
        for _ in range(10):
            assert enc.breath_column_for(x) in allowed, x
    for h in s.map.get_figures_by_type(FigureType.HERO):
        h.current_health = h.max_health = 999  # survive to watch the schedule
    s.action_end_turn()  # round 1: Horns, row 1 catches fire, Vari'el not here yet
    assert enc.burning_rows == 1 and enc.variel_column is None
    s.action_end_turn()  # round 2: a card, Vari'el lines up on top
    assert enc.variel_side == 'top' and len(enc.deck) == 3 and len(enc.pending_summons) == 0
    s.action_end_turn()  # round 3: breath, she's gone
    assert enc.variel_column is None and len(enc.deck) == 3
    s.action_end_turn()  # round 4: next card, she lines up on the bottom
    assert enc.variel_side == 'bottom' and len(enc.deck) == 2
    print("✓ test_ramparts_round_schedule")


def test_ramparts_fire_and_breath():
    s = start('ramparts')
    enc = s.map.encounter
    w = hero(s, 'Warrior')
    w.current_health = w.max_health = 99
    w.elemental_def = 7  # can't block: every die lands
    put(s, w, C(5, 0))
    enc.advance_fire()
    before = w.current_health
    enc.burn_heroes()
    assert before - w.current_health == enc.tuning['fire_damage']
    put(s, w, C(5, 4))
    enc.fire_squares.add(C(5, 4))  # fireball fire
    before = w.current_health
    enc.burn_heroes()
    assert before - w.current_health == enc.tuning['fire_damage']
    enc.variel_column, enc.variel_side = 4, 'top'
    assert enc.breath_columns() == {2: 1, 3: 3, 4: 6, 5: 6, 6: 3, 7: 1}
    put(s, w, C(3, 0))  # in a burning row: still hit
    before = w.current_health
    enc.deep_breath()
    assert before - w.current_health == 3 and enc.variel_column is None
    enc.variel_column, enc.variel_side = 4, 'bottom'
    sprite = [h for h in serialize_session(s)['map']['cell_highlights'] if h['kind'] == 'sprite'][0]
    assert sprite['w'] == 2 and sprite['edge'] == 'bottom'
    assert serialize_session(s)['map']['view_window'] == {'rows': 11, 'bottom_row': 1}
    print("✓ test_ramparts_fire_and_breath")


def test_ramparts_cards():
    from encounters.encounter_ramparts import (card_crushing_smash, card_fires_of_the_dragonqueen,
                                              card_mortal_cleave, card_from_the_shadows, DROP_NAME)
    random.seed(1)
    s = start('ramparts')
    enc = s.map.encounter
    ss = boss(s)
    w, p, m = hero(s, 'Warrior'), hero(s, 'Priest'), hero(s, 'Mage')
    for h in (w, p, m):
        h.current_health = h.max_health = 999
        h.physical_def = h.elemental_def = 7
    for f in s.map.get_figures_by_type(FigureType.MINION):
        s.map.remove_figure(f)
    # Fires of the Dragonqueen: stacks on him
    card_fires_of_the_dragonqueen(enc, ss)
    card_fires_of_the_dragonqueen(enc, ss)
    assert ss.elemental_dmg == 2 and ss.get_effect('dragonflame') == 2
    # Mortal Cleave hits every adjacent hero
    put(s, ss, C(5, 5)); put(s, w, C(5, 4)); put(s, p, C(4, 6)); put(s, m, C(8, 8))
    hp = (w.current_health, p.current_health, m.current_health)
    card_mortal_cleave(enc, ss)
    assert w.current_health == hp[0] - 7 and p.current_health == hp[1] - 7 and m.current_health == hp[2]
    # Crushing Smash: +2 to target and the cone behind, cone crumbles, then a hero there falls
    put(s, ss, C(5, 8)); put(s, w, C(5, 7)); put(s, p, C(5, 5)); put(s, m, C(9, 2))
    hp = (w.current_health, p.current_health)
    w.targeting_parameters[TargetingContext.TARGETING_PRIORITY] = 5
    card_crushing_smash(enc, ss)
    assert w.current_health == hp[0] - 9 and p.current_health == hp[1] - 9, (hp, w.current_health, p.current_health)
    assert C(5, 7) in enc.crumbling and C(5, 5) in enc.crumbling
    enc.collapse_crumbling()
    assert w not in s.map.figures and p not in s.map.figures and enc.is_drop(C(5, 7))
    # From the Shadows: teleports next to the other hero, as far from himself as possible
    s2 = start('ramparts')
    enc2, ss2 = s2.map.encounter, boss(s2)
    for f in s2.map.get_figures_by_type(FigureType.MINION):
        s2.map.remove_figure(f)
    w2, p2 = hero(s2, 'Warrior'), hero(s2, 'Priest')
    put(s2, ss2, C(5, 8)); put(s2, w2, C(5, 7)); put(s2, p2, C(5, 3)); put(s2, hero(s2, 'Mage'), C(4, 0))
    w2.targeting_parameters[TargetingContext.TARGETING_PRIORITY] = 5
    hero(s2, 'Mage').targeting_parameters[TargetingContext.ENEMY_TARGETABLE] = False
    card_from_the_shadows(enc2, ss2)
    assert ss2.position.y == 2 and abs(ss2.position.x - 5) <= 1, ss2.position
    print("✓ test_ramparts_cards")


# ---------------------------------------------------------------- Aveliss

def test_aveliss_consort_true_damage():
    s = start('aveliss')
    av = boss(s)
    consort = s.map.get_figures_by_name(CONSORT_NAME)[0]
    consort.physical_def = consort.elemental_def = 1  # would block every die from anyone else
    w = hero(s, 'Warrior')
    assert s.map.deal_damage(w, consort, 3, 0) == 0
    assert s.map.deal_damage(av, consort, 3, 2) == 5
    print("✓ test_aveliss_consort_true_damage")


def test_aveliss_death_bolt_blocked_by_consort():
    s = start('aveliss')
    enc = s.map.encounter
    av = boss(s)
    consort = s.map.get_figures_by_name(CONSORT_NAME)[0]
    mage = hero(s, 'Mage')
    put(s, consort, C(5, 6))
    put(s, mage, C(5, 3))
    for f in s.map.figures:
        if f not in (av, consort, mage) and f.position and f.position.x == 5 and f.figure_type != FigureType.MARKER:
            put(s, f, C(0, f.position.y))
    enc.death_bolt_target = mage
    assert enc.death_bolt_hit() is consort
    hp = consort.current_health
    enc.resolve_death_bolt()
    assert consort.current_health == hp - enc.tuning['death_bolt_damage']  # true damage from Aveliss
    assert enc.death_bolt_target is None
    print("✓ test_aveliss_death_bolt_blocked_by_consort")


def test_aveliss_enrage_and_break():
    s = start('aveliss')
    enc = s.map.encounter
    from encounters.encounter_aveliss import enrage, chain_of_demise
    from game_targeting import TargetingContext as T
    av = boss(s)
    enrage(enc, av)
    w = hero(s, 'Warrior')
    base = w.targeting_parameters[T.TARGETING_PRIORITY]
    w.physical_def = 7
    s.map.deal_damage(av, w, 1, 0)
    s.map.deal_damage(av, w, 1, 0)
    assert w.targeting_parameters[T.TARGETING_PRIORITY] == base - 2
    enc._restore_threat()
    assert w.targeting_parameters[T.TARGETING_PRIORITY] == base
    consort = s.map.get_figures_by_name(CONSORT_NAME)[0]
    consort.lose_health(consort.current_health)
    assert not enc.enraged and enc.enrages_broken == 1 and enc.deck[-1]['name'] == 'Enrage'
    # Chain of Demise runs without error and never hits the same figure twice
    chain_of_demise(enc, av)
    print("✓ test_aveliss_enrage_and_break")


def test_chain_of_demise_jumps():
    """Hits everyone in reach once, 1 more damage each jump, each streak from the target before."""
    import combat_trace
    from api.serializers import TraceStepRecorder
    from encounters.encounter_aveliss import chain_of_demise
    for seed in range(10):
        random.seed(seed)
        s = start('aveliss')
        av = boss(s)
        recorder = TraceStepRecorder(s)
        with combat_trace.recording(recorder):
            chain_of_demise(s.map.encounter, av)
        attacks = [st for st in recorder.steps if st['kind'] == 'attack']
        assert len(attacks) > 1  # the party starts close together
        assert [a['elemental'] for a in attacks] == list(range(1, len(attacks) + 1))
        ids = [a['target']['id'] for a in attacks]
        assert len(set(ids)) == len(ids)
        center = s.map.center_of(av)
        assert attacks[0]['source']['position'] == {'x': center.x, 'y': center.y}
        for before, after in zip(attacks, attacks[1:]):
            assert after['source']['id'] == attacks[0]['source']['id']  # still Aveliss's attack
            assert after['source']['position'] == before['target']['position']
    print("✓ test_chain_of_demise_jumps")


# ---------------------------------------------------------------- whole fights

def play_rounds(encounter, rounds, mode='normal', seed=0):
    """End turns without acting: exercises every enemy-turn code path, snapshot/restore
    included (restart round), and serialization each round."""
    random.seed(seed)
    s = start(encounter, mode=mode)
    for r in range(rounds):
        if s.phase == 'game_over':
            break
        s.action_end_turn()
        serialize_session(s)
        if r == 2 and s.phase != 'game_over':
            s.action_restart_round()
    return s


def test_full_rounds():
    for enc in ('ramparts', 'aveliss'):
        for mode in ('normal', 'heroic'):
            for seed in range(3):
                s = play_rounds(enc, 30, mode=mode, seed=seed)
                assert s.map.current_round > 1, (enc, mode, seed)  # heroes do nothing, so they may wipe early
    print("✓ test_full_rounds")


if __name__ == "__main__":
    test_squares_on_line()
    test_first_figure_on_line()
    test_placeholders_registered_but_not_in_campaign()
    test_ramparts_setup()
    test_ramparts_gates()
    test_ramparts_round_schedule()
    test_ramparts_fire_and_breath()
    test_ramparts_cards()
    test_aveliss_consort_true_damage()
    test_aveliss_death_bolt_blocked_by_consort()
    test_aveliss_enrage_and_break()
    test_chain_of_demise_jumps()
    test_full_rounds()
    print("All placeholder fight tests passed.")
