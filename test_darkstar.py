"""Darkstar, the experimental black hole fight: Event Horizons, stars, Black Holes, his cards, and
pausing the enemy turn while the player bounces a Shooting Star. Plain script: run the whole file."""
import os
os.environ.setdefault('TABLERAID_LOG_DIR', 'off')

from api.campaign_session import CAMPAIGN_FIGHTS
from api.game_session import GameSession
from api.reference import game_reference
from api.replay import Replay
from api.serializers import serialize_session
from coords import Coords
from encounters.encounter_darkstar import (BLACK_HOLE, FALLING_STAR, FORMING_HOLE, INCOMING_FLARE, SHOOTING_STAR,
                                           SUPERNOVA_LAST)
from figure import FigureType
from game_events import GameEvent

PARTY = ['Warrior', 'Paladin', 'Rogue', 'Ranger', 'Mage', 'Priest']


def start(heroes=PARTY, health=500, stars=False, seed=None, items=None):
    """A fight in its first hero turn, heroes along the bottom row. Without `stars`, no Shooting Stars."""
    s = GameSession(allow_overtime=True)
    if seed is None:
        s.start_simple('darkstar', list(heroes), items=items)
    else:
        s.start('darkstar', [(h, h) for h in heroes], seed=seed)
    for x in range(len(s.placement_queue)):
        s.action_place_hero(x, 0)
    for f in all_heroes(s):
        f.max_health = f.current_health = health
    if not stars:
        for f in named(s, SHOOTING_STAR):
            s.map.remove_figure(f)
    return s


def enc(s):
    return s.map.encounter


def boss(s):
    return enc(s).boss()


def all_heroes(s):
    return s.map.get_figures_by_type(FigureType.HERO)


def named(s, name):
    return s.map.get_figures_by_name(name)


def put(s, figure, x, y):
    s.map.move_figure(figure, Coords(x, y))


def record_hits(s):
    """List that collects (hero name, physical, elemental, source name) for every hit from now on."""
    hits = []
    s.map.events.register(GameEvent.DAMAGE_TAKEN, lambda figure, damage_dealt, damage_source=None, **kw:
                          hits.append((figure.name, damage_dealt['physical'], damage_dealt['elemental'],
                                       getattr(damage_source, 'name', damage_source))))
    return hits


def set_card(s, effect):
    cards = enc(s).card_list + [enc(s).supernova]
    enc(s).next_card = next(c for c in cards if c['effect'] == effect)


def play(s, effect):
    getattr(enc(s), f'card_{effect}')(boss(s))
    enc(s)._run_steps()


def no_falling_star(s):
    enc(s).drop_star = lambda: None


def test_stats_and_deck():
    s = start()
    b = boss(s)
    assert (b.max_health, b.physical_def, b.elemental_def, b.move, b.physical_dmg, b.elemental_dmg) == (150, 5, 5, 3, 2, 2)
    e = enc(s)
    e.shuffle_deck()
    names = [c['name'] for c in e.deck]
    assert len(names) == 10 and names.count('Black Hole') == 2 and names.count('Shooting Stars') == 2
    assert SUPERNOVA_LAST and names[-1] == 'Supernova'
    assert len(named(start(stars=True), SHOOTING_STAR)) == 2
    print("✓ test_stats_and_deck")


def test_horizon_shape_and_overlap():
    s = start()
    e, b = enc(s), boss(s)
    assert len(e.horizon_squares()) == 9
    b.add_effect('horizon_radius', 2, overwrite=True)
    squares = e.horizon_squares()
    assert len(squares) == 21 and Coords(7, 7) not in squares and Coords(7, 6) in squares  # 5x5 less its corners
    e.add_black_hole(Coords(8, 5))
    warrior, paladin = all_heroes(s)[:2]
    put(s, warrior, 7, 5)  # in both
    put(s, paladin, 9, 5)  # in the Black Hole's only
    hits = record_hits(s)
    s.map.end_hero_turn()
    assert sorted(hits) == [('Paladin', 1, 0, BLACK_HOLE), ('Warrior', 1, 0, BLACK_HOLE), ('Warrior', 1, 0, 'Darkstar')]
    hits.clear()
    put(s, warrior, 8, 5)  # in the Black Hole itself
    e.hole_damage()
    assert hits == [('Warrior', 4, 0, BLACK_HOLE)]
    print("✓ test_horizon_shape_and_overlap")


