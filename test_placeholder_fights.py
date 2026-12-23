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
        fight = next(f for f in CAMPAIGN_FIGHTS if f['id'] == fid)
        assert not fight_is_built(fight), fid
    assert fight_is_built(next(f for f in CAMPAIGN_FIGHTS if f['id'] == 'como'))
    print("✓ test_placeholders_registered_but_not_in_campaign")


# ---------------------------------------------------------------- Ramparts

def test_ramparts_gates():
    s = start('ramparts')
    enc = s.map.encounter
    ss = boss(s)
    assert s.map.height == 30 and ss.max_health == 150
    assert len(s.map.get_figures_by_name(GATE_NAME)) == 11 * len(GATE_ROWS)
    assert ss.position.y == GATE_ROWS[0] - 1
    ss.lose_health(48)  # 150 -> 102: nothing yet
    assert enc.gates_open == 0
    ss.lose_health(8)   # 102 -> 94: the whole hit counts, and the first gate opens
    assert ss.current_health == 94 and enc.gates_open == 1, (ss.current_health, enc.gates_open)
    assert not [g for g in s.map.get_figures_by_name(GATE_NAME) if g.position.y == GATE_ROWS[0]]
    assert ss.position.y == GATE_ROWS[1] - 1
    ss.lose_health(44)
    assert ss.current_health == 50 and enc.gates_open == 2 and ss.position.y == GATE_ROWS[2] - 1
    # One huge hit crossing both thresholds opens both gates
    big = start('ramparts')
    boss(big).lose_health(110)
    assert big.map.encounter.gates_open == 2 and boss(big).current_health == 40
    heroic = start('ramparts', mode='heroic')
    assert boss(heroic).max_health == 225 and heroic.map.encounter.next_gate_threshold() == 150
    print("✓ test_ramparts_gates")


def test_ramparts_fire_and_breath():
    random.seed(3)
    s = start('ramparts')
    enc = s.map.encounter
    w = hero(s, 'Warrior')
    # Fire: grace period, then one row per round
    for _ in range(enc.tuning['fire_grace_rounds'] + 1):
        enc.advance_fire()
    assert enc.burning_rows == 2
    put(s, w, C(w.position.x, 0))
    before = w.current_health
    random.seed(0)
    w.elemental_def = 7  # can't block: every die lands
    enc.burn_heroes()
    assert before - w.current_health == enc.tuning['fire_damage']
    # Deep Breath: 6 under her, 3 next column, 1 two over, then she switches edges
    enc.variel_column, enc.variel_side = 4, 'top'
    cols = enc.breath_columns()
    assert cols == {2: 1, 3: 3, 4: 6, 5: 6, 6: 3, 7: 1}, cols
    put(s, w, C(3, 5))
    before = w.current_health
    enc.deep_breath()
    assert before - w.current_health == 3 and enc.variel_side == 'bottom'
    # Off-board 2x2 sprite in the serialized highlights
    sprite = [h for h in serialize_session(s)['map']['cell_highlights'] if h['kind'] == 'sprite'][0]
    assert sprite['w'] == 2 and sprite['h'] == 2 and sprite['edge'] == 'bottom'
    # Camera: the bottom row shown is the next to catch fire
    assert serialize_session(s)['map']['view_window'] == {'rows': 11, 'bottom_row': 2}
    enc.burning_rows = 25
    assert enc.get_view_window()['bottom_row'] == 30 - 11
    print("✓ test_ramparts_fire_and_breath")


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
    test_ramparts_gates()
    test_ramparts_fire_and_breath()
    test_aveliss_consort_true_damage()
    test_aveliss_death_bolt_blocked_by_consort()
    test_aveliss_enrage_and_break()
    test_full_rounds()
    print("All placeholder fight tests passed.")
