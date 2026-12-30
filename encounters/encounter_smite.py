"""
Mr. Smite: the tutorial fight (Andrew's design). 9x9 board, 4 heroes, not in the campaign.

He fights with one weapon at a time (WEAPONS), and each enemy turn walks to the nearest
hero and hits them with it. Every 4th round he War Stomps instead: Physical damage to all
heroes, 1 more each time, then he switches to the next weapon. So Twin Swords cover rounds
1-3, Firebombs 5-7, Colossal Hammer 9-11, then Twin Swords again from 13.

Decided here because the design leaves it open:
  * The Firebomb is thrown at a random hero, even if he couldn't reach anyone to attack.
    It lands at the start of the next enemy turn, whatever weapon he holds by then.
  * Fire stays for the rest of the fight, and burns Mr. Smite too.
"""

import random

import combat_trace
from attack_colors import FIRE
from combat_helpers import aoe_attack_all_heroes
from coords import Coords
from encounters.encounter_base import EncounterBase, NORMAL
from encounters.enemy_ai import chebyshev, choose_target_hero, make_enemy_move
from figure import Figure, FigureType
from game_events import GameEvent
from game_targeting import TargetingContext

FIREBOMB_NAME = 'Incoming Firebomb'
FIRE_NAME = 'Fire'

SWORDS, FIREBOMBS, HAMMER = 'swords', 'firebombs', 'hammer'
WEAPONS = (SWORDS, FIREBOMBS, HAMMER)  # the order he uses them in


