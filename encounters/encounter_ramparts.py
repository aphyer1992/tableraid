"""
Blazing Ramparts (campaign fight 3) - PLACEHOLDER / SCAFFOLDING.

Design source: Andrew's fights.txt notes + docs/ENCOUNTER_DESIGNS.md. Every
number and every behaviour marked "PLACEHOLDER" below is a stand-in picked so
the fight runs end to end; the open questions are listed in
docs/ENCOUNTER_DESIGNS.md under "Blazing Ramparts - open questions".

What is built:
  * A tall board split into three sections by three Rampart Gates (rows of
    obstacles). The party starts at the bottom.
  * Rising fire: after a short grace period, one more row catches fire from
    the bottom every round. Heroes standing in a burning row at the start of
    the enemy turn take heavy Elemental damage.
  * Ssevatis, Dragon Cult Gatekeeper (the boss): stands in front of the next
    closed gate. When he drops to 2/3 and then 1/3 HP (overflow damage counts),
    the gate in front of him opens and he teleports to the next gate. At 0 HP the last
    gate opens and the party wins (normal boss death).
  * The board is taller than the screen: the view (get_view_window) follows
    the fire, with the next row to catch fire as the bottom row shown.
  * Vari'el: untargetable and never on the board. She hangs off the top or
    bottom edge of the visible window as a 2x2 sprite over two columns, then strafes down those
    columns with Deep Breath (6 / 3 / 1 Elemental by column distance) and
    lines up again on the opposite edge.
  * Four Dragon Cult add types (physical-resistant, elemental-resistant,
    archer, pyromancer), spawned per section.
What is NOT built: a boss deck for Ssevatis, any heroic-specific mechanic,
loot, art for Vari'el / Ssevatis / the adds.
"""

import random

import combat_trace
from attack_colors import FIRE
from coords import Coords
from encounters.encounter_base import EncounterBase, NORMAL, HEROIC
from encounters.enemy_ai import basic_action, make_enemy_move
from figure import Figure, FigureType
from game_targeting import TargetingContext
from line_of_sight import has_line_of_sight

BOARD_WIDTH = 11
BOARD_HEIGHT = 30          # PLACEHOLDER: 3 sections of 9 rows + 3 gate rows
GATE_ROWS = (9, 19, 29)    # one gate closes off the top of each section
SECTION_ROWS = ((0, 8), (10, 18), (20, 28))
VARIEL_SIZE = 2            # Vari'el is a 2x2 figure (display only, see get_cell_highlights)

GATE_NAME = 'Rampart Gate'
FIREBALL_NAME = 'Incoming Fireball'


