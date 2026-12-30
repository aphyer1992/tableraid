"""
Blazing Ramparts (campaign fight 3).

Built from Andrew's ramparts.txt and his answers to the follow-up questions
(see docs/ENCOUNTER_DESIGNS.md). Rules that the notes didn't settle are marked
"ASSUMPTION" and are each one constant or one short branch, so they're easy to
change.

The fight:
  * An 11x22 board along the top of a wall. The outer columns are crenellated:
    gray wall squares (walkable) and blue drop squares (no one can enter).
    Crumbled squares become drops too, and a hero standing on one falls and dies.
  * Two gates (impassable rows 11 and 17) split it into three sections; the
    top of the board is the third gate. Ssevatis's gates open at 80 and 40 HP
    (of 120); killing him opens the last one and wins.
  * Advancing fire: every enemy turn another row from the bottom catches fire
    (row 1 in the first enemy turn). Pyromancer fireballs also leave fire.
    A hero in fire at the end of the enemy turn takes 3 Elemental.
  * Round 1 Ssevatis plays Sound the Horns. Then in even rounds he plays a card
    from his 4-card deck and Vari'el lines up on the top/bottom edge (top
    first, then alternating) over a random hero; in odd rounds she Deep Breaths
    down her two columns (6 under her, 3 next to them, 1 two away, every row,
    heroes only) and he plays no card. He makes a basic attack every round.
  * Four Dragon Cult adds. They are immune to every fight effect (fire, breath,
    fireballs, the Crushing Smash cone) unless stated otherwise.
"""

import random

import combat_trace
from attack_colors import FIRE
from coords import Coords
from encounters.encounter_base import EncounterBase, NORMAL, HEROIC
from encounters.enemy_ai import basic_action, choose_target_hero, make_enemy_move, chebyshev
from figure import Figure, FigureType
from game_targeting import TargetingContext

BOARD_WIDTH = 11
BOARD_HEIGHT = 22
GATE_ROWS = (10, 16)        # 0-indexed: rows 11 and 17 are impassable until their gate opens
# Where Ssevatis stands guarding each gate (just in front of it); the last is
# in front of the top edge, the third gate.
BOSS_POSTS = (Coords(5, 9), Coords(5, 15), Coords(5, 21))
# Andrew: he does NOT teleport when a gate opens; the party has to pull him up. Flip to restore the teleport.
TELEPORT_ON_GATE = False

# Wall edge, read inner -> outer, repeating up the board from row 1. Mirrored on
# both sides (right edge = columns 8, 9, 10; left edge = columns 2, 1, 0).
# W = gray wall square (walkable), X = blue drop (impassable).
# ASSUMPTION: X is the outside of the wall. Flip each string to put X inside.
EDGE_PATTERN = ('WXX', 'WWX', 'WWX', 'WXX', 'WWX')
WALL_COLOR = '#6b6b6b'
DROP_COLOR = '#2f6fb3'

GATE_NAME = 'Rampart Gate'
DROP_NAME = 'Drop'
FIREBALL_NAME = 'Incoming Fireball'
VARIEL_SIZE = 2
BOSS_NAME = 'Ssevatis, Dragon Cult Gatekeeper'


class GatekeeperFigure(Figure):
    """Ssevatis. When a hit takes him to or past the next gate threshold, the
    whole hit counts (52 HP hit for 8 -> 44), that gate opens and he falls back
    to the next one. A single hit big enough to cross two thresholds opens both."""

    def lose_health(self, amount, source=None):
        super().lose_health(amount, source)
        encounter = self.map.encounter if self.map else None
        while encounter is not None and self in self.map.figures:
            floor = encounter.next_gate_threshold()
            if floor is None or self.current_health > floor:
                break
            encounter.gate_threshold_reached()


# --------------------------------------------------------------------------
# Dragon Cult adds. Defense: a hit is blocked on a d6 roll >= the value ("4+").
# Icons reuse the earlier placeholder art until there's art for each.
# --------------------------------------------------------------------------