class EncounterSmite(EncounterBase):
    TUTORIAL = True
    PARTY_SIZE = 4
    SUGGESTED_PARTY = ('Warrior', 'Rogue', 'Mage', 'Priest')
    # *_damage: Physical damage of an attack with that weapon.
    # bomb_direct / bomb_splash: Elemental damage on / next to the marked square.
    # fire_damage: Elemental damage for moving onto Fire, and again for ending the turn on it.
    TUNING = {
        NORMAL: {'boss_health': 60, 'move': 3, 'swords_damage': 4, 'firebombs_damage': 1, 'hammer_damage': 10,
                 'hammer_move': 1, 'bomb_direct': 4, 'bomb_splash': 1, 'fire_damage': 1, 'stomp_every': 4},
    }

    def __init__(self, mode=NORMAL):
        super().__init__(mode)
        self.name = "Mr. Smite"
        self.weapon = WEAPONS[0]
        self.stomps = 0  # War Stomps used so far
        t = self.tuning
        self.weapon_cards = {
            SWORDS: {'name': 'Twin Swords', 'text': (
                f"Mr. Smite moves toward the nearest hero and attacks for {t['swords_damage']} Physical damage.")},
            FIREBOMBS: {'name': 'Firebombs', 'text': (
                f"Mr. Smite moves toward the nearest hero and attacks for {t['firebombs_damage']} Physical damage. He "
                f"also marks a random hero's square. Next enemy turn a bomb lands there: {t['bomb_direct']} Elemental "
                f"damage to a hero on the square, {t['bomb_splash']} to each hero next to it, and it leaves Fire on all of those squares.")},
            HAMMER: {'name': 'Colossal Hammer', 'text': (
                f"Mr. Smite moves toward the nearest hero and attacks for {t['hammer_damage']} Physical damage. The "
                f"hammer is heavy: he can only move {t['hammer_move']}.")},
        }
        self.stomp_card = {'name': 'War Stomp', 'text': (
            "Instead of moving and attacking, Mr. Smite deals Physical damage to all heroes: 1 the first time, "
            "and 1 more each time after that. Then he switches to his next weapon.")}
        self.fire_text = (f"Any figure, Mr. Smite included, takes {t['fire_damage']} Elemental damage when it moves "
                          f"onto Fire, and again if it ends its turn there. Fire lasts for the rest of the fight.")

    # ------------------------------------------------------------------ setup

    def get_map_dimensions(self):
        return (9, 9)

    def get_deployment_zone(self):
        return [(x, y) for x in range(9) for y in range(2)]

    def setup_map(self, map):
        t = self.tuning
        smite = Figure("Mr. Smite", FigureType.BOSS, health=t['boss_health'], physical_def=4, elemental_def=4,
                       move=t['move'], physical_dmg=t[f'{self.weapon}_damage'], attack_range=1,
                       icon='smite')
        map.add_figure(smite, Coords(4, 6))
        map.events.register(GameEvent.GET_MOVE, self._hammer_move_listener)
        map.events.register(GameEvent.END_FIGURE_ACTION, self._end_turn_in_fire_listener)

    def boss(self):
        bosses = self.map.get_figures_by_type(FigureType.BOSS)
        return bosses[0] if bosses else None

    # ------------------------------------------------------------------ weapons

    def _hammer_move_listener(self, figure, move_data):
        if self.weapon == HAMMER and figure.figure_type == FigureType.BOSS:
            move_data['value'] = min(move_data['value'], self.tuning['hammer_move'])

    def next_weapon(self):
        return WEAPONS[(WEAPONS.index(self.weapon) + 1) % len(WEAPONS)]

    def rounds_until_stomp(self):
        """0 if this round's enemy turn is a War Stomp."""
        return -self.map.current_round % self.tuning['stomp_every']

    @property
    def next_card(self):
        """What he does next enemy turn, for the boss panel."""
        if self.map is not None and self.rounds_until_stomp() == 0:
            return self.stomp_card
        return self.weapon_cards[self.weapon]

    # ------------------------------------------------------------------ fire

    def fire_at(self, coords):
        """The Fire on a square, or None."""
        return next((f for f in self.map.get_square_contents(coords) if f.is_called(FIRE_NAME)), None)

    def _burn(self, figure, fires):
        """Damage from the Fires in `fires` (a list, one entry per time it burns; None = no fire)."""
        fires = [f for f in fires if f is not None]
        if fires:
            with combat_trace.color(FIRE):
                self.map.deal_damage(fires[0], figure, 0, len(fires) * self.tuning['fire_damage'])

    def _end_turn_in_fire_listener(self, figure):
        if figure.position is not None:
            self._burn(figure, [self.fire_at(figure.position)])

    # ------------------------------------------------------------------ firebombs

    def throw_firebomb(self):
        heroes = self.map.get_figures_by_type(FigureType.HERO, {TargetingContext.ENEMY_TARGETABLE: True})
        if heroes:
            marker = Figure(FIREBOMB_NAME, FigureType.MARKER, cell_color='#ff8c1a', icon='fireball_marker')
            self.map.add_figure(marker, random.choice(heroes).position, on_occupied='colocate')

    def land_firebombs(self):
        t = self.tuning
        for marker in self.map.get_figures_by_name(FIREBOMB_NAME):
            origin = marker.position
            self.map.remove_figure(marker)
            combat_trace.record('banner', text='The Firebomb lands!')
            with combat_trace.color(FIRE), combat_trace.simultaneous():
                combat_trace.record('aoe', source=self.boss(), origin=origin, radius=1,
                                    physical=0, elemental=t['bomb_direct'])
                for hero in self.map.get_figures_by_type(FigureType.HERO):
                    distance = self.map.distance_between(origin, hero.position)
                    if distance <= 1:
                        self.map.deal_damage(self.boss(), hero, 0, t['bomb_direct'] if distance == 0 else t['bomb_splash'])
            for square in self.map.get_squares_within_distance(origin, 1):  # everywhere the bomb hit
                if self.fire_at(square) is None:
                    fire = Figure(FIRE_NAME, FigureType.MARKER, cell_color='#ff4500', hazard_damage=t['fire_damage'],
                                  icon='burning')
                    self.map.add_figure(fire, square, on_occupied='colocate')

    # ------------------------------------------------------------------ turn

    def perform_boss_turn(self):
        self.land_firebombs()
        smite = self.boss()
        combat_trace.record('banner', text=f"{self.name}: {self.next_card['name']}")
        if self.rounds_until_stomp() == 0:
            self.war_stomp(smite)
        else:
            self.regular_action(smite)

    def regular_action(self, smite):
        target = choose_target_hero(self.map, smite)
        if target is not None:
            path = make_enemy_move(self.map, enemy=smite, player=target)
            self._burn(smite, [self.fire_at(square) for square in path])
            if smite not in self.map.figures:
                return  # the Fire on the way killed him
            if chebyshev(smite.position, target.position) <= smite.attack_range:
                self.map.deal_damage(smite, target, smite.physical_dmg, 0)
        if self.weapon == FIREBOMBS:
            self.throw_firebomb()

    def war_stomp(self, smite):
        self.stomps += 1
        aoe_attack_all_heroes(smite, self.map, physical_damage=self.stomps)
        self.weapon = self.next_weapon()
        smite.physical_dmg = self.tuning[f'{self.weapon}_damage']
        combat_trace.record('banner', text=f"{self.name} picks up: {self.weapon_cards[self.weapon]['name']}")

    # ------------------------------------------------------------------ display

    def get_card_reference(self):
        return [
            {'title': 'Weapons', 'cards': [self.weapon_cards[w] for w in WEAPONS],
             'note': 'He uses one at a time, in this order, then starts over. He switches after each War Stomp.'},
            {'title': f"Every {self.tuning['stomp_every']} rounds", 'note': None, 'cards': [self.stomp_card]},
            {'title': 'Always in play', 'note': None, 'cards': [{'name': FIRE_NAME, 'text': self.fire_text}]},
        ]

    def get_boss_display_info(self):
        rounds = self.rounds_until_stomp()
        when = 'This War Stomp' if rounds == 0 else f"War Stomp in {rounds} round{'' if rounds == 1 else 's'}"
        items = super().get_boss_display_info() + [{'name': when, 'text': (
            f"Deals {self.stomps + 1} Physical damage to all heroes. Then he switches from "
            f"{self.weapon_cards[self.weapon]['name']} to {self.weapon_cards[self.next_weapon()]['name']}.")}]
        if self.map.get_figures_by_name(FIRE_NAME):
            items.append({'name': FIRE_NAME, 'text': self.fire_text})
        return items

    def get_figure_notes(self, figure):
        t = self.tuning
        if figure.figure_type == FigureType.BOSS:
            return [f"Holding: {self.weapon_cards[self.weapon]['name']}.",
                    f"Each enemy turn he moves toward the nearest hero and attacks. Every {t['stomp_every']} rounds he "
                    "War Stomps instead, then switches weapon."]
        if figure.is_called(FIREBOMB_NAME):
            return [f"Lands next enemy turn: {t['bomb_direct']} Elemental damage to a hero on this square, "
                    f"{t['bomb_splash']} to heroes next to it, and leaves Fire on all of those squares."]
        if figure.is_called(FIRE_NAME):
            return [self.fire_text]
        return []
