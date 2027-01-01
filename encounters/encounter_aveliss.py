"""
Aveliss the Seducer (campaign fight 4), built from Andrew's aveliss.txt.

Enemy turn:
  1. A card that lasts the whole round (Sweet Venom, Stolen Power) takes effect.
  2. Doomed Consorts and Doomed Spirits act.
  3. Last round's Deathbolts fly, each from her to where its hero is now. It hits the
     first figure in the way (line_of_sight.py), so heroes can hide behind Consorts.
  4. Unholy Ground hurts and slows everyone on it but Aveliss.
  5. Any other card takes effect, and she moves and attacks.
  6. She marks heroes for the next Deathbolts, and Soul Bindings deal their damage.

Killing a Consort leaves a Spirit that can't die, and another Consort arrives. What
Aveliss does to a Consort is true damage; what she does to a Spirit heals it.

Readings of the notes that Andrew may want to change are in docs/ENCOUNTER_DESIGNS.md.
"""

import random

import combat_trace
from attack_colors import BLIGHT, METALLIC
from combat_helpers import chain_effect
from coords import Coords
from encounters.encounter_base import EncounterBase, NORMAL, HEROIC, DUO
from encounters.enemy_ai import basic_action
from figure import Figure, FigureType
from game_conditions import Condition
from game_events import GameEvent
from game_targeting import TargetingContext
from line_of_sight import first_figure_on_line, squares_on_line

AVELISS_NAME = 'Aveliss the Seducer'
CONSORT_NAME = 'Doomed Consort'
SPIRIT_NAME = 'Doomed Spirit'

SOUL_COLOR = '#ff6fb5'
GROUND_COLOR = '#4b5a1a'

FRENZY_FIRST_ROUND = 2   # basic actions in the round Stolen Power is played; 1 more each round after
CONSORT_AURA_RANGE = 2   # Consorts this close each improve her defenses by 1
SPIRIT_MAX_HEALTH = 10
CHAIN_RANGE = 2
SOUL_BINDING_BREAK_RANGE = 8
UNHOLY_GROUND_RADIUS = 1
UNHOLY_GROUND_DAMAGE = 1


def _is_aveliss(source):
    return isinstance(source, Figure) and source.is_called(AVELISS_NAME)


# ---------------------------------------------------------------------- cards

def deathbolt_volley(encounter, aveliss):
    encounter.volley = True


def chain_of_demise(encounter, aveliss):
    """1 Elemental to a random hero, then on to the nearest hero, Consort or Spirit within
    Range 2 that it hasn't hit yet (ties are random), 1 more damage each jump."""
    game_map = encounter.map
    heroes = encounter.heroes({TargetingContext.AOE_ABILITY_HITTABLE: True})
    if not heroes:
        return

    def can_jump_to():
        return encounter.heroes({TargetingContext.AOE_ABILITY_HITTABLE: True}) + encounter.minions()

    def strike(target, jump):
        game_map.deal_damage(aveliss, target, physical_damage=0, elemental_damage=1 + jump)

    chain_effect(aveliss, random.choice(heroes), strike, can_jump_to, CHAIN_RANGE, nearest=True)


def soul_binding(encounter, aveliss):
    """Link random heroes to the closest other hero. Nobody is in two links at once."""
    for _ in range(encounter.tuning['soul_bindings']):
        linked = [h for link in encounter.soul_links for h in link['heroes']]
        unlinked = [h for h in encounter.heroes() if h not in linked]
        if len(unlinked) < 2:
            return
        first = random.choice(unlinked)
        others = [h for h in unlinked if h is not first]
        random.shuffle(others)
        second = min(others, key=lambda h: encounter.map.distance_between(first.position, h.position))
        encounter.soul_links.append({'heroes': (first, second), 'damage': 1})
        encounter.update_soul_links()


def sweet_venom(encounter, aveliss):
    encounter.sweet_venom = True


def queen_of_decay(encounter, aveliss):
    heroes = encounter.heroes()
    if not heroes:
        return
    center = random.choice(heroes).position
    for square in encounter.map.get_squares_within_distance(center, UNHOLY_GROUND_RADIUS):
        if square not in encounter.unholy_ground:
            encounter.unholy_ground.append(square)


def stolen_power(encounter, aveliss):
    if not encounter.frenzy:  # still in the last one: it just carries on
        encounter.frenzy = FRENZY_FIRST_ROUND
        encounter.show_frenzy()


