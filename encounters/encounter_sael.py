from attack_colors import METALLIC, ICE
import combat_trace
from encounters.encounter_base import EncounterBase, NORMAL, HEROIC
from encounters.card_effects_sael import (
    sael_avalanche_crush,
    sael_storm_shield,
    sael_chilling_winds,
    sael_icicle_shards,
    sael_frozen_servants,
    sael_frost_tomb,
    sael_whirlwind,
    sael_frost_breath,
    sael_ice_collapse,
    sael_eye_of_the_storm,
    sael_biting_cold_listener,
    sael_biting_cold_damage_listener,
    FROST_TOMB_DAMAGE,
    ICE_COLLAPSE_DIRECT,
    ICE_COLLAPSE_ADJACENT,
)
from figure import Figure, FigureType
import random
from coords import Coords
from encounters.enemy_ai import basic_action
from game_targeting import TargetingContext
from game_events import GameEvent

BLIZZARD_RADIUS = 2
BLIZZARD_DAMAGE = 1  # Elemental, to every hero in the radius each time a blizzard moves

sael_cards = [
    {   
        "id" : 1,
        "name": "Avalanche Crush",
        "text" : "Sa'el performs three basic actions this round.  Each attack knocks the target back 1 space per damage done.",
        "function" : sael_avalanche_crush,
    },
    {   
        "id" : 2,
        "name": "Storm Shield",
        "text" : "After her basic action, Sa'el gains 10 Shield and deals 1 Elemental damage to all heroes.  While the shield is active, she deals 1 Elemental Damage to all heroes at the start of each of her turns.",
        "function" : sael_storm_shield,
    },
    {   
        "id" : 3,
        "name": "Chilling Winds",
        "text" : "After her basic action, Sa'el deals 1 Elemental damage to all heroes.  Each hero that takes damage gains 1 Slowed.",
        "function" : sael_chilling_winds,
    },
    {   
        "id" : 4,
        "name": "Icicle Shards",
        "text" : "After her basic action, Sa'el deals 1 Physical damage to all heroes.  Each hero that takes damage gains Bleed equal to their missing HP.",
        "function" : sael_icicle_shards,
    },
    {   
        "id" : 5,
        "name": "Frozen Servants",
        "text" : "Sa'el summons 2 Frost Elementals at the spawn points.  Each elemental has 5HP.  On future turns, Elementals act before Sa'el, with Move 1 and Attack 1 Physical + 1 Elemental.",
        "function" : sael_frozen_servants,
    },
    {   
        "id" : 6,
        "name": "Frost Tomb",
        "text" : "After her basic action, Sa'el entombs a random hero in a Frost Tomb.  The hero is immobilized, unable to act, and takes 1 Elemental Damage at the end of each turn (hero or boss).  They can be healed, but otherwise are untargetable.  The Frost Tomb has 5HP.  If the Frost Tomb is destroyed, the hero is freed.",
        "function" : sael_frost_tomb,
    },
    {   
        "id" : 7,
        "name": "Whirlwind",
        "text" : "Sa'el's basic attack this round deals +1 Elemental Damage, and hits all heroes within 2 spaces of her.",
        "function" : sael_whirlwind,
    },
    {   
        "id" : 8,
        "name": "Frost Breath",
        "text" : "Sa'el's basic attack this round replaces its usual damage with 3 Elemental Damage, and hits all heroes within 4 spaces in a cone in front of her.",
        "function" : sael_frost_breath,
    },
    {   
        "id" : 9,
        "name": "Ice Collapse",
        "text" : "Sa'el marks two random squares containing heroes.  At the start of her next turn, place Impassible Terrain in those squares.  Any hero in a marked square takes 4 Physical and 4 Elemental Damage and is knocked back.  Any hero adjacent to a marked square takes 1 Physical and 1 Elemental Damage.",
        "function" : sael_ice_collapse,
    },
    {   
        "id" : 10,
        "name": "Eye of the Storm",
        "text" : "Sa'el gains 1 Biting Cold counter.  After her basic action, she deals 4 Elemental Damage to all heroes.  However, if a hero would lose health this way, they are instead Knocked Back that many spaces.  Reshuffle Sa'el's deck, and put this card back on the bottom.",
        "function" : sael_eye_of_the_storm,
    },
]

