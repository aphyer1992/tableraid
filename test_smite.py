"""Mr. Smite, the tutorial fight: weapons and War Stomp schedule, Firebombs, Fire, the
4-hero limit, and staying out of the campaign. Plain script: run the whole file."""
import os
os.environ.setdefault('TABLERAID_LOG_DIR', 'off')

from api.campaign_session import CAMPAIGN_FIGHTS, CampaignSession
from api.game_session import GameSession
from api.reference import game_reference
from coords import Coords
from encounters.encounter_smite import FIRE_NAME, FIREBOMB_NAME, FIREBOMBS, HAMMER, SWORDS
from figure import Figure, FigureType
from game_events import GameEvent

PARTY = ['Warrior', 'Rogue', 'Mage', 'Priest']


def start(heroes=PARTY, health=500):
    s = GameSession()
    s.start_simple('smite', list(heroes))
    for c in list(s.placement_zone)[:len(s.placement_queue)]:
        s.action_place_hero(c.x, c.y)
    for f in s.map.get_figures_by_type(FigureType.HERO):
        f.max_health = f.current_health = health
    return s


def boss(s):
    return s.map.get_figures_by_type(FigureType.BOSS)[0]


def heroes(s):
    return s.map.get_figures_by_type(FigureType.HERO)


def record_hits(s):
    """List that collects (target, physical, elemental, source) for every hit from now on."""
    hits = []
    s.map.events.register(GameEvent.DAMAGE_TAKEN, lambda figure, damage_dealt, damage_source=None, **kw:
                          hits.append((figure, damage_dealt['physical'], damage_dealt['elemental'], damage_source)))
    return hits


def set_weapon(s, weapon):
    s.map.encounter.weapon = weapon
    boss(s).physical_dmg = s.map.encounter.tuning[f'{weapon}_damage']


def land_bomb(s, coords):
    s.map.add_figure(Figure(FIREBOMB_NAME, FigureType.MARKER), coords, on_occupied='colocate')
    s.map.encounter.land_firebombs()


def put_fire(s, coords):
    """Set a single square on fire (test setup only)."""
    s.map.add_figure(Figure(FIRE_NAME, FigureType.MARKER, hazard_damage=1), coords, on_occupied='colocate')


def test_board_and_stats():
    s = start()
    b = boss(s)
    assert (s.map.width, s.map.height) == (9, 9)
    assert (b.max_health, b.physical_def, b.elemental_def, b.move) == (60, 4, 4, 3)
    print("✓ test_board_and_stats")


def test_weapon_and_stomp_schedule():
    """13 rounds: each weapon for 3 rounds, a War Stomp of 1, 2, 3 in rounds 4, 8, 12."""
    s = start()
    weapon_damage = {SWORDS: 4, FIREBOMBS: 1, HAMMER: 10}
    schedule = [SWORDS] * 3 + [1] + [FIREBOMBS] * 3 + [2] + [HAMMER] * 3 + [3] + [SWORDS]
    for round_number, expected in enumerate(schedule, start=1):
        assert s.map.current_round == round_number
        b = boss(s)
        target = heroes(s)[0]
        if chebyshev_far(b, target):  # stand someone next to him so he always attacks
            s.map.move_figure(target, free_neighbour(s, b.position))
        shown = s.map.encounter.next_card['name']
        before = b.position
        hits = record_hits(s)
        s.action_end_turn()
        physical = [(f, p) for f, p, _, source in hits if source is b and p]
        if isinstance(expected, int):
            assert shown == 'War Stomp'
            assert sorted(p for _, p in physical) == [expected] * 4 and b.position == before
        else:
            assert shown != 'War Stomp'
            assert [p for _, p in physical] == [weapon_damage[expected]], (round_number, physical)
            assert b.move == (1 if expected == HAMMER else 3)
    print("✓ test_weapon_and_stomp_schedule")


def chebyshev_far(a, b):
    return max(abs(a.position.x - b.position.x), abs(a.position.y - b.position.y)) > 1


def free_neighbour(s, coords):
    return next(c for c in s.map.get_horver_neighbors(coords) + s.map.get_diag_neighbors(coords)
                if not s.map.get_square_contents(c))


def test_hammer_slows_him():
    s = start()
    set_weapon(s, HAMMER)
    b = boss(s)
    before = b.position
    s.map.encounter.regular_action(b)
    assert s.map.distance_between(before, b.position) == 1
    print("✓ test_hammer_slows_him")