class GatekeeperFigure(Figure):
    """Ssevatis. When a hit takes him to or past the next gate threshold, the
    whole hit counts (52 HP hit for 8 -> 44), that gate opens and he teleports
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
# Dragon Cult adds (all PLACEHOLDER stats). Defense: a hit is blocked on a
# d6 roll >= the defense value, so LOWER is tougher.
# --------------------------------------------------------------------------

ADD_CONFIGS = {
    'ironscale': {
        'name': 'Cult Ironscale', 'prefix': 'Ir',
        'icon': 'cult_ironscale',
        'description': 'Melee. Resists physical, weak to elemental.',
        'stats': dict(health=8, physical_def=3, elemental_def=6, move=1, physical_dmg=2, elemental_dmg=0, attack_range=1),
    },
    'emberguard': {
        'name': 'Cult Emberguard', 'prefix': 'Em',
        'icon': 'cult_emberguard',
        'description': 'Melee. Resists elemental, weak to physical.',
        'stats': dict(health=8, physical_def=6, elemental_def=3, move=1, physical_dmg=0, elemental_dmg=2, attack_range=1),
    },
    'archer': {
        'name': 'Cult Archer', 'prefix': 'Ar',
        'icon': 'cult_archer',
        'description': 'Shoots 1 Physical at the nearest hero it can see.',
        'stats': dict(health=5, physical_def=5, elemental_def=5, move=1, physical_dmg=1, elemental_dmg=0, attack_range=6),
    },
    'pyromancer': {
        'name': 'Cult Pyromancer', 'prefix': 'Py',
        'icon': 'cult_pyromancer',
        'description': 'Aims a fireball at a random hero; it lands next round.',
        'stats': dict(health=5, physical_def=5, elemental_def=4, move=0, physical_dmg=0, elemental_dmg=0, attack_range=0),
    },
}

# PLACEHOLDER: which adds appear in each section, spawned when that section
# opens (section 0 at the start of the fight).
SECTION_SPAWNS = (
    [('ironscale', Coords(3, 6)), ('emberguard', Coords(7, 6)), ('archer', Coords(1, 8)), ('pyromancer', Coords(9, 8))],
    [('ironscale', Coords(2, 15)), ('emberguard', Coords(8, 15)), ('archer', Coords(1, 18)),
     ('archer', Coords(9, 18)), ('pyromancer', Coords(5, 17))],
    [('ironscale', Coords(3, 25)), ('ironscale', Coords(7, 25)), ('emberguard', Coords(5, 24)),
     ('archer', Coords(0, 28)), ('pyromancer', Coords(10, 28)), ('pyromancer', Coords(2, 27))],
)


class EncounterRamparts(EncounterBase):
    MODES = (NORMAL, HEROIC)
    # Not finished: registered so it can be played from single-encounter mode,
    # but the campaign treats it as not built yet (api/campaign_session.fight_is_built).
    PLACEHOLDER = True
    # All PLACEHOLDER numbers. Heroic = +50% HP as with Sa'el/Comorragh, nothing else yet.
    #   fire_grace_rounds: rounds before the first row catches fire.
    #   fire_damage: Elemental damage to a hero standing in a burning row at the start of the enemy turn.
    #   breath_damage: Deep Breath damage by column distance from Vari'el's two columns (0 = under her).
    TUNING = {
        NORMAL: {'boss_health': 150, 'fire_grace_rounds': 2, 'fire_damage': 4,
                 'breath_damage': {0: 6, 1: 3, 2: 1}, 'add_health_mult': 1.0,
                 'fireball_damage': 3, 'fireball_splash': 1},
        HEROIC: {'boss_health': 225, 'fire_grace_rounds': 2, 'fire_damage': 6,
                 'breath_damage': {0: 6, 1: 3, 2: 1}, 'add_health_mult': 1.5,
                 'fireball_damage': 3, 'fireball_splash': 1},
    }

    def __init__(self, mode=NORMAL):
        super().__init__(mode)
        self.name = "Blazing Ramparts"
        self.gates_open = 0          # 0..3; the boss is in front of gate number gates_open
        self.burning_rows = 0        # rows 0..burning_rows-1 are on fire
        self.rounds_elapsed = 0
        # Vari'el: off-board, hanging over columns (variel_column, variel_column+1)
        self.variel_side = 'top'
        self.variel_column = random.randint(0, BOARD_WIDTH - VARIEL_SIZE)
        self.pending_fireballs = []  # [(pyromancer, marker figure)]

    # ------------------------------------------------------------------ setup

    def get_map_dimensions(self):
        return (BOARD_WIDTH, BOARD_HEIGHT)

    def get_deployment_zone(self):
        return [(x, y) for x in range(2, 9) for y in range(0, 3)]

    def setup_map(self, map):
        for row in GATE_ROWS:
            for x in range(BOARD_WIDTH):
                map.add_figure(Figure(GATE_NAME, FigureType.OBSTACLE, cell_color='#5a3a1a', icon='rampart_gate'), Coords(x, row))
        boss = GatekeeperFigure(
            "Ssevatis, Dragon Cult Gatekeeper", FigureType.BOSS,
            health=self.tuning['boss_health'], physical_def=4, elemental_def=4, move=2,
            physical_dmg=3, elemental_dmg=0, attack_range=1,  # PLACEHOLDER stats
            attack_color={'elemental': FIRE}, icon='ssevatis',
        )
        map.add_figure(boss, self._boss_post(0))
        self._spawn_section(map, 0)

    def _boss_post(self, gate_index):
        """Where Ssevatis stands guarding gate number gate_index: just in front of it."""
        return Coords(BOARD_WIDTH // 2, GATE_ROWS[gate_index] - 1)

    def _spawn_section(self, map, section):
        for kind, coords in SECTION_SPAWNS[section]:
            self.spawn_add(map, kind, coords)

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
        """HP Ssevatis can't drop below until the gate in front of him opens.
        None once only the final gate is left (his death opens it)."""
        if self.gates_open >= len(GATE_ROWS) - 1:
            return None
        max_hp = self.tuning['boss_health']
        return max_hp - max_hp * (self.gates_open + 1) // len(GATE_ROWS)

    def gate_threshold_reached(self):
        self.open_gate(self.gates_open)
        self.gates_open += 1
        boss = self.boss()
        combat_trace.record('banner', text=f"Gate {self.gates_open} opens! Ssevatis falls back.")
        print(f"Gate {self.gates_open} opens! {boss.name} teleports to the next gate.")
        target = self._boss_post(self.gates_open)
        if any(f.figure_type != FigureType.MARKER for f in self.map.get_square_contents(target)):
            target = self.map.nearest_empty_square(target)
        self.map.move_figure(boss, target)
        self._spawn_section(self.map, self.gates_open)

    def open_gate(self, index):
        for gate in [g for g in self.map.get_figures_by_name(GATE_NAME) if g.position.y == GATE_ROWS[index]]:
            self.map.remove_figure(gate)

    # ------------------------------------------------------------------ fire

    def burn_heroes(self):
        if not self.burning_rows:
            return
        damage = self.tuning['fire_damage']
        victims = [h for h in self.map.get_figures_by_type(FigureType.HERO)
                   if h.position is not None and h.position.y < self.burning_rows]
        if not victims:
            return
        combat_trace.record('banner', text='The ramparts burn')
        with combat_trace.color(FIRE), combat_trace.simultaneous():
            for hero in victims:
                self.map.deal_damage('Burning ramparts', hero, physical_damage=0, elemental_damage=damage)

    def advance_fire(self):
        self.rounds_elapsed += 1
        if self.rounds_elapsed >= self.tuning['fire_grace_rounds']:
            self.burning_rows = min(BOARD_HEIGHT, self.burning_rows + 1)

    # ------------------------------------------------------------------ Vari'el

    def breath_columns(self):
        """{column: damage} for Vari'el's next Deep Breath."""
        cols = {}
        for x in range(BOARD_WIDTH):
            dist = max(0, self.variel_column - x, x - (self.variel_column + VARIEL_SIZE - 1))
            dmg = self.tuning['breath_damage'].get(dist)
            if dmg:
                cols[x] = dmg
        return cols

    def deep_breath(self):
        combat_trace.record('banner', text="Vari'el: Deep Breath")
        cols = self.breath_columns()
        with combat_trace.color(FIRE), combat_trace.simultaneous():
            # PLACEHOLDER: hits heroes only (not cultists), with normal defense rolls.
            for hero in self.map.get_figures_by_type(FigureType.HERO, {TargetingContext.AOE_ABILITY_HITTABLE: True}):
                dmg = cols.get(hero.position.x) if hero.position else None
                if dmg:
                    self.map.deal_damage("Vari'el", hero, physical_damage=0, elemental_damage=dmg)
        # She ends up on the other edge and lines up a new pass.
        self.variel_side = 'bottom' if self.variel_side == 'top' else 'top'
        self.variel_column = self._choose_breath_column()

    def _choose_breath_column(self):
        """PLACEHOLDER: line up so a random hero is under her (random column if no heroes)."""
        heroes = [h for h in self.map.get_figures_by_type(FigureType.HERO) if h.position is not None]
        if not heroes:
            return random.randint(0, BOARD_WIDTH - VARIEL_SIZE)
        x = random.choice(heroes).position.x
        return max(0, min(BOARD_WIDTH - VARIEL_SIZE, x - random.randint(0, VARIEL_SIZE - 1)))

    # ------------------------------------------------------------------ adds

    def activate_adds(self):
        for add in list(self.map.get_figures_by_type(FigureType.MINION)):
            if add not in self.map.figures:
                continue
            kind = add.get_effect('cult_type')
            if kind == 'archer':
                self.archer_action(add)
            elif kind == 'pyromancer':
                pass  # handled by resolve/aim fireballs
            else:
                basic_action(self.map, add)

    def archer_action(self, archer):
        """Shoot the nearest hero in range with a clear shot (gates block sight); else step toward the nearest."""
        heroes = [h for h in self.map.get_figures_by_type(FigureType.HERO, {TargetingContext.ENEMY_TARGETABLE: True})
                  if h.position is not None]
        if not heroes:
            return
        heroes.sort(key=lambda h: self.map.distance_between(archer.position, h.position))
        for hero in heroes:
            if (self.map.distance_between(archer.position, hero.position) <= archer.attack_range
                    and has_line_of_sight(self.map, archer.position, hero.position, blocking_types=(FigureType.OBSTACLE,))):
                self.map.deal_damage(archer, hero, archer.physical_dmg, archer.elemental_dmg)
                return
        make_enemy_move(self.map, enemy=archer, player=heroes[0])

    def resolve_fireballs(self):
        pending, self.pending_fireballs = self.pending_fireballs, []
        for caster, marker in pending:
            if marker not in self.map.figures:
                continue
            origin = marker.position
            self.map.remove_figure(marker)
            if caster not in self.map.figures:
                continue  # PLACEHOLDER: a dead pyromancer's fireball fizzles
            combat_trace.record('aoe', source=caster, origin=origin, radius=1, physical=0,
                                elemental=self.tuning['fireball_damage'])
            with combat_trace.simultaneous():
                for hero in self.map.get_figures_by_type(FigureType.HERO, {TargetingContext.AOE_ABILITY_HITTABLE: True}):
                    d = self.map.distance_between(origin, hero.position)
                    dmg = self.tuning['fireball_damage'] if d == 0 else self.tuning['fireball_splash'] if d <= 1 else 0
                    if dmg:
                        self.map.deal_damage(caster, hero, 0, dmg)

    def aim_fireballs(self):
        heroes = [h for h in self.map.get_figures_by_type(FigureType.HERO, {TargetingContext.ENEMY_TARGETABLE: True})
                  if h.position is not None]
        if not heroes:
            return
        for caster in self.map.get_figures_by_type(FigureType.MINION):
            if caster.get_effect('cult_type') != 'pyromancer':
                continue
            target = random.choice(heroes)
            marker = Figure(FIREBALL_NAME, FigureType.MARKER, cell_color='#ff8c1a', icon='fireball_marker')
            self.map.add_figure(marker, target.position, on_occupied='colocate')
            self.pending_fireballs.append((caster, marker))

    # ------------------------------------------------------------------ turn

    def perform_boss_turn(self):
        # PLACEHOLDER order: fire, breath, fireballs land, boss, adds, new fireballs, fire rises.
        self.burn_heroes()
        self.deep_breath()
        self.resolve_fireballs()
        boss = self.boss()
        if boss is not None:
            combat_trace.record('banner', text=f"{boss.name}: basic attack")
            basic_action(self.map, boss)  # PLACEHOLDER: no boss deck yet
        self.activate_adds()
        self.aim_fireballs()
        self.advance_fire()

    # ------------------------------------------------------------------ display

    VIEW_ROWS = 11  # rows shown on screen at once

    def get_view_window(self):
        # Default view: the bottom row shown is the next one to catch fire.
        bottom = max(0, min(self.burning_rows, BOARD_HEIGHT - self.VIEW_ROWS))
        return {'rows': self.VIEW_ROWS, 'bottom_row': bottom}

    def get_boss_display_info(self):
        threshold = self.next_gate_threshold()
        gate_text = (f"Gates open: {self.gates_open}/{len(GATE_ROWS)}. "
                     + (f"The next gate opens when Ssevatis drops to {threshold} HP."
                        if threshold is not None else "Kill Ssevatis to open the final gate."))
        burning = (f"Rows 1-{self.burning_rows} are burning ({self.tuning['fire_damage']} Elemental to any hero "
                   f"in them at the start of the enemy turn)." if self.burning_rows else "Nothing is burning yet.")
        cols = self.breath_columns()
        lane = f"columns {self.variel_column + 1}-{self.variel_column + VARIEL_SIZE}"
        return [
            {'name': 'Ssevatis (placeholder)', 'text': 'Basic attack only: his deck is not designed yet. ' + gate_text},
            {'name': "Vari'el: Deep Breath", 'text': (
                f"Lined up over {lane} from the {self.variel_side}. Next enemy turn she breathes down them: "
                f"{max(cols.values())} Elemental under her, less to the sides, then lines up on the other edge.")},
            {'name': 'Rising fire', 'text': burning + " One more row catches fire every round."},
        ]

    def get_cell_highlights(self):
        highlights = super().get_cell_highlights()
        w, h = BOARD_WIDTH, BOARD_HEIGHT
        if self.burning_rows:
            highlights.append({'kind': 'zone', 'color': 'rgba(255,70,0,0.45)',
                               'coords': [Coords(x, y) for y in range(min(self.burning_rows, h)) for x in range(w)]})
            highlights.append({'kind': 'icon', 'image': 'burning', 'opacity': 0.35,
                               'coords': [Coords(x, y) for y in range(min(self.burning_rows, h)) for x in range(w)]})
        if self.rounds_elapsed + 1 >= self.tuning['fire_grace_rounds'] and self.burning_rows < h:
            highlights.append({'kind': 'zone', 'color': 'rgba(255,150,0,0.18)',
                               'coords': [Coords(x, self.burning_rows) for x in range(w)]})
        shades = {6: 'rgba(255,60,20,0.30)', 3: 'rgba(255,120,20,0.20)', 1: 'rgba(255,190,60,0.12)'}
        for x, dmg in self.breath_columns().items():
            highlights.append({'kind': 'zone', 'color': shades.get(dmg, 'rgba(255,120,20,0.2)'),
                               'coords': [Coords(x, y) for y in range(self.burning_rows, h)]})
        # 'edge' pins her just outside the top/bottom of the visible window
        # (the board scrolls), at her columns; coords[0].x is her left column.
        highlights.append({'kind': 'sprite', 'edge': self.variel_side,
                           'coords': [Coords(self.variel_column, 0)],
                           'w': VARIEL_SIZE, 'h': VARIEL_SIZE, 'image': 'variel', 'label': "Vari'el",
                           'color': FIRE})
        return highlights
