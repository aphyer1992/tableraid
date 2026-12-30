"""
Darkstar: an experimental black hole boss (Andrew's design). 11x11 board, 6 heroes, not in
the campaign.

Darkstar and every Black Hole have an Event Horizon: all squares within its radius. It hurts
heroes at the end of every turn, and swallows stars. A Falling Star that is swallowed hurts
everyone; a Shooting Star makes that Event Horizon grow. Darkstar heals when he swallows one.

Enemy turn, one step at a time (_steps): Shooting Stars fly, Darkstar moves and attacks, his
card, squares marked last turn resolve, Black Holes crush, Event Horizons hurt, a Falling Star
appears. A Shooting Star that hits a hero stops the turn until the player picks where it
bounces, so what is left of the turn waits in _steps and map.finish_boss_turn() runs late.

Decided here because the design leaves it open: see docs/ENCOUNTER_DESIGNS.md, Darkstar.
"""

import math
import random

import combat_trace
from attack_colors import ARCANE, FIRE
from coords import Coords
from encounters.encounter_base import EncounterBase, NORMAL
from encounters.enemy_ai import chebyshev, choose_target_hero, make_enemy_move
from figure import Figure, FigureType
from game_conditions import Condition
from game_events import GameEvent
from game_targeting import TargetingContext

# Supernova is always the last card before the deck is reshuffled. False: shuffled in like the rest.
SUPERNOVA_LAST = True

BOARD_SIZE = 11
BOSS_START = (5, 5)
# Where the first Shooting Stars start, and the way each is heading (dx, dy)
SHOOTING_STAR_STARTS = [((1, 10), (0, -1)), ((9, 10), (0, -1))]

FALLING_STAR = 'Falling Star'
SHOOTING_STAR = 'Shooting Star'
BLACK_HOLE = 'Black Hole'
FORMING_HOLE = 'Forming Black Hole'
INCOMING_FLARE = 'Incoming Solar Flare'

DARKSTAR_COLOR = '#ff5a5a'
HOLE_COLORS = ['#b98cff', '#4dd2ff', '#7dff9b', '#ffd24d', '#ff7ad9', '#ff9d4d']  # one per Black Hole, in order
STAR_COLOR = '#ffe58a'

CARDS = [
    {'name': 'Black Hole', 'copies': 2, 'effect': 'black_hole', 'text': (
        "Marks a hero's square, preferring heroes outside every Event Horizon. At the end of the next enemy turn, "
        "a Black Hole appears there.")},
    {'name': 'Shooting Stars', 'copies': 2, 'effect': 'shooting_star', 'text': (
        "A Shooting Star appears on a random square at the edge of the board, preferring squares at least "
        "{spawn_gap} spaces from every Event Horizon. It heads straight in, or diagonally from a corner.")},
    {'name': 'Gravity Crush', 'effect': 'gravity_crush', 'text': (
        "This turn Darkstar's attack hits every hero inside his own Event Horizon.")},
    {'name': 'Interstellar Pull', 'effect': 'pull', 'text': (
        "Each hero and Falling Star outside every Event Horizon is pulled {pull_move} Move toward the nearest one.")},
    {'name': 'Falling Stars', 'effect': 'falling_stars', 'text': (
        "{card_falling_stars} Falling Stars land on random heroes' squares, preferring heroes outside every Event Horizon.")},
    {'name': 'Solar Flare', 'effect': 'solar_flare', 'text': (
        "Marks a hero's square, preferring heroes outside every Event Horizon. At the end of the next enemy turn, "
        "a hero on it takes {flare_damage} Elemental damage, and each hero within Range 1 becomes Burning {burn}.")},
    {'name': 'Corona', 'effect': 'corona', 'text': (
        "Each hero outside every Event Horizon but adjacent to one takes {corona_damage} Elemental damage and becomes Burning {burn}.")},
]
SUPERNOVA = {'name': 'Supernova', 'effect': 'supernova', 'text': (
    "Each hero outside every Event Horizon takes {supernova_damage} Elemental damage and becomes Burning {burn}.")}