def test_falling_stars():
    s = start()
    e, b = enc(s), boss(s)
    b.current_health = 100
    e.add_falling_star(Coords(5, 8))
    star, = named(s, FALLING_STAR)
    assert (star.max_health, star.physical_def, star.elemental_def) == (2, 5, 4)
    # Heroes can walk through it and stand on it, and attack it
    mage = next(h for h in s.heroes if h.name == 'Mage')
    put(s, mage.figure, 5, 9)
    assert {Coords(5, 8)} <= set(mage.get_valid_move_destinations(1))
    assert star in mage.get_valid_attack_targets(2)
    put(s, mage.figure, 5, 8)
    assert named(s, FALLING_STAR)
    # Darkstar's horizon reaches it: 1 Elemental to everyone, and he heals
    hits = record_hits(s)
    put(s, b, 5, 7)
    assert not named(s, FALLING_STAR) and b.current_health == 105
    assert sorted(hits) == sorted((h, 0, 1, FALLING_STAR) for h in PARTY)
    # A Black Hole's doesn't heal him. Killing a star does nothing
    e.add_falling_star(Coords(9, 3))
    e.add_black_hole(Coords(9, 2))
    assert not named(s, FALLING_STAR) and b.current_health == 105 and len(hits) == 12
    e.add_falling_star(Coords(0, 9))
    named(s, FALLING_STAR)[0].lose_health(2)
    assert not named(s, FALLING_STAR) and b.current_health == 105 and len(hits) == 12
    print("✓ test_falling_stars")


def test_two_falling_stars_on_a_square():
    s = start()
    for _ in range(2):
        enc(s).add_falling_star(Coords(0, 9))
    hurt, _ = named(s, FALLING_STAR)
    hurt.lose_health(1)
    ranger = next(h for h in s.heroes if h.name == 'Ranger')
    put(s, ranger.figure, 0, 8)
    ranger.activate()
    hits = record_hits(s)
    s.action_basic_attack('Ranger')
    hurt.physical_def = 7
    s.action_select(0, 9)
    assert hits and hurt not in s.map.figures and len(named(s, FALLING_STAR)) == 1  # the weaker one was hit
    print("✓ test_two_falling_stars_on_a_square")


def test_shooting_star_flight():
    s = start(heroes=['Warrior'])
    e = enc(s)

    def fly(x, y, direction):
        e.add_shooting_star(Coords(x, y), direction)
        star, = named(s, SHOOTING_STAR)
        shown, _ = e.star_path(star)
        e._steps = [lambda: e.launch_star(star)]
        e._run_steps()
        end, heading = star.position, star.get_effect('direction')
        s.map.remove_figure(star)
        return end, heading, shown
    assert fly(1, 9, (0, -1)) == (Coords(1, 6), (0, -1), [Coords(1, y) for y in (9, 8, 7, 6)])
    assert fly(1, 6, (1, 1)) == (Coords(3, 8), (1, 1), [Coords(1, 6), Coords(2, 7), Coords(3, 8)])  # 2 diagonals
    ways = {fly(1, 5, (-1, 0))[1] for _ in range(60)}
    assert ways == {(1, 1), (1, 0), (1, -1)}  # off the left wall
    assert fly(1, 9, (-1, 1))[1] == (1, -1)  # out of a corner
    print("✓ test_shooting_star_flight")


def test_shooting_star_grows_horizon():
    s = start()
    e, b = enc(s), boss(s)
    b.current_health = 100
    e.add_shooting_star(Coords(5, 7), (0, -1))  # just outside
    assert named(s, SHOOTING_STAR)
    e.add_falling_star(Coords(3, 5))  # the horizon reaches this one once it has grown
    put(s, b, 5, 6)
    assert not named(s, SHOOTING_STAR) and not named(s, FALLING_STAR)
    assert e.radius(b) == 2 and b.current_health == 110
    e.add_black_hole(Coords(10, 10))
    e.add_shooting_star(Coords(9, 10), (0, -1))
    assert e.radius(named(s, BLACK_HOLE)[0]) == 2 and e.radius(b) == 2 and b.current_health == 110
    print("✓ test_shooting_star_grows_horizon")