class EncounterSael(EncounterBase):
    MODES = (NORMAL, HEROIC)
    # Heroic: everything has 50% more HP, Sa'el starts with 1 Biting Cold counter,
    # each counter gives her attacks +1 Physical damage, and 2 blizzards.
    #   blizzard_start: where the first blizzard starts on the track; any others are
    #     spaced evenly after it (heroic: 3 and 9 o'clock).
    #   cold_physical_bonus: +Physical damage on Sa'el's attacks per Biting Cold counter.
    TUNING = {
        NORMAL: {'boss_health': 100, 'storm_shield': 10, 'elemental_health': 5, 'frost_tomb_health': 5,
                 'num_blizzards': 1, 'blizzard_start': (5, 8),
                 'starting_biting_cold': 0, 'cold_physical_bonus': 0},
        HEROIC: {'boss_health': 150, 'storm_shield': 15, 'elemental_health': 7, 'frost_tomb_health': 8,
                 'num_blizzards': 2, 'blizzard_start': (8, 5),
                 'starting_biting_cold': 1, 'cold_physical_bonus': 1},
    }

    def __init__(self, mode=NORMAL):
        super().__init__(mode)
        self.name = "Sael"
        self.card_list = self._cards_for_mode()
        self.biting_cold_counters = 0
        self.shuffle_deck()
        self.get_next_card()
        self.setup_blizzard_path()

    def _cards_for_mode(self):
        """The card list with this mode's numbers in the card text."""
        t = self.tuning
        replacements = {
            2: [('gains 10 Shield', f"gains {t['storm_shield']} Shield")],
            5: [('Each elemental has 5HP', f"Each elemental has {t['elemental_health']}HP")],
            6: [('The Frost Tomb has 5HP', f"The Frost Tomb has {t['frost_tomb_health']}HP")],
        }
        cards = []
        for card in sael_cards:
            card = dict(card)
            for old, new in replacements.get(card['id'], []):
                card['text'] = card['text'].replace(old, new)
            cards.append(card)
        return cards

    def add_biting_cold(self, n=1):
        """Gain Biting Cold counters. On heroic each one also gives Sa'el's attacks
        +1 Physical damage."""
        self.biting_cold_counters += n
        bonus = n * self.tuning['cold_physical_bonus']
        if bonus and self.map is not None:
            for sael in self.map.get_figures_by_type(FigureType.BOSS):
                sael.physical_dmg += bonus

    def get_boss_display_info(self):
        items = super().get_boss_display_info()
        if self.biting_cold_counters:
            text = f"Elemental defense rolls of {self.biting_cold_counters} or less proc Biting Cold: the hero is Slowed for 1 turn and takes 1 Elemental Damage (which can't proc Biting Cold again)."
            if self.tuning['cold_physical_bonus']:
                text += f" Sa'el's attacks deal +{self.biting_cold_counters * self.tuning['cold_physical_bonus']} Physical damage."
            items = items + [{'name': f"Biting Cold: {self.biting_cold_counters}", 'text': text}]
        return items

    def get_card_reference(self):
        t = self.tuning
        last = self.deck[-1]['name']
        cold = ("Each time a hero rolls an Elemental defense roll equal to or below her number of Biting Cold counters, "
                "they are Slowed for 1 turn and take 1 Elemental damage (which can't set it off again).")
        if t['cold_physical_bonus']:
            cold += f" Each counter also gives her attacks +{t['cold_physical_bonus']} Physical damage."
        cold += f" She starts with {t['starting_biting_cold'] or 'no'} counter{'' if t['starting_biting_cold'] == 1 else 's'}."
        count = t['num_blizzards']
        blizzard = (f"{'A blizzard circles' if count == 1 else f'{count} blizzards circle'} the board clockwise, moving one square "
                    f"before Sa'el acts and one after. Each move deals {BLIZZARD_DAMAGE} Elemental damage to heroes "
                    f"within Range {BLIZZARD_RADIUS}.")
        return [
            {'title': 'Deck', 'note': f"Shuffled, except that {last} is always at the bottom.", 'cards': self.card_list},
            {'title': 'Always in play', 'note': None, 'cards': [
                {'name': 'Biting Cold', 'text': cold}, {'name': 'Blizzard', 'text': blizzard}]},
        ]

    def get_figure_notes(self, figure):
        if figure.figure_type == FigureType.BOSS:
            return ["Each enemy turn: the blizzard moves, Frost Elementals act, Sa'el plays the card shown "
                    "on the right, and the blizzard moves again.",
                    "Unless her card changes it, her basic action is part of it: she moves toward the nearest hero and attacks."]
        if figure.name == 'Blizzard':
            return [f"Moves one square clockwise twice each enemy turn, before and after Sa'el acts. Each time, it deals "
                    f"{BLIZZARD_DAMAGE} Elemental damage to every hero within Range {BLIZZARD_RADIUS}."]
        if figure.name == 'Frost Elemental':
            return ["Acts before Sa'el each enemy turn: moves toward the nearest hero and attacks."]
        if figure.name == 'Frost Tomb':
            return [f"There's a hero trapped inside. Destroy the tomb to free them. Until then they take {FROST_TOMB_DAMAGE} "
                    f"Elemental damage at the start of every hero turn and enemy turn."]
        if figure.name == 'Incoming Ice':
            (p, e), (adj_p, adj_e) = ICE_COLLAPSE_DIRECT, ICE_COLLAPSE_ADJACENT
            return [f"Ice falls here at the start of the next enemy turn: {p} Physical + {e} Elemental damage to a hero on this "
                    f"square, {adj_p} Physical + {adj_e} Elemental to heroes next to it. Then the square is blocked. Move away!"]
        if figure.name == 'ICEFALL':
            return ["Fallen ice. Nobody can move through it."]
        if figure.get_effect('entombed'):
            return ["Trapped in a Frost Tomb: can't activate. Can be healed, but enemies can't target them."]
        return []

    def setup_blizzard_path(self):
        blizzard_tiles = []
        for x in range(2, 9):
            for y in range(2,9):
                if x in [2,8] or y in [2,8]: # only the border tiles
                    blizzard_tiles.append(Coords(x, y))
        self.special_tiles = {
            "blizzard_path": {'coords': blizzard_tiles, 'color' : "#aae9f7",
                              'tip': "The blizzard's path: it moves clockwise along these squares."}
        }
        # The same border tiles, ordered into a single clockwise loop starting
        # at the top-left corner. A blizzard's position is just an index into
        # this track, so advancing it is a step forward, and placing several
        # blizzards evenly apart is just spacing their starting indices out.
        self.blizzard_track = (
            [Coords(x, 8) for x in range(2, 9)] +       # top: left to right
            [Coords(8, y) for y in range(7, 1, -1)] +   # right: top to bottom
            [Coords(x, 2) for x in range(7, 1, -1)] +   # bottom: right to left
            [Coords(2, y) for y in range(3, 8)]         # left: bottom to top
        )

    def shuffle_deck(self):
        most_cards = [c for c in self.card_list if c["id"] != 10]
        random.shuffle(most_cards)
        self.deck = most_cards + [c for c in self.card_list if c["id"] == 10]
    
    def get_next_card(self):
        if len(self.deck) == 0:
            self.shuffle_deck()

        self.next_card = self.deck.pop(0)
    
    def get_deployment_zone(self):
        zone = []
        for x in range(0, 11):
            zone.append((x, 0))
            zone.append((x, 1))
        
        return zone

    def setup_map(self, map):
        sael = Figure(
            "Sa'el, Frozen Queen", FigureType.BOSS,
            health=self.tuning['boss_health'], physical_def=4, elemental_def=4, move=3, physical_dmg=4, elemental_dmg=0, attack_range=1,
            icon='sael', attack_color={'physical': METALLIC, 'elemental': ICE},
        )
        # sael starts in the middle
        map.add_figure(sael, Coords(5,5))
        # register the listener to track Biting Cold
        map.events.register(
            "defense_roll", 
            lambda figure, roll_data, damage_type, damage_source=None, **kwargs: sael_biting_cold_listener(figure, roll_data, damage_type, map, damage_source)
        )
        map.events.register(GameEvent.DAMAGE_RESOLVED, sael_biting_cold_damage_listener)
        if self.tuning['starting_biting_cold']:
            self.add_biting_cold(self.tuning['starting_biting_cold'])

        # Blizzards start evenly spaced around the track, beginning at blizzard_start.
        start_index = self.blizzard_track.index(Coords(*self.tuning['blizzard_start']))
        track_length = len(self.blizzard_track)
        num_blizzards = self.tuning['num_blizzards']
        spacing = track_length // num_blizzards
        for i in range(num_blizzards):
            position = self.blizzard_track[(start_index + i * spacing) % track_length]
            map.add_figure(Figure("Blizzard", FigureType.MARKER, icon='blizzard', attack_color=ICE,
                                  show_health_bar=False), position, on_occupied='displace')

    def _next_blizzard_position(self, position):
        index = self.blizzard_track.index(position)
        return self.blizzard_track[(index + 1) % len(self.blizzard_track)]

    def activate_blizzard(self, blizzard):
        print('{} is moving...'.format(blizzard.name))
        self.map.move_figure(blizzard, self._next_blizzard_position(blizzard.position))

        with combat_trace.simultaneous():
            combat_trace.record('aoe', source=blizzard, origin=blizzard.position, radius=BLIZZARD_RADIUS, physical=0,
                                elemental=BLIZZARD_DAMAGE)
            for hero in self.map.get_figures_by_type(FigureType.HERO, {TargetingContext.AOE_ABILITY_HITTABLE: True}):
                if self.map.distance_between(blizzard.position, hero.position) <= BLIZZARD_RADIUS:
                    self.map.deal_damage(blizzard, hero, physical_damage=0, elemental_damage=BLIZZARD_DAMAGE)

    def activate_blizzards(self):
        for blizzard in self.map.get_figures_by_name("Blizzard"):
            self.activate_blizzard(blizzard)

    def get_cell_highlights(self):
        highlights = super().get_cell_highlights()
        for blizzard in self.map.get_figures_by_name("Blizzard"):
            highlights.append({
                'kind': 'zone',
                'coords': self.map.get_squares_within_distance(blizzard.position, BLIZZARD_RADIUS),
                'color': 'rgba(130,210,240,0.18)',
                'tip': "Within the blizzard's reach where it is now. It moves before it hits.",
            })

            preview_pos = blizzard.position
            for opacity, tip in ((0.55, "A blizzard moves here before Sa'el acts, and hits around it."),
                                 (0.35, "A blizzard moves here after Sa'el acts, and hits around it again.")):
                preview_pos = self._next_blizzard_position(preview_pos)
                highlights.append({
                    'kind': 'icon',
                    'coords': [preview_pos],
                    'image': 'blizzard',
                    'opacity': opacity,
                    'tip': tip,
                })
        return highlights

    def activate_elementals(self):
        elementals = self.map.get_figures_by_name("Frost Elemental")
        for elemental in elementals:
            print('Activating Frost Elemental at {}'.format(elemental.position))
            basic_action(self.map, elemental)
    
    def activate_boss(self):
        print("Sa'el is activating her next card: {}".format(self.next_card['name']))
        combat_trace.record('banner', text=f"{self.name}: {self.next_card['name']}")
        with combat_trace.color(self.next_card.get('color')):  # a card may set its own animation colour
            self.next_card['function'](self.map, self.map.get_figures_by_type(FigureType.BOSS)[0])
        self.get_next_card()

    def perform_boss_turn(self):
        self.activate_blizzards()
        self.activate_elementals()
        self.activate_boss()
        self.activate_blizzards()