ADD_CONFIGS = {
    'assassin': {
        'name': 'Dragon Cult Assassin', 'prefix': 'As', 'icon': 'cult_assassin',
        'description': 'Moves toward the nearest hero and attacks.',
        'stats': dict(health=5, physical_def=4, elemental_def=4, move=2, physical_dmg=3, elemental_dmg=0, attack_range=1),
    },
    'legionnaire': {
        'name': 'Dragon Cult Legionnaire', 'prefix': 'Lg', 'icon': 'cult_legionnaire',
        'description': 'Moves toward the nearest hero and attacks. Resists Physical, weak to Elemental.',
        'stats': dict(health=10, physical_def=3, elemental_def=5, move=1, physical_dmg=2, elemental_dmg=0, attack_range=1),
    },
    'sniper': {
        'name': 'Dragon Cult Sniper', 'prefix': 'Sn', 'icon': 'cult_archer',
        'description': "Doesn't move. Shoots a random hero anywhere on the board.",
        'stats': dict(health=5, physical_def=4, elemental_def=4, move=0, physical_dmg=1, elemental_dmg=0, attack_range=99),
    },
    'pyromancer': {
        'name': 'Dragon Cult Pyromancer', 'prefix': 'Py', 'icon': 'cult_pyromancer',
        'description': ("Doesn't move. Throws a fireball at a random hero's square; it lands next enemy turn "
                        "and leaves fire there. Resists Elemental, weak to Physical."),
        'stats': dict(health=5, physical_def=5, elemental_def=3, move=0, physical_dmg=0, elemental_dmg=0, attack_range=0),
    },
}


# --------------------------------------------------------------------------
# Ssevatis's cards. 'function'(encounter, boss) does his whole action that
# turn, basic attack included; 'summon' is the add it brings in.
# --------------------------------------------------------------------------

def card_horns(enc, boss):
    enc.boss_attack(boss)


def card_from_the_shadows(enc, boss):
    target, _ = enc.boss_attack(boss)
    enc.shadow_step(boss, exclude=target)


def card_crushing_smash(enc, boss):
    enc.crushing_smash(boss)


def card_fires_of_the_dragonqueen(enc, boss):
    enc.add_dragonflame()
    enc.boss_attack(boss)


def card_mortal_cleave(enc, boss):
    enc.mortal_cleave(boss)


HORNS_CARD = {'id': 0, 'name': 'Sound the Horns', 'function': card_horns, 'summon': None,
              'text': "Round 1 only. Ssevatis calls Vari'el; she arrives next round."}

ramparts_cards = [
    {'id': 1, 'name': 'From the Shadows', 'function': card_from_the_shadows, 'summon': 'assassin',
     'text': "After attacking, Ssevatis teleports behind a random hero other than his target (to the square next "
             "to them furthest from him). Summon an Assassin."},
    {'id': 2, 'name': 'Crushing Smash', 'function': card_crushing_smash, 'summon': 'sniper',
     'text': "His attack deals +2 Physical damage and hits his target and every other hero in a Range 3 cone "
             "toward them. Every square in the cone starts Crumbling: at the start of the next enemy turn it "
             "collapses, and a hero on it falls and dies. Summon a Sniper."},
    {'id': 3, 'name': 'Fires of the Dragonqueen', 'function': card_fires_of_the_dragonqueen, 'summon': 'pyromancer',
     'text': "Ssevatis and every living add gain Flame: their attacks deal +1 Elemental damage until they die. "
             "Stacks. Summon a Pyromancer."},
    {'id': 4, 'name': 'Mortal Cleave', 'function': card_mortal_cleave, 'summon': 'legionnaire',
     'text': "His attack this round hits every adjacent hero. Summon a Legionnaire."},
]

DEEP_BREATH_CARD = {'id': 100, 'name': "Vari'el: Deep Breath",
                    'text': "Vari'el flies down the two columns under her: 6 Elemental damage to heroes in them, "
                            "3 one column away, 1 two columns away, all the way up the board. Ssevatis plays no card."}