def test_bounce_pauses_the_enemy_turn():
    s = start()
    e = enc(s)
    no_falling_star(s)
    set_card(s, 'gravity_crush')
    mage = next(f for f in all_heroes(s) if f.name == 'Mage')
    put(s, mage, 1, 8)
    put(s, all_heroes(s)[0], 8, 3)  # clearly the nearest, so Darkstar heads away from the star
    e.add_shooting_star(Coords(1, 10), (0, -1))
    star, = named(s, SHOOTING_STAR)
    boss_at = boss(s).position
    s.action_end_turn()
    pending = s.controller.pending_interaction
    assert s.phase == 'enemy_turn' and pending['type'] == 'bounce' and 'Mage' in pending['message']
    assert s.map.current_round == 1 and boss(s).position == boss_at  # nothing else has happened yet
    assert mage.conditions == {'Burn': 5}
    s.action_cancel()
    assert s.controller.pending_interaction is not None  # it has to be answered
    serialize_session(s)
    s.action_select(2, 8)  # with 1 of its 3 Move left
    assert star.position == Coords(2, 8) and star.get_effect('direction') == (1, 0)
    assert s.phase == 'hero_turn' and s.map.current_round == 2 and s.controller.pending_interaction is None
    assert boss(s).position != boss_at and not e._steps and not e.turn_paused
    # Bounced from one hero straight into another: that one burns too, and is asked in turn
    ranger = next(f for f in all_heroes(s) if f.name == 'Ranger')
    put(s, ranger, 5, 9)
    put(s, mage, 4, 9)
    star.add_effect('direction', (1, 0), overwrite=True)
    put(s, star, 4, 9)
    s.action_select(5, 9)
    assert ranger.conditions == {'Burn': 5} and 'Ranger' in s.controller.pending_interaction['message']
    s.action_select(5, 8)
    assert star.position == Coords(5, 8) and s.controller.pending_interaction is None
    print("✓ test_bounce_pauses_the_enemy_turn")


def test_hero_walks_into_a_star():
    s = start()
    e = enc(s)
    rogue = next(h for h in s.heroes if h.name == 'Rogue')
    put(s, rogue.figure, 1, 2)
    e.add_shooting_star(Coords(1, 3), (0, -1))
    star, = named(s, SHOOTING_STAR)
    s.action_activate_hero('Rogue')
    s.action_basic_move('Rogue')
    s.action_select(1, 3)
    assert rogue.figure.conditions == {'Burn': 5} and s.controller.pending_interaction['type'] == 'bounce'
    s.action_select(2, 4)
    assert star.position == Coords(2, 4) and star.get_effect('direction') == (1, 1) and s.phase == 'hero_turn'
    s.action_undo()  # takes back the move and everything it caused
    rogue = next(h for h in s.heroes if h.name == 'Rogue')
    assert rogue.figure.position == Coords(1, 2) and not rogue.figure.conditions
    assert named(s, SHOOTING_STAR)[0].position == Coords(1, 3)
    print("✓ test_hero_walks_into_a_star")


def test_charge_into_a_star():
    """Hellchargers asks for an attack right after the move: the bounce is asked for after it."""
    s = start(heroes=['Warrior'], items=[['hellchargers']])
    e = enc(s)
    warrior = s.heroes[0]
    put(s, warrior.figure, 1, 5)
    e.add_shooting_star(Coords(3, 7), (0, 1))
    e.add_falling_star(Coords(3, 8))
    star, = named(s, SHOOTING_STAR)
    s.action_activate_hero('Warrior')
    s.action_cast_ability('Warrior', next(i for i, a in enumerate(warrior.abilities) if a.name == 'Hellchargers'))
    s.action_select(3, 7)
    assert s.controller.pending_interaction['type'] == 'hero_attack'
    s.action_select(3, 8)
    assert s.controller.pending_interaction['type'] == 'bounce'
    assert warrior.figure.conditions == {'Burn': 5} and warrior.figure.current_health == 500  # burned once
    s.action_select(2, 8)
    assert star.position == Coords(2, 8) and s.controller.pending_interaction is None
    print("✓ test_charge_into_a_star")


def test_fires_of_creation():
    s = start()
    hero = all_heroes(s)[0]
    hits = record_hits(s)
    enc(s).ignite(hero, boss(s))
    assert hero.conditions == {'Burn': 5} and not hits
    enc(s).ignite(hero, boss(s))
    assert hero.conditions == {'Burn': 5} and hits == [(hero.name, 0, 6, 'Darkstar')]
    print("✓ test_fires_of_creation")