# whole_round: takes effect at the start of the enemy turn rather than when Aveliss acts
CARDS = [
    {'id': 1, 'name': 'Deathbolt Volley', 'function': deathbolt_volley, 'color': BLIGHT},
    {'id': 2, 'name': 'Chain of Demise', 'function': chain_of_demise, 'color': BLIGHT},
    {'id': 3, 'name': 'Soul Binding', 'function': soul_binding, 'color': SOUL_COLOR},
    {'id': 4, 'name': 'Sweet Venom', 'function': sweet_venom, 'whole_round': True},
    {'id': 5, 'name': 'Queen of Decay', 'function': queen_of_decay, 'color': BLIGHT},
    {'id': 99, 'name': 'Stolen Power', 'function': stolen_power, 'whole_round': True},
]
LAST_CARD = 'Stolen Power'  # always at the bottom of the deck


class EncounterAveliss(EncounterBase):
    MODES = (NORMAL, HEROIC)
    DUO_MODES = (DUO,)
    DUO_PARTY_SIZE = 5
    # Campaign runs still stop in front of her (api/campaign_session.fight_is_built).
    # Remove this to let them in.
    PLACEHOLDER = True
    # boss_start / consort_starts: she starts one square in front of the middle of the back
    #   edge, the Consorts 5 in front of her (two players: 3 to each side).
    # back_center: where a new Consort arrives.
    COMMON = {'board_size': 11, 'boss_size': 1, 'boss_icon': 'aveliss', 'boss_start': (5, 9),
              'consort_starts': ((5, 4),), 'back_center': (5, 10), 'consort_physical': 1,
              'death_bolts': 1, 'death_bolt_damage': 4, 'soul_bindings': 1, 'consorts_frenzy': False}
    TUNING = {
        NORMAL: {**COMMON, 'boss_health': 150, 'consort_health': 25},
        # Not in Andrew's notes: 50% more HP, as in the other fights
        HEROIC: {**COMMON, 'boss_health': 225, 'consort_health': 37},
        DUO: {**COMMON, 'boss_health': 300, 'consort_health': 50, 'board_size': 12, 'boss_size': 2,
              'boss_icon': 'aveliss_large', 'consort_starts': ((2, 4), (9, 4)), 'back_center': (5, 11),
              'consort_physical': 3, 'death_bolts': 2, 'soul_bindings': 2, 'consorts_frenzy': True},
    }

    def __init__(self, mode=NORMAL):
        super().__init__(mode)
        self.name = AVELISS_NAME
        self.card_list = [{**card, 'text': self._card_text(card['name'])} for card in CARDS]
        self.death_bolt_targets = []  # heroes marked for a Deathbolt next enemy turn
        self.volley = False           # this round she marks every hero
        self.sweet_venom = False
        self.frenzy = 0               # basic actions a round while frenzied, 0 when she isn't
        self.soul_links = []          # {'heroes': (Figure, Figure), 'damage': what they take next}
        self.unholy_ground = []       # Coords, for the rest of the fight
        self.shuffle_deck()
        self.get_next_card()

    # ------------------------------------------------------------------ deck

    def _card_text(self, name):
        t = self.tuning
        two = self.mode == DUO
        frenzied = 'Aveliss and her Consorts enter' if two else 'Aveliss enters'
        return {
            'Deathbolt Volley': "This round Aveliss marks every hero for a Deathbolt.",
            'Chain of Demise': (
                f"1 Elemental damage to a random hero. It then chains to the nearest hero, Doomed Consort or Doomed "
                f"Spirit within Range {CHAIN_RANGE} that it hasn't hit yet, dealing 1 more damage each jump, until "
                f"nobody is left in range."),
            'Soul Binding': (
                f"Links {t['soul_bindings']} random hero{'es' if two else ''} to the closest other unlinked hero. Linked "
                f"heroes both take Elemental damage at the end of each enemy turn: 1, then 2, then 3, and so on. A link "
                f"ends when the two are at least Range {SOUL_BINDING_BREAK_RANGE} apart."),
            'Sweet Venom': (
                "For this whole enemy turn, a hero who loses health from damage also gains that much Poison."),
            'Queen of Decay': (
                f"Marks a random hero's square and all squares within Range {UNHOLY_GROUND_RADIUS} as Unholy Ground for "
                f"the rest of the fight. After her minions act, every figure on Unholy Ground except Aveliss takes "
                f"{UNHOLY_GROUND_DAMAGE} Elemental damage and is Slowed for 1 round."),
            'Stolen Power': (
                f"{frenzied} a Frenzy: {FRENZY_FIRST_ROUND} basic actions{' each' if two else ''} this round, "
                f"{FRENZY_FIRST_ROUND + 1} next round, and so on. A hero struck by a frenzied attack has 1 lower "
                f"targeting priority and -1 to all defenses until the attacker is done. Killing a Doomed Consort ends "
                f"the Frenzy."),
        }[name]

    def shuffle_deck(self):
        cards = [c for c in self.card_list if c['name'] != LAST_CARD]
        random.shuffle(cards)
        self.deck = cards + [c for c in self.card_list if c['name'] == LAST_CARD]

    def get_next_card(self):
        if not self.deck:
            self.shuffle_deck()
        self.next_card = self.deck.pop(0)

    def get_card_reference(self):
        return [
            {'title': 'Deck', 'cards': self.card_list,
             'note': f"Shuffled, except that {LAST_CARD} is always at the bottom."},
            {'title': 'Always in play', 'note': None, 'cards': [
                {'name': 'Deathbolt', 'text': self._death_bolt_text()},
                {'name': 'Doomed Consorts', 'text': ' '.join(self._consort_notes())},
                {'name': 'Doomed Spirits', 'text': ' '.join(self._spirit_notes())}]},
        ]

    # ------------------------------------------------------------------ setup

    def get_map_dimensions(self):
        return self.tuning['board_size'], self.tuning['board_size']

    def get_deployment_zone(self):
        return [(x, y) for x in range(self.tuning['board_size']) for y in range(2)]

    def setup_map(self, map):
        for event in (GameEvent.FIGURE_ADDED, GameEvent.FIGURE_MOVED, GameEvent.FIGURE_REMOVED):
            map.events.register(event, self._update_consort_aura)
        map.events.register(GameEvent.FIGURE_MOVED, self.update_soul_links)
        map.events.register(GameEvent.FIGURE_REMOVED, self.update_soul_links)
        map.events.register(GameEvent.FIGURE_DEATH, self._consort_death_listener)
        map.events.register(GameEvent.FIGURE_REMOVED, self._consort_removed_listener)
        map.events.register(GameEvent.DAMAGE_TAKEN, self._spirit_damage_listener)
        map.events.register(GameEvent.DAMAGE_RESOLVED, self._spirit_strength_listener)
        map.events.register(GameEvent.HEALED, self._spirit_strength_listener)
        map.events.register(GameEvent.DAMAGE_RESOLVED, self._sweet_venom_listener)

        t = self.tuning
        aveliss = Figure(AVELISS_NAME, FigureType.BOSS, health=t['boss_health'], physical_def=4, elemental_def=4,
                         move=3, physical_dmg=4, elemental_dmg=0, attack_range=1, size=t['boss_size'],
                         attack_color={'physical': METALLIC, 'elemental': BLIGHT}, icon=t['boss_icon'])
        map.add_figure(aveliss, Coords(*t['boss_start']))
        for square in t['consort_starts']:
            self.add_consort(Coords(*square))

    def add_consort(self, coords):
        consort = Figure(CONSORT_NAME, FigureType.MINION, health=self.tuning['consort_health'], physical_def=4,
                         elemental_def=4, move=2, physical_dmg=self.tuning['consort_physical'], elemental_dmg=0,
                         attack_range=1, icon='consort')
        consort.add_effect('true_damage_from', AVELISS_NAME)
        self.map.add_figure(consort, coords, on_occupied='find_empty')

    def add_spirit(self, coords):
        spirit = Figure(SPIRIT_NAME, FigureType.MINION, health=SPIRIT_MAX_HEALTH, physical_def=4, elemental_def=4,
                        attack_range=1, icon='spirit')
        spirit.current_health = 1
        spirit.add_effect('min_health', 1)
        self._spirit_strength_listener(spirit)
        self.map.add_figure(spirit, coords, on_occupied='find_empty')

    def boss(self):
        bosses = self.map.get_figures_by_type(FigureType.BOSS)
        return bosses[0] if bosses else None

    def heroes(self, filters=None):
        return [h for h in self.map.get_figures_by_type(
            FigureType.HERO, filters or {TargetingContext.ENEMY_TARGETABLE: True}) if h.position is not None]

    def minions(self):
        return self.map.get_figures_by_name(CONSORT_NAME) + self.map.get_figures_by_name(SPIRIT_NAME)

    # ------------------------------------------------------------------ Consorts and Spirits

    def _consorts_near(self, aveliss):
        return sum(self.map.distance_to_figure(c.position, aveliss) <= CONSORT_AURA_RANGE
                   for c in self.map.get_figures_by_name(CONSORT_NAME))

    def _update_consort_aura(self, figure, **kwargs):
        if not (figure.is_called(CONSORT_NAME) or _is_aveliss(figure)):
            return
        aveliss = self.boss()
        if aveliss is None:
            return
        bonus = self._consorts_near(aveliss)
        change = bonus - aveliss.get_effect('consort_aura', 0)
        if change:
            aveliss.physical_def -= change
            aveliss.elemental_def -= change
            aveliss.add_effect('consort_aura', bonus, overwrite=True)

    def _consort_death_listener(self, figure, **kwargs):
        if not figure.is_called(CONSORT_NAME):
            return
        figure.add_effect('died', True, overwrite=True)
        if self.frenzy:
            self.frenzy = 0
            self.show_frenzy()
            combat_trace.record('banner', text="The Frenzy is broken!")

    def _consort_removed_listener(self, figure, coords, **kwargs):
        # Once it's off the board, so that its square is free for the Spirit
        if figure.is_called(CONSORT_NAME) and figure.get_effect('died'):
            self.add_spirit(coords)
            self.add_consort(Coords(*self.tuning['back_center']))

    def _spirit_damage_listener(self, figure, damage_taken, damage_source=None, **kwargs):
        """Damage from Aveliss heals a Spirit, and no other damage takes it below 1 HP."""
        if not figure.is_called(SPIRIT_NAME):
            return
        total = damage_taken['physical_damage_taken'] + damage_taken['elemental_damage_taken']
        if _is_aveliss(damage_source):
            damage_taken['physical_damage_taken'] = damage_taken['elemental_damage_taken'] = 0
            if total:
                figure.heal(total, source=damage_source)
            return
        ignored = max(0, total - (figure.current_health - 1))
        from_physical = min(ignored, damage_taken['physical_damage_taken'])
        damage_taken['physical_damage_taken'] -= from_physical
        damage_taken['elemental_damage_taken'] -= ignored - from_physical

    def _spirit_strength_listener(self, figure, **kwargs):
        if figure.is_called(SPIRIT_NAME):
            figure.physical_dmg = figure.base_move = figure.current_health

    # ------------------------------------------------------------------ Frenzy

    def is_frenzied(self, figure):
        return bool(self.frenzy) and (_is_aveliss(figure) or (
            figure.is_called(CONSORT_NAME) and self.tuning['consorts_frenzy']))

    def show_frenzy(self):
        """Keep the icon on whoever is frenzied up to date."""
        for figure in self.map.get_figures_by_type([FigureType.BOSS, FigureType.MINION]):
            figure.add_effect('frenzy', self.frenzy if self.is_frenzied(figure) else None, overwrite=True)

    def activate(self, figure):
        """A figure's basic action, or several while it is frenzied. Whoever a frenzied attack
        strikes is less of a target, and easier to hurt, until the figure is done."""
        struck = []

        def after_attack(target):
            if self.is_frenzied(figure):
                self._weaken(target, 1)
                struck.append(target)

        actions = 0
        while figure in self.map.figures and actions < (self.frenzy if self.is_frenzied(figure) else 1):
            basic_action(self.map, figure, after_attack=after_attack)
            actions += 1
        for target in struck:
            self._weaken(target, -1)

    @staticmethod
    def _weaken(target, amount):
        target.physical_def += amount
        target.elemental_def += amount
        target.targeting_parameters[TargetingContext.TARGETING_PRIORITY] -= amount

    # ------------------------------------------------------------------ Deathbolts

    def _death_bolt_origin(self, aveliss):
        return self.map.center_of(aveliss)

    def death_bolt_hit(self, target):
        """The figure a Deathbolt at this hero would hit right now, or None."""
        aveliss = self.boss()
        if aveliss is None or target.position is None:
            return None
        return first_figure_on_line(self.map, self._death_bolt_origin(aveliss), target.position, ignore=(aveliss,))

    def _mark(self, targets):
        for hero in self.death_bolt_targets:
            hero.add_effect('death_bolt', None, overwrite=True)
        self.death_bolt_targets = targets
        for hero in targets:
            hero.add_effect('death_bolt', True, overwrite=True)

    def resolve_death_bolts(self):
        targets = self.death_bolt_targets
        self._mark([])
        for target in targets:
            victim = self.death_bolt_hit(target)
            if victim is None:  # its hero has died
                continue
            blocked = '' if victim is target else f" instead of {target.name}"
            combat_trace.record('banner', text=f"Deathbolt hits {victim.name}{blocked}")
            with combat_trace.color(BLIGHT):
                self.map.deal_damage(self.boss(), victim, physical_damage=0,
                                     elemental_damage=self.tuning['death_bolt_damage'])

    def aim_death_bolts(self):
        heroes = self.heroes()
        if not self.volley:
            heroes = random.sample(heroes, min(self.tuning['death_bolts'], len(heroes)))
        self.volley = False
        self._mark(heroes)

    # ------------------------------------------------------------------ Soul Binding

    def update_soul_links(self, **kwargs):
        """End the links whose heroes are far enough apart or no longer both alive, and keep the
        icons on the others up to date."""
        if not self.soul_links:
            return
        kept = []
        for link in self.soul_links:
            first, second = link['heroes']
            holds = (first.position is not None and second.position is not None and
                     self.map.distance_between(first.position, second.position) < SOUL_BINDING_BREAK_RANGE)
            for hero in link['heroes']:
                hero.add_effect('soul_bound', link['damage'] if holds else None, overwrite=True)
            if holds:
                kept.append(link)
        self.soul_links = kept

    def resolve_soul_links(self):
        for link in list(self.soul_links):
            if link not in self.soul_links:
                continue
            damage = link['damage']
            link['damage'] += 1
            with combat_trace.color(SOUL_COLOR), combat_trace.simultaneous():
                for hero in link['heroes']:
                    if hero.position is not None:
                        self.map.deal_damage(self.boss(), hero, physical_damage=0, elemental_damage=damage)
        self.update_soul_links()

    # ------------------------------------------------------------------ other cards

    def _sweet_venom_listener(self, figure, health_lost=0, **kwargs):
        if self.sweet_venom and health_lost > 0 and figure.figure_type == FigureType.HERO and figure.position is not None:
            figure.add_condition(Condition.POISON, health_lost)

    def resolve_unholy_ground(self, aveliss):
        standing = [f for f in self.map.get_figures_by_type([FigureType.HERO, FigureType.MINION])
                    if f.targeting_parameters[TargetingContext.AOE_ABILITY_HITTABLE]
                    and any(square in self.unholy_ground for square in self.map.squares_of(f))]
        with combat_trace.color(BLIGHT), combat_trace.simultaneous():
            for figure in standing:
                self.map.deal_damage(aveliss, figure, physical_damage=0, elemental_damage=UNHOLY_GROUND_DAMAGE)
                if figure in self.map.figures:
                    # Her minions have already acted, and Slowed drops at the end of this turn
                    rounds = 2 if figure.figure_type == FigureType.MINION else 1
                    figure.add_condition(Condition.SLOWED, rounds, incremental=False)

    # ------------------------------------------------------------------ turn

    def play_card(self, card, aveliss):
        combat_trace.record('banner', text=f"{self.name}: {card['name']}")
        with combat_trace.color(card.get('color')):
            card['function'](self, aveliss)

    def perform_boss_turn(self):
        aveliss = self.boss()
        if aveliss is None:
            return
        card = self.next_card
        if card.get('whole_round'):
            self.play_card(card, aveliss)
        for minion in self.minions():
            self.activate(minion)
        self.resolve_death_bolts()
        self.resolve_unholy_ground(aveliss)
        if not card.get('whole_round'):
            self.play_card(card, aveliss)
        self.activate(aveliss)
        self.aim_death_bolts()
        self.resolve_soul_links()
        self.sweet_venom = False
        if self.frenzy:
            self.frenzy += 1
            self.show_frenzy()
        self.get_next_card()

    # ------------------------------------------------------------------ display

    def _death_bolt_text(self):
        count = self.tuning['death_bolts']
        return (f"At the end of each of her turns Aveliss marks {count} random hero{'es' if count > 1 else ''}. Next enemy "
                f"turn, after her minions act, she fires a Deathbolt at where each marked hero is then. It deals "
                f"{self.tuning['death_bolt_damage']} Elemental damage to the first figure in the way.")

    def _consort_notes(self):
        return [f"Each Consort within {CONSORT_AURA_RANGE} spaces of Aveliss improves her defenses by 1 (2+ at best).",
                "Damage from Aveliss ignores a Consort's defenses.",
                "When a Consort dies it leaves a Doomed Spirit, any Frenzy ends, and another Consort arrives at the back "
                "of the arena."]

    def _spirit_notes(self):
        return ["Its attack and move are equal to its HP.",
                "It can't die: damage never takes it below 1 HP.",
                f"Damage from Aveliss that gets past its defenses heals it instead, up to {SPIRIT_MAX_HEALTH} HP."]

    def get_figure_notes(self, figure):
        if figure.figure_type == FigureType.BOSS:
            notes = ["Each enemy turn: Consorts and Spirits act, her Deathbolts fly, her card (shown on the right) takes "
                     "effect, she moves toward the nearest hero and attacks, then she marks heroes for the next Deathbolts."]
            near = figure.get_effect('consort_aura', 0)
            if near:
                notes.append(f"Her defenses are {near} better because of the Consort{'s' if near > 1 else ''} near her.")
            return notes
        if figure.is_called(CONSORT_NAME):
            return self._consort_notes()
        if figure.is_called(SPIRIT_NAME):
            return self._spirit_notes()
        notes = []
        if figure in self.death_bolt_targets:
            hit = self.death_bolt_hit(figure)
            notes.append("Marked for a Deathbolt next enemy turn." + (
                f" Right now it would hit {hit.name} instead." if hit not in (None, figure) else ''))
        for link in self.soul_links:
            if figure in link['heroes']:
                other = next(h for h in link['heroes'] if h is not figure)
                notes.append(f"Soul Bound to {other.name}: {link['damage']} Elemental damage to both at the end of the enemy "
                             f"turn. They are {self.map.distance_between(figure.position, other.position)} apart, and "
                             f"{SOUL_BINDING_BREAK_RANGE} breaks it.")
        return notes

    def get_boss_display_info(self):
        items = super().get_boss_display_info()
        if self.frenzy:
            who = 'Aveliss and her Consorts take' if self.tuning['consorts_frenzy'] else 'Aveliss takes'
            items.append({'name': 'FRENZY', 'text': f"{who} {self.frenzy} basic actions{' each' if self.tuning['consorts_frenzy'] else ''} "
                                                    f"next enemy turn, and 1 more every turn after. Kill a Doomed Consort to end it."})
        if self.death_bolt_targets:
            lines = []
            for target in self.death_bolt_targets:
                hit = self.death_bolt_hit(target)
                if hit is not None:
                    lines.append(target.name if hit is target else f"{target.name} (blocked by {hit.name})")
            if lines:
                items.append({'name': 'Deathbolt', 'text': (
                    f"Aimed at {', '.join(lines)}. {self.tuning['death_bolt_damage']} Elemental damage to the first figure "
                    f"in the way next enemy turn.")})
        for link in self.soul_links:
            first, second = link['heroes']
            items.append({'name': 'Soul Binding', 'text': (
                f"{first.name} and {second.name} each take {link['damage']} Elemental damage at the end of the enemy turn. Get them "
                f"{SOUL_BINDING_BREAK_RANGE} apart to break it (now {self.map.distance_between(first.position, second.position)}).")})
        items.append({'name': 'Doomed Consorts', 'text': ' '.join(self._consort_notes())})
        return items

    def get_cell_highlights(self):
        highlights = super().get_cell_highlights()
        if self.unholy_ground:
            highlights.append({'kind': 'ground', 'coords': list(self.unholy_ground), 'color': GROUND_COLOR})
            highlights.append({'kind': 'ring', 'coords': list(self.unholy_ground), 'color': '#a6c13c',
                               'tip': f"Unholy Ground: every figure here except Aveliss takes {UNHOLY_GROUND_DAMAGE} Elemental "
                                      f"damage and is Slowed, after her minions act."})
        for link in self.soul_links:
            highlights.append({'kind': 'ring', 'coords': [h.position for h in link['heroes']], 'color': SOUL_COLOR,
                               'label': '🔗', 'dashed': True})
        aveliss = self.boss() if self.map else None
        if aveliss is None:
            return highlights
        origin = self._death_bolt_origin(aveliss)
        for target in self.death_bolt_targets:
            hit = self.death_bolt_hit(target)
            if hit is None:
                continue
            line = [c for c in squares_on_line(origin, target.position) if c not in self.map.squares_of(aveliss)]
            line = line[:line.index(hit.position) + 1]  # the bolt stops at whatever it hits
            highlights.append({'kind': 'zone', 'coords': line, 'color': 'rgba(91,107,31,0.45)',
                               'tip': f"Path of the Deathbolt aimed at {target.name}: it hits the first figure in the way "
                                      f"next enemy turn."})
            highlights.append({'kind': 'arrow', 'coords': [origin, hit.position], 'color': '#a6c13c'})
        return highlights