class EncounterDarkstar(EncounterBase):
    EXPERIMENTAL = True
    TUNING = {
        NORMAL: {'boss_health': 150, 'defense': 5, 'move': 3, 'physical': 2, 'elemental': 2,
                 'horizon_radius': 1, 'horizon_damage': 1, 'devour_heal': 5, 'burn': 5, 'reburn_damage': 6,
                 'falling_health': 2, 'falling_physical_def': 5, 'falling_elemental_def': 4, 'falling_damage': 1,
                 'star_move': 3, 'hole_damage': 4, 'spawn_gap': 3, 'pull_move': 2, 'card_falling_stars': 2,
                 'flare_damage': 6, 'corona_damage': 2, 'supernova_damage': 6},
    }

    def __init__(self, mode=NORMAL):
        super().__init__(mode)
        self.name = 'Darkstar'
        self.card_list = [self._with_numbers(c) for c in CARDS]
        self.supernova = self._with_numbers(SUPERNOVA)
        self.holes_made = 0
        self.turn_paused = False  # the enemy turn is waiting for the player to bounce a star
        self._steps = []          # what is left of the enemy turn, as functions
        self._running = False
        self._flight = None       # the Shooting Star in flight: {'star', 'left', 'diagonal_costs_2'}
        self.special_tiles = {
            shade: {'coords': [Coords(x, y) for x in range(BOARD_SIZE) for y in range(BOARD_SIZE) if (x + y) % 2 == odd],
                    'color': shade}
            for odd, shade in enumerate(('#10101f', '#14142a'))
        }
        self.shuffle_deck()
        self.get_next_card()

    def _with_numbers(self, card):
        return {**card, 'text': card['text'].format(**self.tuning)}

    # ------------------------------------------------------------------ deck

    def shuffle_deck(self):
        self.deck = [c for c in self.card_list for _ in range(c.get('copies', 1))]
        if not SUPERNOVA_LAST:
            self.deck.append(self.supernova)
        random.shuffle(self.deck)
        if SUPERNOVA_LAST:
            self.deck.append(self.supernova)

    def get_next_card(self):
        if not self.deck:
            self.shuffle_deck()
        self.next_card = self.deck.pop(0)

    # ------------------------------------------------------------------ setup

    def get_map_dimensions(self):
        return (BOARD_SIZE, BOARD_SIZE)

    def get_deployment_zone(self):
        return [(x, y) for x in range(BOARD_SIZE) for y in range(2)]

    def setup_map(self, map):
        t = self.tuning
        boss = Figure('Darkstar', FigureType.BOSS, health=t['boss_health'], physical_def=t['defense'],
                      elemental_def=t['defense'], move=t['move'], physical_dmg=t['physical'],
                      elemental_dmg=t['elemental'], attack_range=1, icon='darkstar', attack_color=ARCANE)
        boss.add_effect('horizon_radius', t['horizon_radius'])
        boss.horizon_color = DARKSTAR_COLOR
        map.add_figure(boss, Coords(*BOSS_START))
        for start, direction in SHOOTING_STAR_STARTS:
            self.add_shooting_star(Coords(*start), direction)
        map.events.register(GameEvent.FIGURE_ADDED, self._something_moved)
        map.events.register(GameEvent.FIGURE_MOVED, self._something_moved)
        map.events.register(GameEvent.HERO_TURN_END, self.horizon_damage)

    # ------------------------------------------------------------------ who is where

    def boss(self):
        bosses = self.map.get_figures_by_type(FigureType.BOSS)
        return bosses[0] if bosses else None

    def heroes(self):
        return self.map.get_figures_by_type(FigureType.HERO)

    def horizons(self):
        """Every figure with an Event Horizon: Darkstar first, then Black Holes, oldest first."""
        boss = self.boss()
        return ([boss] if boss else []) + self.map.get_figures_by_name(BLACK_HOLE)

    def radius(self, source):
        return source.get_effect('horizon_radius')

    def in_horizon(self, source, coords):
        return self.map.distance_between(source.position, coords) <= self.radius(source)

    def horizons_at(self, coords):
        return [h for h in self.horizons() if self.in_horizon(h, coords)]

    def horizon_squares(self):
        return {c for c in self.map.squares if self.horizons_at(c)}

    def corona_squares(self):
        """Squares outside every Event Horizon but adjacent (diagonals count) to one."""
        inside = self.horizon_squares()
        return [c for c in self.map.squares if c not in inside and any(chebyshev(c, i) <= 1 for i in inside)]

    def pick_heroes(self, count=1):
        """Random heroes for a card to aim at, those outside every Event Horizon first."""
        heroes = self.map.get_figures_by_type(FigureType.HERO, {TargetingContext.ENEMY_TARGETABLE: True})
        random.shuffle(heroes)
        heroes.sort(key=lambda h: bool(self.horizons_at(h.position)))
        return heroes[:count]

    # ------------------------------------------------------------------ burning

    def ignite(self, hero, source):
        """Burning, or Fires of Creation if they already are."""
        if hero not in self.map.figures:
            return
        with combat_trace.color(FIRE):
            if hero.get_condition(Condition.BURN):
                print(f"Fires of Creation: {hero.name} is already Burning!")
                self.map.deal_damage(source, hero, 0, self.tuning['reburn_damage'])
            else:
                hero.add_condition(Condition.BURN, self.tuning['burn'])

    # ------------------------------------------------------------------ stars

    def add_falling_star(self, coords):
        t = self.tuning
        star = Figure(FALLING_STAR, FigureType.MINION, health=t['falling_health'], physical_def=t['falling_physical_def'],
                      elemental_def=t['falling_elemental_def'], icon='falling_star', cell_color='#26305c', shares_square=True)
        star.targeting_parameters[TargetingContext.RENDERING_PRIORITY] = -0.5  # drawn under a hero, over markers
        self.map.add_figure(star, coords, on_occupied='colocate')

    def add_shooting_star(self, coords, direction):
        star = Figure(SHOOTING_STAR, FigureType.MARKER, icon='shooting_star')
        star.add_effect('direction', direction)
        self.map.add_figure(star, coords, on_occupied='colocate')

    def _something_moved(self, **_):
        self.settle()

    def settle(self):
        """Apply the rules that hold at every moment: stars inside an Event Horizon are swallowed,
        and a Shooting Star can't share a square with a hero."""
        if self.boss() is None:
            return
        self.swallow_stars()
        for star in self.map.get_figures_by_name(SHOOTING_STAR):
            if self._waiting() or not self.heroes():
                return
            hero = next((f for f in self.map.get_square_contents(star.position) if f.figure_type == FigureType.HERO), None)
            if star in self.map.figures and (hero or star.get_effect('bouncing_off')):
                self.hit_hero(star, hero)

    def swallow_stars(self):
        while True:  # a growing Event Horizon can reach the next star
            for star in self.map.get_figures_by_name(FALLING_STAR) + self.map.get_figures_by_name(SHOOTING_STAR):
                sources = self.horizons_at(star.position)
                if sources:
                    # In several at once, the nearest centre takes it (Darkstar on a tie)
                    self.swallow(star, min(sources, key=lambda s: self.map.distance_between(s.position, star.position)))
                    break
            else:
                return

    def swallow(self, star, source):
        t = self.tuning
        boss, origin = self.boss(), star.position
        print(f"{source.name} swallows a {star.name}!")
        combat_trace.record('banner', text=f"{source.name} swallows a {star.name}!")
        self.map.remove_figure(star)
        if star.name == SHOOTING_STAR:
            source.add_effect('horizon_radius', self.radius(source) + 1, overwrite=True)
            combat_trace.record('banner', text=f"{source.name}'s Event Horizon grows to Radius {self.radius(source)}!")
        else:
            with combat_trace.color(ARCANE), combat_trace.simultaneous():
                combat_trace.record('aoe', source=star, origin=origin, radius=None, physical=0, elemental=t['falling_damage'])
                for hero in self.heroes():
                    self.map.deal_damage(star, hero, 0, t['falling_damage'])
        if source is boss:
            boss.heal(t['devour_heal'], source=boss)

    # ------------------------------------------------------------------ Shooting Stars in flight

    def edge_directions(self, coords):
        """Ways off the wall at `coords` as [diagonal left, straight, diagonal right], or just
        the diagonal from a corner. Empty if the square isn't at the edge."""
        last = BOARD_SIZE - 1
        dx = (coords.x == 0) - (coords.x == last)
        dy = (coords.y == 0) - (coords.y == last)
        if dx and dy:
            return [(dx, dy)]
        if dx or dy:
            return [(dx - dy, dy + dx), (dx, dy), (dx + dy, dy - dx)]
        return []

    def move_star(self, star):
        """One square the way it's heading. Reaching the edge turns it around at random."""
        dx, dy = star.get_effect('direction')
        there = Coords(star.position.x + dx, star.position.y + dy)
        ways_off = self.edge_directions(there)
        if ways_off:
            star.add_effect('direction', random.choice(ways_off), overwrite=True)
        self.map.move_figure(star, there)

    def _step_cost(self, direction, diagonal_costs_2):
        return 2 if all(direction) and diagonal_costs_2 else 1

    def _pay_step(self, direction):
        flight = self._flight
        flight['left'] = max(0, flight['left'] - self._step_cost(direction, flight['diagonal_costs_2']))
        if all(direction):
            flight['diagonal_costs_2'] = not flight['diagonal_costs_2']

    def launch_star(self, star):
        self._flight = {'star': star, 'left': self.tuning['star_move'], 'diagonal_costs_2': False}
        self.fly_star(star)

    def fly_star(self, star):
        """Move it one square, and come back for the next until it runs out of Move."""
        if star not in self.map.figures:
            self._flight = None
            return
        direction = star.get_effect('direction')
        if self._step_cost(direction, self._flight['diagonal_costs_2']) > self._flight['left']:
            self._flight = None
            return
        self._pay_step(direction)
        self._steps.insert(0, lambda: self.fly_star(star))
        self.move_star(star)

    def hit_hero(self, star, hero):
        """The hero burns and the player picks the square the star bounces to. It goes there at
        once (paid from its Move if it's in flight) and keeps heading that way."""
        if not star.get_effect('bouncing_off'):  # else only the question is left, see on_choice_resolved
            star.add_effect('bouncing_off', hero.name, overwrite=True)
            self.ignite(hero, star)
        if not self.heroes():
            return
        here, hero_name = star.position, star.get_effect('bouncing_off')

        def bounce(coords):
            star.add_effect('bouncing_off', None, overwrite=True)
            direction = (coords.x - here.x, coords.y - here.y)
            star.add_effect('direction', direction, overwrite=True)
            if self._flight and self._flight['star'] is star:
                self._pay_step(direction)
            self.move_star(star)
            self.settle()
            self._resume()

        squares = self.map.get_horver_neighbors(here) + self.map.get_diag_neighbors(here)
        controller = getattr(self.map, 'ui', None)
        if controller is None:  # headless
            bounce(random.choice(squares))
            return
        controller.request_choice('bounce', squares, bounce, hero_name=hero_name, cancellable=False,
                                  message=f"A Shooting Star hit {hero_name}: choose which way it bounces")

    def on_choice_resolved(self):
        # An action that asks something right after a move (Hellchargers' attack) replaces the
        # bounce question, so ask it again.
        self.settle()

    # ------------------------------------------------------------------ enemy turn

    def _waiting(self):
        controller = getattr(self.map, 'ui', None)
        return controller is not None and controller.pending_interaction is not None

    def _run_steps(self):
        self._running = True
        while self._steps and not self._waiting():
            if self.boss() is None or not self.heroes():
                self._steps = []
                break
            self._steps.pop(0)()
        self._running = False
        self.turn_paused = self._waiting()
        if not self.turn_paused:
            self._flight = None

    def _resume(self):
        """After a bounce: carry on with the enemy turn, if it was waiting for that."""
        if self.turn_paused and not self._running and not self._waiting():
            self._run_steps()
            if not self.turn_paused:
                self.map.finish_boss_turn()

    def perform_boss_turn(self):
        self._steps = [lambda star=star: self.launch_star(star) for star in self.map.get_figures_by_name(SHOOTING_STAR)]
        self._steps += [self.act, self.resolve_marks, self.hole_damage, self.horizon_damage, self.drop_star]
        self._run_steps()

    def act(self):
        boss, card = self.boss(), self.next_card
        self.get_next_card()
        print(f"Darkstar is activating his next card: {card['name']}")
        combat_trace.record('banner', text=f"{self.name}: {card['name']}")
        self.basic_action(boss, crush=card['effect'] == 'gravity_crush')
        getattr(self, f"card_{card['effect']}")(boss)

    def basic_action(self, boss, crush=False):
        t = self.tuning
        target = choose_target_hero(self.map, boss)
        if target is not None:
            make_enemy_move(self.map, enemy=boss, player=target)
        if crush:
            self.hit_all([h for h in self.heroes() if self.in_horizon(boss, h.position)], boss, t['physical'], t['elemental'],
                         radius=self.radius(boss))
        elif target is not None and target in self.map.figures and chebyshev(boss.position, target.position) <= boss.attack_range:
            self.map.deal_damage(boss, target, t['physical'], t['elemental'])

    def hit_all(self, heroes, source, physical, elemental, radius=None):
        with combat_trace.simultaneous():
            combat_trace.record('aoe', source=source, origin=source.position, radius=radius, physical=physical, elemental=elemental)
            for hero in heroes:
                self.map.deal_damage(source, hero, physical, elemental)

    # ------------------------------------------------------------------ cards

    def _mark(self, name, icon, color):
        for hero in self.pick_heroes():
            marker = Figure(name, FigureType.MARKER, icon=icon, cell_color=color)
            marker.add_effect('due', self.map.current_round + 1)
            self.map.add_figure(marker, hero.position, on_occupied='colocate')

    def card_black_hole(self, boss):
        self._mark(FORMING_HOLE, 'black_hole', '#3a1a63')

    def card_solar_flare(self, boss):
        self._mark(INCOMING_FLARE, 'solar_flare', '#8a4a00')

    def card_shooting_star(self, boss):
        inside = self.horizon_squares()
        edge = [c for c in self.map.squares if self.edge_directions(c)]
        gap = {c: min(self.map.distance_between(c, i) for i in inside) for c in edge}
        far_enough = min(self.tuning['spawn_gap'], max(gap.values()))
        square = random.choice([c for c in edge if gap[c] >= far_enough])
        ways_off = self.edge_directions(square)
        self.add_shooting_star(square, ways_off[len(ways_off) // 2])  # straight in, or diagonally from a corner

    def card_gravity_crush(self, boss):
        pass  # it changes his basic attack, see act

    def card_falling_stars(self, boss):
        for square in [h.position for h in self.pick_heroes(self.tuning['card_falling_stars'])]:
            self.add_falling_star(square)

    def card_corona(self, boss):
        squares = set(self.corona_squares())
        self.burst([h for h in self.heroes() if h.position in squares], boss, self.tuning['corona_damage'])

    def card_supernova(self, boss):
        self.burst([h for h in self.heroes() if not self.horizons_at(h.position)], boss, self.tuning['supernova_damage'])

    def burst(self, heroes, boss, damage):
        with combat_trace.color(FIRE):
            self.hit_all(heroes, boss, 0, damage)
            for hero in heroes:
                self.ignite(hero, boss)

    def card_pull(self, boss):
        """Everyone outside is pulled, nearest first so they don't block each other. Each square is
        a step of its own: a hero can be pulled into a Shooting Star, which asks the player."""
        pulled = []
        for figure in self.heroes() + self.map.get_figures_by_name(FALLING_STAR):
            if not self.horizons_at(figure.position):
                gap, _, source = min((self.map.distance_between(figure.position, s.position) - self.radius(s), i, s)
                                     for i, s in enumerate(self.horizons()))
                pulled.append((gap, figure, source))
        pulled.sort(key=lambda p: p[0])
        self._steps[:0] = [lambda f=figure, s=source: self.pull(f, s, self.tuning['pull_move'], False)
                           for _, figure, source in pulled]

    def pull(self, figure, source, left, diagonal_costs_2):
        if figure not in self.map.figures or self.horizons_at(figure.position):
            return
        here, centre = figure.position, source.position
        def gap(c):
            return math.hypot(c.x - centre.x, c.y - centre.y)
        options = [c for c in self.map.get_horver_neighbors(here) + self.map.get_diag_neighbors(here)
                   if gap(c) < gap(here)
                   and self._step_cost((c.x - here.x, c.y - here.y), diagonal_costs_2) <= left
                   and (figure.shares_square or not any(f.solid for f in self.map.get_square_contents(c)))]
        if not options:
            return
        there = min(options, key=gap)
        direction = (there.x - here.x, there.y - here.y)
        left -= self._step_cost(direction, diagonal_costs_2)
        self._steps.insert(0, lambda: self.pull(figure, source, left, diagonal_costs_2 or all(direction)))
        self.map.move_figure(figure, there)

    # ------------------------------------------------------------------ end of the turn

    def resolve_marks(self):
        due = [f for f in self.map.figures if f.get_effect('due') == self.map.current_round]
        for marker in due:
            square = marker.position
            if marker.name == FORMING_HOLE:
                self.map.remove_figure(marker)
                self.add_black_hole(square)
                continue
            combat_trace.record('banner', text='Solar Flare!')
            with combat_trace.color(FIRE):
                self.hit_all([h for h in self.heroes() if h.position == square], marker, 0, self.tuning['flare_damage'], radius=1)
                for hero in [h for h in self.heroes() if self.map.distance_between(square, h.position) <= 1]:
                    self.ignite(hero, marker)
            self.map.remove_figure(marker)

    def add_black_hole(self, square):
        hole = Figure(BLACK_HOLE, FigureType.MARKER, icon='black_hole', cell_color='#000')
        hole.add_effect('horizon_radius', self.tuning['horizon_radius'])
        hole.horizon_color = HOLE_COLORS[self.holes_made % len(HOLE_COLORS)]
        self.holes_made += 1
        combat_trace.record('banner', text='A Black Hole opens!')
        self.map.add_figure(hole, square, on_occupied='colocate')

    def hole_damage(self):
        for hole in self.map.get_figures_by_name(BLACK_HOLE):
            for hero in [h for h in self.heroes() if h.position == hole.position]:
                self.map.deal_damage(hole, hero, self.tuning['hole_damage'], 0)

    def horizon_damage(self):
        """End of every turn, heroes' and enemies'. Overlapping Event Horizons each deal theirs."""
        hits = [(source, hero) for source in self.horizons() for hero in self.heroes() if self.in_horizon(source, hero.position)]
        if not hits:
            return
        damage = self.tuning['horizon_damage']
        with combat_trace.simultaneous():
            for source in self.horizons():
                if any(s is source for s, _ in hits):
                    combat_trace.record('aoe', source=source, origin=source.position, radius=self.radius(source),
                                        physical=damage, elemental=0, color=source.horizon_color)
            for source, hero in hits:
                if hero in self.map.figures:
                    self.map.deal_damage(source, hero, damage, 0)

    def drop_star(self):
        self.add_falling_star(random.choice(self.map.squares))

    # ------------------------------------------------------------------ display

    def star_path(self, star):
        """(squares it will cross next enemy turn, starting with its own; whether it then bounces
        off the edge with Move left). It ends where an Event Horizon would swallow it now."""
        here, (dx, dy) = star.position, star.get_effect('direction')
        path, left, diagonal_costs_2 = [here], self.tuning['star_move'], False
        while True:
            cost = self._step_cost((dx, dy), diagonal_costs_2)
            if cost > left:
                return path, False
            left -= cost
            diagonal_costs_2 = diagonal_costs_2 != bool(dx and dy)
            here = Coords(here.x + dx, here.y + dy)
            path.append(here)
            if self.horizons_at(here):
                return path, False
            if self.edge_directions(here):
                return path, left > 0

    def get_cell_highlights(self):
        t = self.tuning
        highlights = super().get_cell_highlights()

        def ring(centre, radius, color, tip, **extra):
            highlights.append({'kind': 'ring', 'coords': self.map.get_squares_within_distance(centre, radius),
                               'color': color, 'tip': tip, **extra})
        if self.next_card['effect'] == 'corona':
            highlights.append({'kind': 'zone', 'coords': self.corona_squares(), 'color': 'rgba(255,120,30,0.28)',
                               'tip': "Next to an Event Horizon: Corona hits here next enemy turn (unless Darkstar moves first)."})
        for source in self.horizons():
            r = self.radius(source)
            ring(source.position, r, source.horizon_color, label=f'R{r}', tip=(
                f"{source.name}'s Event Horizon (Radius {r}): {t['horizon_damage']} Physical damage at the end of every turn."))
        for marker in self.map.get_figures_by_name(FORMING_HOLE):
            ring(marker.position, t['horizon_radius'], HOLE_COLORS[0], dashed=True,
                 tip="A Black Hole is forming: its Event Horizon will cover this square.")
        for marker in self.map.get_figures_by_name(INCOMING_FLARE):
            ring(marker.position, 1, '#ff9d2e', dashed=True,
                 tip=f"Solar Flare: heroes here become Burning {t['burn']} at the end of the enemy turn.")
        for star in self.map.get_figures_by_name(SHOOTING_STAR):
            if star.get_effect('bouncing_off'):
                continue  # the player is choosing where it goes
            path, bounces = self.star_path(star)
            highlights.append({'kind': 'arrow', 'coords': path, 'color': STAR_COLOR, 'uncertain': bounces,
                               'tip': "On a Shooting Star's path at the start of the next enemy turn."})
        return highlights

    def _rules(self):
        t = self.tuning
        return [
            {'name': 'Event Horizons', 'text': (
                f"Darkstar and each Black Hole have one: every square within its Radius ({t['horizon_radius']} to start). At the end "
                f"of every turn, yours and the enemy's, each deals {t['horizon_damage']} Physical damage to every hero inside. "
                "Where they overlap, you take damage from each.")},
            {'name': 'Falling Stars', 'text': (
                f"One lands on a random square at the end of each enemy turn. Heroes can attack it ({t['falling_health']} HP) and "
                f"share its square. Inside an Event Horizon it is swallowed: {t['falling_damage']} Elemental damage to all heroes.")},
            {'name': 'Shooting Stars', 'text': (
                f"Each moves {t['star_move']} in a straight line before Darkstar acts, and turns back at random when it reaches the edge. "
                f"If it shares a square with a hero, the hero becomes Burning {t['burn']} and you choose which way it bounces. Inside an "
                "Event Horizon it is swallowed, and that Event Horizon's Radius grows by 1. It can't be targeted.")},
            {'name': 'Cosmos Devourer', 'text': f"Darkstar heals {t['devour_heal']} HP for each star his own Event Horizon swallows."},
            {'name': 'Fires of Creation', 'text': (
                f"A hero who would become Burning while already Burning takes {t['reburn_damage']} Elemental damage instead.")},
        ]

    def _hole_text(self):
        t = self.tuning
        return (f"Has an Event Horizon of its own. At the end of each enemy turn, a hero on its square also takes "
                f"{t['hole_damage']} Physical damage. It can't be targeted and never moves.")

    def get_card_reference(self):
        cards = self.card_list if SUPERNOVA_LAST else self.card_list + [self.supernova]
        sections = [{'title': 'Deck', 'note': 'Shuffled. He also moves and attacks every turn, before his card takes effect.', 'cards': cards}]
        if SUPERNOVA_LAST:
            sections.append({'title': 'Last card', 'note': 'Always at the bottom. Then the deck is reshuffled.', 'cards': [self.supernova]})
        return sections + [{'title': 'Always in play', 'note': None,
                            'cards': self._rules() + [{'name': BLACK_HOLE, 'text': self._hole_text()}]}]

    def get_boss_display_info(self):
        items = super().get_boss_display_info()
        if SUPERNOVA_LAST and self.next_card is not self.supernova:
            turns = len(self.deck)
            items.append({'name': f"Supernova in {turns} turn{'' if turns == 1 else 's'}", 'text': self.supernova['text']})
        return items + self._rules()

    def get_figure_notes(self, figure):
        t = self.tuning
        if figure.figure_type == FigureType.BOSS:
            return ["Each enemy turn: Shooting Stars fly, then he moves toward the nearest hero and attacks, then his card (shown on "
                    "the right) takes effect.",
                    f"Event Horizon: Radius {self.radius(figure)}. He heals {t['devour_heal']} HP for each star it swallows."]
        if figure.is_called(BLACK_HOLE):
            return [f"Event Horizon: Radius {self.radius(figure)}. " + self._hole_text()]
        if figure.is_called(FALLING_STAR):
            return ["Never moves by itself, and heroes can stand on it. Destroy it before an Event Horizon reaches it, or all heroes "
                    f"take {t['falling_damage']} Elemental damage."]
        if figure.is_called(SHOOTING_STAR):
            return [f"Moves {t['star_move']} along the arrow before Darkstar acts. Can't be targeted. Stop on its square to bounce it "
                    f"where you like, at the cost of Burning {t['burn']}."]
        if figure.is_called(FORMING_HOLE):
            return [f"A Black Hole opens here at the end of the coming enemy turn. A hero still on this square takes {t['hole_damage']} "
                    "Physical damage right away. Move away!"]
        if figure.is_called(INCOMING_FLARE):
            return [f"Goes off at the end of the coming enemy turn: {t['flare_damage']} Elemental damage to a hero on this square, and "
                    f"every hero within Range 1 (this square included) becomes Burning {t['burn']}."]
        return []