def test_marks_go_off_next_turn():
    s = start()
    e = enc(s)
    no_falling_star(s)
    e.basic_action = lambda *a, **k: None
    inside, *others = all_heroes(s)
    put(s, inside, 5, 6)
    set_card(s, 'black_hole')
    s.action_end_turn()
    marker, = named(s, FORMING_HOLE)
    assert marker.position != inside.position  # someone outside was preferred
    victim = next(h for h in others if h.position == marker.position)
    assert not named(s, BLACK_HOLE)
    set_card(s, 'solar_flare')
    hits = record_hits(s)
    s.action_end_turn()
    assert [f.position for f in named(s, BLACK_HOLE)] == [victim.position] and not named(s, FORMING_HOLE)
    assert (victim.name, 4, 0, BLACK_HOLE) in hits and (victim.name, 1, 0, BLACK_HOLE) in hits
    flare, = named(s, INCOMING_FLARE)
    centre = next(h for h in all_heroes(s) if h.position == flare.position)
    near = [h for h in all_heroes(s) if s.map.distance_between(h.position, flare.position) <= 1]
    for h in all_heroes(s):
        h.conditions = {}
    set_card(s, 'gravity_crush')
    hits.clear()
    s.action_end_turn()
    assert [h[0] for h in hits if h[2] == 6] == [centre.name]
    assert {h.name for h in all_heroes(s) if h.conditions} == {h.name for h in near}
    assert not named(s, INCOMING_FLARE)
    print("✓ test_marks_go_off_next_turn")


def test_attack_and_gravity_crush():
    for card, expected in (('corona', 1), ('gravity_crush', 3)):
        s = start()
        no_falling_star(s)
        b = boss(s)
        b.add_effect('horizon_radius', 2, overwrite=True)
        for h, (x, y) in zip(all_heroes(s), ((5, 6), (4, 5), (7, 5), (0, 0), (10, 0), (0, 10))):
            put(s, h, x, y)
        set_card(s, card)
        hits = record_hits(s)
        s.action_end_turn()
        assert len([h for h in hits if h[1:] == (2, 2, 'Darkstar')]) == expected, (card, hits)
    print("✓ test_attack_and_gravity_crush")


def test_corona_and_supernova():
    s = start()
    inside, beside, corner, far, *rest = all_heroes(s)
    for h, (x, y) in ((inside, (5, 6)), (beside, (5, 7)), (corner, (7, 7)), (far, (5, 8))):
        put(s, h, x, y)
    hits = record_hits(s)
    play(s, 'corona')
    assert hits == [(h.name, 0, 2, 'Darkstar') for h in (beside, corner)]
    assert [h for h in all_heroes(s) if h.conditions] == [beside, corner]
    hits.clear()
    play(s, 'supernova')
    names = [h.name for h in all_heroes(s) if h is not inside]
    assert [h[0] for h in hits[:5]] == names and all(h[2] == 6 for h in hits)
    assert sorted(h[0] for h in hits[5:]) == sorted([beside.name, corner.name])  # Fires of Creation
    assert not inside.conditions
    print("✓ test_corona_and_supernova")


def test_interstellar_pull():
    s = start()
    e = enc(s)
    warrior, paladin, rogue, ranger, mage, priest = all_heroes(s)
    for h, (x, y) in ((warrior, (5, 10)), (paladin, (5, 6)), (rogue, (10, 10)), (ranger, (5, 7)), (mage, (0, 5)), (priest, (10, 0))):
        put(s, h, x, y)
    e.add_falling_star(Coords(1, 1))
    play(s, 'pull')
    assert warrior.position == Coords(5, 8) and paladin.position == Coords(5, 6)
    assert rogue.position in (Coords(9, 8), Coords(8, 9))  # one diagonal, then the 1 Move left
    assert mage.position == Coords(2, 5) and ranger.position in (Coords(4, 6), Coords(6, 6))  # round the Paladin
    assert named(s, FALLING_STAR)[0].position in (Coords(2, 3), Coords(3, 2))
    # Pulled into a Shooting Star: the pull goes on after the bounce
    s = start(heroes=['Mage'])
    e = enc(s)
    mage, = all_heroes(s)
    put(s, mage, 0, 5)
    e.add_shooting_star(Coords(1, 5), (0, 1))
    e.basic_action = lambda *a, **k: None
    for name in ('launch_star', 'drop_star'):
        setattr(e, name, lambda *a: None)
    set_card(s, 'pull')
    s.action_end_turn()
    assert s.phase == 'enemy_turn' and mage.position == Coords(1, 5)
    s.action_select(1, 6)
    assert s.phase == 'hero_turn' and mage.position == Coords(2, 5)
    print("✓ test_interstellar_pull")