class EncounterRamparts(EncounterBase):
    MODES = (NORMAL, HEROIC)
    # In the campaign, but no loot table yet and not balanced: the encyclopedia
    # says it's still being made (api/reference.py). Remove when it's done.
    IN_PROGRESS = True
    # Heroic is still a stand-in: +50% HP (and gate thresholds scaled to match), nothing else.
    #   gate_thresholds: Ssevatis's HP at which gate 1, then gate 2, opens.
    #   fire_damage: Elemental damage to a hero in fire at the end of the enemy turn.
    #   breath_damage: Deep Breath damage by column distance from Vari'el's two columns.
    #   smash_bonus / smash_range: Crushing Smash's extra Physical damage and cone range.
    TUNING = {
        NORMAL: {'boss_health': 120, 'gate_thresholds': (80, 40), 'boss_physical': 5,
                 'fire_damage': 3, 'breath_damage': {0: 6, 1: 3, 2: 1}, 'add_health_mult': 1.0,
                 'fireball_damage': 3, 'fireball_splash': 1, 'smash_bonus': 2, 'smash_range': 3},
        HEROIC: {'boss_health': 180, 'gate_thresholds': (120, 60), 'boss_physical': 5,
                 'fire_damage': 3, 'breath_damage': {0: 6, 1: 3, 2: 1}, 'add_health_mult': 1.5,
                 'fireball_damage': 3, 'fireball_splash': 1, 'smash_bonus': 2, 'smash_range': 3},
    }
    VIEW_ROWS = 11  # rows shown on screen at once

    def __init__(self, mode=NORMAL):
        super().__init__(mode)
        self.name = "Blazing Ramparts"
        self.card_list = ramparts_cards
        self.gates_open = 0           # 0..2
        self.burning_rows = 0         # rows 0..burning_rows-1 are on fire
        self.fire_squares = set()     # other squares on fire (fireballs)
        self.crumbling = set()        # squares that collapse at the start of the next enemy turn
        self.variel_column = None     # her left column while lined up, else None
        self.variel_side = None
        self.next_variel_side = 'top'
        self.pending_fireballs = []   # [(pyromancer, marker figure)]
        self.pending_summons = []     # add kinds summoned by this turn's card
        self.deck = []
        self.shuffle_deck()

    # ------------------------------------------------------------------ deck

    def shuffle_deck(self):
        # 4 cards, one every other round: running out = the "reshuffle every 8 rounds".
        self.deck = list(self.card_list)
        random.shuffle(self.deck)

    def upcoming_card(self, round_number):
        """What Ssevatis's side does in this round's enemy turn."""
        if round_number == 1:
            return HORNS_CARD
        if round_number % 2 == 1:
            return DEEP_BREATH_CARD
        if not self.deck:
            self.shuffle_deck()
        return self.deck[0]

    def get_card_reference(self):
        return [
            {'title': 'Round 1', 'note': None, 'cards': [HORNS_CARD]},
            {'title': "Ssevatis's deck", 'cards': self.card_list,
             'note': 'Shuffled. He plays one in each even-numbered round, so the deck reshuffles every 8 rounds.'},
            {'title': 'Odd-numbered rounds (from round 3)', 'note': None, 'cards': [DEEP_BREATH_CARD]},
        ]

    # ------------------------------------------------------------------ terrain

    @staticmethod
    def edge_char(x, y):
        """'W', 'X' or None (interior) for square (x, y)."""
        pattern = EDGE_PATTERN[y % len(EDGE_PATTERN)]
        depth = len(pattern)
        if x >= BOARD_WIDTH - depth:
            return pattern[x - (BOARD_WIDTH - depth)]
        if x < depth:
            return pattern[depth - 1 - x]
        return None

    def is_drop(self, coords):
        return any(f.is_called(DROP_NAME) for f in self.map.get_square_contents(coords))

    def outermost_walkable(self, y, side):
        xs = range(BOARD_WIDTH) if side == 'left' else range(BOARD_WIDTH - 1, -1, -1)
        for x in xs:
            if self.edge_char(x, y) != 'X':
                return Coords(x, y)
        return Coords(BOARD_WIDTH // 2, y)

    def _add_drop(self, map, coords, collapsed=False):
        drop = Figure(DROP_NAME, FigureType.OBSTACLE, cell_color=DROP_COLOR,
                      icon='collapse' if collapsed else None)
        map.add_figure(drop, coords, on_occupied='colocate')

    # ------------------------------------------------------------------ setup

    def get_map_dimensions(self):
        return (BOARD_WIDTH, BOARD_HEIGHT)

    def get_deployment_zone(self):
        return [(x, y) for y in range(0, 3) for x in range(BOARD_WIDTH) if self.edge_char(x, y) != 'X']

    def setup_map(self, map):
        self.special_tiles = {'wall': {'color': WALL_COLOR, 'coords': [
            Coords(x, y) for y in range(BOARD_HEIGHT) for x in range(BOARD_WIDTH) if self.edge_char(x, y) == 'W']}}
        for y in range(BOARD_HEIGHT):
            for x in range(BOARD_WIDTH):
                if self.edge_char(x, y) == 'X':
                    self._add_drop(map, Coords(x, y))
        for row in GATE_ROWS:
            for x in range(BOARD_WIDTH):
                if self.edge_char(x, row) != 'X':
                    map.add_figure(Figure(GATE_NAME, FigureType.OBSTACLE, cell_color='#5a3a1a', icon='rampart_gate'),
                                   Coords(x, row))
        boss = GatekeeperFigure(
            BOSS_NAME, FigureType.BOSS,
            health=self.tuning['boss_health'], physical_def=4, elemental_def=4, move=3,
            physical_dmg=self.tuning['boss_physical'], elemental_dmg=0, attack_range=1,
            attack_color={'elemental': FIRE}, icon='ssevatis',
        )
        map.add_figure(boss, BOSS_POSTS[0])
        # Start: Legionnaire/Assassin at the far edges 4 rows in front of him,
        # the Magus (Pyromancer) behind the Legionnaire and the Sniper behind the
        # Assassin, 2 squares to either side of him.
        front = BOSS_POSTS[0].y - 4
        self.spawn_add(map, 'legionnaire', self.outermost_walkable(front, 'left'))
        self.spawn_add(map, 'assassin', self.outermost_walkable(front, 'right'))
        self.spawn_add(map, 'pyromancer', Coords(BOSS_POSTS[0].x - 2, BOSS_POSTS[0].y))
        self.spawn_add(map, 'sniper', Coords(BOSS_POSTS[0].x + 2, BOSS_POSTS[0].y))

    def spawn_add(self, map, kind, coords):
        config = ADD_CONFIGS[kind]
        stats = dict(config['stats'])
        stats['health'] = max(1, round(stats['health'] * self.tuning['add_health_mult']))
        add = Figure(config['name'], FigureType.MINION, icon=config['icon'], **stats)
        add.add_effect('cult_type', kind)
        add.add_effect('prefix', config['prefix'])
        map.add_figure(add, coords, on_occupied='find_empty')
        return add

    # ------------------------------------------------------------------ gates

    def boss(self):
        bosses = self.map.get_figures_by_type(FigureType.BOSS)
        return bosses[0] if bosses else None

    def next_gate_threshold(self):
        """HP at which the next gate opens; None when only the last gate (his death) is left."""
        thresholds = self.tuning['gate_thresholds']
        return thresholds[self.gates_open] if self.gates_open < len(thresholds) else None

    def gate_threshold_reached(self):
        row = GATE_ROWS[self.gates_open]
        for gate in [g for g in self.map.get_figures_by_name(GATE_NAME) if g.position.y == row]:
            self.map.remove_figure(gate)
        self.gates_open += 1
        boss = self.boss()
        combat_trace.record('banner', text=f"Gate {self.gates_open} opens!")
        if TELEPORT_ON_GATE and boss is not None:
            self.map.move_figure(boss, self._free_square_near(BOSS_POSTS[self.gates_open], exclude=boss))
        # Four more adds: melee just inside the gate at the far edges, ranged 4 rows further in.
        melee_row, ranged_row = row + 1, row + 5
        self.spawn_add(self.map, 'legionnaire', self.outermost_walkable(melee_row, 'left'))
        self.spawn_add(self.map, 'assassin', self.outermost_walkable(melee_row, 'right'))
        self.spawn_add(self.map, 'pyromancer', Coords(BOSS_POSTS[0].x - 2, ranged_row))
        self.spawn_add(self.map, 'sniper', Coords(BOSS_POSTS[0].x + 2, ranged_row))

    def summon_row(self):
        """Row just below the next closed gate (the top row once both are open)."""
        return BOSS_POSTS[self.gates_open].y

    def _free_square_near(self, coords, exclude=None):
        blockers = [f for f in self.map.get_square_contents(coords)
                    if f.figure_type != FigureType.MARKER and f is not exclude]
        return coords if not blockers else self.map.nearest_empty_square(coords)

    def spawn_summons(self):
        for kind in self.pending_summons:
            if kind == 'assassin':
                # Climbed the wall: one row above the fire, at the far left or right.
                y = min(self.burning_rows, self.summon_row())
                coords = self.outermost_walkable(y, random.choice(['left', 'right']))
            else:
                row = self.summon_row()
                free = [Coords(x, row) for x in range(BOARD_WIDTH)
                        if not any(f.figure_type != FigureType.MARKER for f in self.map.get_square_contents(Coords(x, row)))]
                coords = random.choice(free) if free else Coords(BOARD_WIDTH // 2, row)
            combat_trace.record('banner', text=f"A {ADD_CONFIGS[kind]['name']} arrives")
            self.spawn_add(self.map, kind, coords)
        self.pending_summons = []

    # ------------------------------------------------------------------ fire

    def is_on_fire(self, coords):
        return coords.y < self.burning_rows or coords in self.fire_squares

    def advance_fire(self):
        self.burning_rows = min(BOARD_HEIGHT, self.burning_rows + 1)

    def burn_heroes(self):
        damage = self.tuning['fire_damage']
        victims = [h for h in self.map.get_figures_by_type(FigureType.HERO)
                   if h.position is not None and self.is_on_fire(h.position)]
        if not victims:
            return
        combat_trace.record('banner', text='The ramparts burn')
        with combat_trace.color(FIRE), combat_trace.simultaneous():
            for hero in victims:
                self.map.deal_damage('Burning ramparts', hero, physical_damage=0, elemental_damage=damage)

    # ------------------------------------------------------------------ crumbling

    def collapse_crumbling(self):
        if not self.crumbling:
            return
        squares, self.crumbling = self.crumbling, set()
        combat_trace.record('banner', text='The wall collapses')
        for coords in squares:
            if self.is_drop(coords):
                continue
            for figure in list(self.map.get_square_contents(coords)):
                if figure.figure_type == FigureType.HERO:
                    print(f"{figure.name} falls from the wall!")
                    figure.lose_health(figure.current_health, source='Collapse')
                elif figure.figure_type in (FigureType.BOSS, FigureType.MINION):
                    # Enemies scramble to the nearest free square.
                    self.map.move_figure(figure, self.map.nearest_empty_square(coords))
            self._add_drop(self.map, coords, collapsed=True)
            self.fire_squares.discard(coords)

    # ------------------------------------------------------------------ Ssevatis

    def _heroes(self, context=TargetingContext.ENEMY_TARGETABLE):
        return [h for h in self.map.get_figures_by_type(FigureType.HERO, {context: True}) if h.position is not None]

    def boss_attack(self, boss, physical_bonus=0):
        """Basic action: move toward his target and attack it. Returns (target, hit?)."""
        target = choose_target_hero(self.map, boss)
        if target is None:
            return None, False
        make_enemy_move(self.map, enemy=boss, player=target)
        if chebyshev(boss.position, target.position) <= boss.attack_range:
            self.map.deal_damage(boss, target, boss.physical_dmg + physical_bonus, boss.elemental_dmg)
            return target, True
        return target, False

    def shadow_step(self, boss, exclude=None):
        others = [h for h in self._heroes() if h is not exclude]
        if not others:
            return
        hero = random.choice(others)
        options = [c for c in self.map.get_horver_neighbors(hero.position) + self.map.get_diag_neighbors(hero.position)
                   if not any(f.figure_type != FigureType.MARKER for f in self.map.get_square_contents(c))]
        if not options:
            return
        far = max(self.map.distance_between(boss.position, c) for c in options)
        dest = random.choice([c for c in options if self.map.distance_between(boss.position, c) == far])
        combat_trace.record('banner', text=f"Ssevatis steps out of the shadows behind {hero.name}")
        self.map.move_figure(boss, dest)

    def crushing_smash(self, boss):
        target = choose_target_hero(self.map, boss)
        if target is None:
            return
        make_enemy_move(self.map, enemy=boss, player=target)
        if chebyshev(boss.position, target.position) > boss.attack_range:
            return  # didn't reach: no smash
        cone = self.map.squares_within_cone(boss.position, target.position, self.tuning['smash_range'])
        cone.add(target.position)
        phys = boss.physical_dmg + self.tuning['smash_bonus']
        with combat_trace.simultaneous():
            victims = [target] + [h for h in self._heroes(TargetingContext.AOE_ABILITY_HITTABLE)
                                  if h is not target and h.position in cone]
            for hero in victims:
                if hero.position is not None:
                    self.map.deal_damage(boss, hero, phys, boss.elemental_dmg)
        self.crumbling |= {c for c in cone if not any(f.figure_type == FigureType.OBSTACLE
                                                      for f in self.map.get_square_contents(c))}

    def mortal_cleave(self, boss):
        target = choose_target_hero(self.map, boss)
        if target is None:
            return
        make_enemy_move(self.map, enemy=boss, player=target)
        with combat_trace.simultaneous():
            for hero in self._heroes():
                if chebyshev(boss.position, hero.position) <= 1:
                    self.map.deal_damage(boss, hero, boss.physical_dmg, boss.elemental_dmg)

    def add_dragonflame(self):
        for figure in self.map.get_figures_by_type([FigureType.BOSS, FigureType.MINION]):
            figure.elemental_dmg += 1
            figure.add_effect('dragonflame', figure.get_effect('dragonflame', 0) + 1, overwrite=True)

    # ------------------------------------------------------------------ Vari'el

    def breath_columns(self):
        """{column: damage} for Vari'el's next Deep Breath ({} while she isn't lined up)."""
        if self.variel_column is None:
            return {}
        cols = {}
        for x in range(BOARD_WIDTH):
            dist = max(0, self.variel_column - x, x - (self.variel_column + VARIEL_SIZE - 1))
            dmg = self.tuning['breath_damage'].get(dist)
            if dmg:
                cols[x] = dmg
        return cols

    def deep_breath(self):
        cols = self.breath_columns()
        if not cols:
            return
        combat_trace.record('banner', text="Vari'el: Deep Breath")
        left, side = self.variel_column, self.variel_side
        self.variel_column = self.variel_side = None  # gone until she lines up again (and off the edge while she flies)
        with combat_trace.color(FIRE), combat_trace.simultaneous():
            # Animation only: she flies the length of the board, fire bursting on every square of the breath.
            combat_trace.record('flyover', image='variel', label="Vari'el", left=left, width=VARIEL_SIZE,
                                side=side, rows=BOARD_HEIGHT, columns=cols)
            for hero in self._heroes(TargetingContext.AOE_ABILITY_HITTABLE):
                dmg = cols.get(hero.position.x)
                if dmg and hero.position is not None:
                    self.map.deal_damage("Vari'el", hero, physical_damage=0, elemental_damage=dmg)

    def line_up_variel(self):
        heroes = self._heroes()
        if not heroes:
            return
        self.variel_column = self.breath_column_for(random.choice(heroes).position.x)
        self.variel_side = self.next_variel_side
        self.next_variel_side = 'bottom' if self.variel_side == 'top' else 'top'

    @staticmethod
    def breath_column_for(hero_x):
        """Her left column when lining up with a hero in column hero_x: offset toward the
        middle in the outer 2 columns on either side, at random elsewhere."""
        if hero_x < 2:
            left = hero_x
        elif hero_x >= BOARD_WIDTH - 2:
            left = hero_x - 1
        else:
            left = hero_x - random.randint(0, 1)
        return max(0, min(BOARD_WIDTH - VARIEL_SIZE, left))

    # ------------------------------------------------------------------ adds

    def activate_adds(self):
        for add in list(self.map.get_figures_by_type(FigureType.MINION)):
            if add not in self.map.figures:
                continue
            kind = add.get_effect('cult_type')
            if kind == 'sniper':
                heroes = self._heroes()
                if heroes:
                    self.map.deal_damage(add, random.choice(heroes), add.physical_dmg, add.elemental_dmg)
            elif kind == 'pyromancer':
                self.aim_fireball(add)
            else:
                basic_action(self.map, add)

    def aim_fireball(self, caster):
        heroes = self._heroes()
        if not heroes:
            return
        marker = Figure(FIREBALL_NAME, FigureType.MARKER, cell_color='#ff8c1a', icon='fireball_marker')
        self.map.add_figure(marker, random.choice(heroes).position, on_occupied='colocate')
        self.pending_fireballs.append((caster, marker))

    def resolve_fireballs(self):
        pending, self.pending_fireballs = self.pending_fireballs, []
        for caster, marker in pending:
            if marker not in self.map.figures:
                continue
            origin = marker.position
            self.map.remove_figure(marker)
            # ASSUMPTION: it lands even if the Pyromancer died meanwhile. Flame
            # stacks on the caster add to both the direct hit and the splash.
            flame = caster.elemental_dmg
            source = caster if caster in self.map.figures else 'Fireball'
            combat_trace.record('aoe', source=caster if caster in self.map.figures else None, origin=origin,
                                radius=1, physical=0, elemental=self.tuning['fireball_damage'])
            with combat_trace.color(FIRE), combat_trace.simultaneous():
                for hero in self._heroes(TargetingContext.AOE_ABILITY_HITTABLE):
                    d = self.map.distance_between(origin, hero.position)
                    dmg = (self.tuning['fireball_damage'] if d == 0 else
                           self.tuning['fireball_splash'] if d <= 1 else 0)
                    if dmg:
                        self.map.deal_damage(source, hero, 0, dmg + flame)
            if not self.is_drop(origin):
                self.fire_squares.add(origin)

    # ------------------------------------------------------------------ turn

    def perform_boss_turn(self):
        round_number = self.map.current_round
        self.collapse_crumbling()
        if round_number % 2 == 1 and round_number > 1:
            self.deep_breath()
        self.resolve_fireballs()
        boss = self.boss()
        if boss is not None:
            card = self.upcoming_card(round_number)
            if card is DEEP_BREATH_CARD:
                self.boss_attack(boss)
            else:
                if card is not HORNS_CARD:
                    self.deck.pop(0)
                combat_trace.record('banner', text=f"Ssevatis: {card['name']}")
                with combat_trace.color(card.get('color')):
                    card['function'](self, boss)
                if card.get('summon'):
                    self.pending_summons.append(card['summon'])
        self.activate_adds()
        if round_number % 2 == 0:
            self.line_up_variel()
        self.advance_fire()
        self.burn_heroes()
        self.spawn_summons()  # after the adds act, so new ones wait a turn

    # ------------------------------------------------------------------ display

    def get_view_window(self):
        # Default view: the bottom row shown is the next one to catch fire.
        bottom = max(0, min(self.burning_rows, BOARD_HEIGHT - self.VIEW_ROWS))
        return {'rows': self.VIEW_ROWS, 'bottom_row': bottom}

    def get_figure_notes(self, figure):
        kind = figure.get_effect('cult_type')
        flame = figure.get_effect('dragonflame', 0)
        flame_note = [f"Flame x{flame}: its attacks deal +{flame} Elemental damage."] if flame else []
        if kind:
            return [ADD_CONFIGS[kind]['description'],
                    "Immune to fire, Deep Breath and the other fight effects."] + flame_note
        if figure.is_called(GATE_NAME):
            return ["Blocks the way until Ssevatis falls back."]
        if figure.is_called(DROP_NAME):
            return ["A drop off the wall. Nobody can enter it."]
        if figure.is_called(FIREBALL_NAME):
            return [f"Lands next enemy turn: {self.tuning['fireball_damage']} Elemental damage to a hero on this square, "
                    f"{self.tuning['fireball_splash']} to heroes next to it, and leaves fire here."]
        if figure.figure_type == FigureType.BOSS:
            threshold = self.next_gate_threshold()
            return ["Moves toward the nearest hero and attacks every round; in even rounds he also plays a card.",
                    f"At {threshold} HP his gate opens and he falls back to the next one." if threshold is not None
                    else "Kill him to open the final gate and win."] + flame_note
        return []

    def get_boss_display_info(self):
        round_number = self.map.current_round if self.map else 1
        items = [self.upcoming_card(round_number)]
        threshold = self.next_gate_threshold()
        items.append({'name': f"Gates open: {self.gates_open} of 3", 'text': (
            f"The next gate opens when Ssevatis drops to {threshold} HP." if threshold is not None
            else "Kill Ssevatis to open the final gate.")})
        if self.variel_column is not None:
            items.append({'name': "Vari'el is lined up", 'text': (
                f"Over columns {self.variel_column + 1}-{self.variel_column + VARIEL_SIZE} from the {self.variel_side}. "
                f"She breathes down them next round.")})
        items.append({'name': 'Advancing fire', 'text': (
            f"Another row catches fire every enemy turn. A hero in fire at the end of the enemy turn takes "
            f"{self.tuning['fire_damage']} Elemental damage.")})
        return items

    def get_cell_highlights(self):
        highlights = super().get_cell_highlights()
        w, h = BOARD_WIDTH, BOARD_HEIGHT
        fire = [Coords(x, y) for y in range(min(self.burning_rows, h)) for x in range(w)
                if self.edge_char(x, y) != 'X'] + sorted(self.fire_squares, key=lambda c: (c.y, c.x))
        if fire:
            highlights.append({'kind': 'zone', 'color': 'rgba(255,70,0,0.45)', 'coords': fire,
                               'tip': f"On fire: {self.tuning['fire_damage']} Elemental damage to a hero here at the end of the enemy turn."})
            highlights.append({'kind': 'icon', 'image': 'burning', 'opacity': 0.35, 'coords': fire})
        if self.burning_rows < h:
            highlights.append({'kind': 'zone', 'color': 'rgba(255,150,0,0.18)', 'tip': "This row catches fire next enemy turn.",
                               'coords': [Coords(x, self.burning_rows) for x in range(w)
                                          if self.edge_char(x, self.burning_rows) != 'X']})
        if self.crumbling:
            highlights.append({'kind': 'zone', 'color': 'rgba(120,90,60,0.55)',
                               'tip': "Crumbling: collapses at the start of the next enemy turn. A hero here falls and dies.",
                               'coords': sorted(self.crumbling, key=lambda c: (c.y, c.x))})
        shades = {6: 'rgba(255,60,20,0.30)', 3: 'rgba(255,120,20,0.20)', 1: 'rgba(255,190,60,0.12)'}
        for x, dmg in self.breath_columns().items():
            highlights.append({'kind': 'zone', 'color': shades.get(dmg, 'rgba(255,120,20,0.2)'),
                               'tip': f"Vari'el breathes fire here next enemy turn: {dmg} Elemental damage.",
                               'coords': [Coords(x, y) for y in range(self.burning_rows, h)]})
        if self.variel_column is not None:
            # 'edge' pins her just outside the top/bottom of the visible window.
            highlights.append({'kind': 'sprite', 'edge': self.variel_side,
                               'coords': [Coords(self.variel_column, 0)],
                               'w': VARIEL_SIZE, 'h': VARIEL_SIZE, 'image': 'variel', 'label': "Vari'el",
                               'color': FIRE})
        return highlights