def test_firebomb_lands_on_the_square_not_the_hero():
    s = start()
    b = boss(s)
    first, second, third, fourth = heroes(s)
    for figure, c in ((first, (4, 2)), (second, (5, 2)), (third, (8, 0)), (fourth, (0, 0))):
        s.map.move_figure(figure, Coords(*c))
    set_weapon(s, FIREBOMBS)
    s.map.encounter.regular_action(b)
    marker, = s.map.get_figures_by_name(FIREBOMB_NAME)
    assert marker.position in [h.position for h in heroes(s)]
    s.map.move_figure(marker, Coords(4, 2))
    hits = record_hits(s)
    s.map.encounter.land_firebombs()
    assert {(f.name, e) for f, _, e, _ in hits} == {(first.name, 4), (second.name, 1)}
    assert not s.map.get_figures_by_name(FIREBOMB_NAME)
    # Fire on the square and all 8 around it
    block = {Coords(x, y) for x in (3, 4, 5) for y in (1, 2, 3)}
    assert {f.position for f in s.map.get_figures_by_name(FIRE_NAME)} == block
    # An overlapping bomb only lights the squares that aren't burning yet; the board edge cuts it off
    land_bomb(s, Coords(4, 2))
    assert len(s.map.get_figures_by_name(FIRE_NAME)) == 9
    land_bomb(s, Coords(4, 1))
    assert len(s.map.get_figures_by_name(FIRE_NAME)) == 12
    land_bomb(s, Coords(8, 8))
    assert len(s.map.get_figures_by_name(FIRE_NAME)) == 16
    print("✓ test_firebomb_lands_on_the_square_not_the_hero")


def test_fire_burns_heroes():
    s = start()
    hero = heroes(s)[0]
    s.map.move_figure(hero, Coords(0, 3))
    put_fire(s, Coords(0, 5))
    hits = record_hits(s)
    s.map.move_figure(hero, Coords(0, 6), path=[Coords(0, 3), Coords(0, 4), Coords(0, 5), Coords(0, 6)])
    assert [(p, e) for _, p, e, _ in hits] == [(0, 1)]  # walked through
    s.map.end_hero_turn()
    assert len(hits) == 1  # not standing in it
    s.map.move_figure(hero, Coords(0, 5))
    s.map.end_hero_turn()
    assert [(f, e) for f, _, e, _ in hits] == [(hero, 1), (hero, 1)]  # ended the turn in it
    print("✓ test_fire_burns_heroes")


def test_fire_burns_smite():
    s = start(heroes=['Warrior'])
    b = boss(s)
    s.map.move_figure(heroes(s)[0], Coords(4, 0))
    for y in (5, 4, 3):
        put_fire(s, Coords(4, y))
    hits = record_hits(s)
    s.action_end_turn()  # he walks 3 squares straight down, all on fire, and stops on the last
    assert b.position == Coords(4, 3)
    assert [e for f, _, e, _ in hits if f is b] == [3, 1]
    print("✓ test_fire_burns_smite")


def test_fire_can_kill_smite_on_the_way():
    s = start(heroes=['Warrior'])
    b = boss(s)
    s.map.move_figure(heroes(s)[0], Coords(4, 2))
    put_fire(s, Coords(4, 5))
    b.elemental_def = 7
    b.current_health = 1
    hits = record_hits(s)
    s.action_end_turn()
    assert s.phase == 'game_over' and s.victory
    assert not [h for h in hits if h[3] is b]  # dead before he could attack
    print("✓ test_fire_can_kill_smite_on_the_way")


def test_party_size_is_per_encounter():
    for encounter, size in (('smite', 4), ('sael', 6)):
        GameSession().start_simple(encounter, ['Warrior'] * size)
        try:
            GameSession().start_simple(encounter, ['Warrior'] * (size + 1))
            assert False, encounter
        except ValueError as e:
            assert str(size) in str(e)
    sizes = {e['id']: (e['party_size'], e['tutorial']) for e in GameSession().get_encounters()}
    assert sizes['smite'] == (4, True)
    assert all(v == (6, False) for k, v in sizes.items() if k != 'smite')
    print("✓ test_party_size_is_per_encounter")


def test_not_in_campaign():
    assert 'smite' not in [f['id'] for f in CAMPAIGN_FIGHTS]
    cs = CampaignSession()
    cs.create(['Warrior'] * 6)
    assert cs.next_fight('normal')['id'] == 'sael'
    entry = next(b for b in game_reference()['bosses'] if b['id'] == 'smite')
    assert entry['tutorial'] and not entry['in_campaign']
    print("✓ test_not_in_campaign")


if __name__ == "__main__":
    test_board_and_stats()
    test_weapon_and_stomp_schedule()
    test_hammer_slows_him()
    test_firebomb_lands_on_the_square_not_the_hero()
    test_fire_burns_heroes()
    test_fire_burns_smite()
    test_fire_can_kill_smite_on_the_way()
    test_party_size_is_per_encounter()
    test_not_in_campaign()
    print("\nAll Mr. Smite tests passed!")