def test_star_cards():
    s = start()
    e = enc(s)
    for _ in range(40):
        play(s, 'shooting_star')
        star, = named(s, SHOOTING_STAR)
        c, (dx, dy) = star.position, star.get_effect('direction')
        assert min(s.map.distance_between(c, i) for i in e.horizon_squares()) >= 3
        corner = c.x in (0, 10) and c.y in (0, 10)
        assert (abs(dx) + abs(dy) == 2) == corner and s.map.coords_in_bounds(Coords(c.x + dx, c.y + dy))
        s.map.remove_figure(star)
    play(s, 'falling_stars')
    a, b = named(s, FALLING_STAR)
    assert a.position != b.position and {a.position, b.position} <= {h.position for h in all_heroes(s)}
    # Nowhere far enough away: still spawns, as far as it can
    boss(s).add_effect('horizon_radius', 6, overwrite=True)
    play(s, 'shooting_star')
    print("✓ test_star_cards")


def test_win_during_a_paused_turn():
    """Burn finishes him after the bounce: the fight waits at the victory choice, then goes on."""
    s = start(heroes=['Warrior'])
    no_falling_star(s)
    e, b = enc(s), boss(s)
    b.current_health, b.elemental_def, b.conditions = 1, 7, {'Burn': 3}
    warrior, = all_heroes(s)
    put(s, warrior, 1, 8)
    e.add_shooting_star(Coords(1, 10), (0, -1))
    set_card(s, 'gravity_crush')
    s.action_end_turn()
    s.action_select(1, 9)
    assert s.phase == 'victory' and s.victory
    s.action_continue_fight()
    assert s.phase == 'hero_turn' and s.map.current_round == 2
    s.action_activate_hero('Warrior')
    print("✓ test_win_during_a_paused_turn")


def test_log_replays_exactly():
    """Whole fights with bounces in them, then re-run from their logs."""
    import random
    bounces = 0
    for seed in range(6):
        s = start(stars=True, seed=seed, health=7)
        pick = random.Random(seed)
        for hero in all_heroes(s):  # start() raised their health, which a replay doesn't know about
            hero.max_health = hero.current_health = next(h.archetype['max_health'] for h in s.heroes if h.figure is hero)
        for _ in range(60):
            if s.phase == 'game_over':
                break
            if s.controller.pending_interaction:
                bounces += s.controller.pending_interaction['type'] == 'bounce'
                c = pick.choice(s.controller.pending_interaction['valid_choices'])
                s.action_select(c['x'], c['y'])
            else:
                movable = [h for h in s.heroes if h.activation_blocker() is None]
                if movable and pick.random() < 0.6:
                    hero = pick.choice(movable)
                    s.action_activate_hero(hero.name)
                    s.action_basic_move(hero.name)
                else:
                    s.action_end_turn()
        replay = Replay(entries=s.game_log.entries)
        while replay.position < len(replay.actions):
            replay.step()
        assert replay.diverged_at is None, seed
        serialize_session(s)
    assert bounces
    print(f"✓ test_log_replays_exactly ({bounces} bounces)")


def test_outside_the_campaign():
    assert 'darkstar' not in [f['id'] for f in CAMPAIGN_FIGHTS]
    listed = {e['id']: e for e in GameSession().get_encounters()}
    assert listed['darkstar']['experimental'] and not listed['darkstar']['tutorial']
    assert not listed['sael']['experimental']
    entry = next(b for b in game_reference()['bosses'] if b['id'] == 'darkstar')
    assert entry['unfinished'] and not entry['in_campaign']
    print("✓ test_outside_the_campaign")


if __name__ == "__main__":
    test_stats_and_deck()
    test_horizon_shape_and_overlap()
    test_falling_stars()
    test_two_falling_stars_on_a_square()
    test_shooting_star_flight()
    test_shooting_star_grows_horizon()
    test_bounce_pauses_the_enemy_turn()
    test_hero_walks_into_a_star()
    test_charge_into_a_star()
    test_fires_of_creation()
    test_marks_go_off_next_turn()
    test_attack_and_gravity_crush()
    test_corona_and_supernova()
    test_interstellar_pull()
    test_star_cards()
    test_win_during_a_paused_turn()
    test_log_replays_exactly()
    test_outside_the_campaign()
    print("\nAll Darkstar tests passed!")
