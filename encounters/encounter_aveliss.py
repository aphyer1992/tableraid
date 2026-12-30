"""
Aveliss the Seducer (campaign fight 4) - PLACEHOLDER / SCAFFOLDING.

Design source: Andrew's fights.txt notes + docs/ENCOUNTER_DESIGNS.md (loosely
Grand Widow Faerlina). Numbers and behaviours marked "PLACEHOLDER" are
stand-ins so the fight runs end to end; open questions are listed in
docs/ENCOUNTER_DESIGNS.md under "Aveliss - open questions".

What is built:
  * Two Doomed Consorts (25 HP, weak melee). Damage Aveliss deals to a
    Consort skips its defense rolls (true damage).
  * Every round Aveliss resolves last round's Death Bolt, plays her card,
    makes a basic attack, then aims a new Death Bolt at a random hero. The
    bolt hits the FIRST figure on the line from her to that hero when it
    resolves (line_of_sight.py), so heroes can hide behind Consorts.
  * Enrage at the bottom of her deck: +2 basic attacks a round, and each time
    she damages a hero that hero's threat drops by 1 for the rest of the enemy
    turn. Killing a Consort ends the Enrage and reshuffles her deck with
    Enrage at the bottom again.
  * Chain of Demise (2 copies): 1 Elemental to a random hero, then jumps to the
    nearest unhit hero or Consort within 2, dealing 1 more each jump.
  * Her elemental damage animates in murky green (attack_colors.BLIGHT).
What is NOT built: the rest of her deck (3 "TBD" filler cards), heroic
mechanics, loot, art.
"""

import random

import combat_trace
from attack_colors import BLIGHT, METALLIC
from coords import Coords
from encounters.encounter_base import EncounterBase, NORMAL, HEROIC
from encounters.enemy_ai import basic_action
from figure import Figure, FigureType
from game_events import GameEvent
from game_targeting import TargetingContext
from line_of_sight import first_figure_on_line, squares_on_line

CONSORT_NAME = 'Doomed Consort'
AVELISS_NAME = 'Aveliss the Seducer'


def _is_aveliss(source):
    return isinstance(source, Figure) and bool(source.get_effect('aveliss'))


def consort_true_damage_listener(figure, roll_data, damage_source=None, **kwargs):
    """A Doomed Consort gets no defense against Aveliss: every die she rolls at it lands."""
    if figure.is_called(CONSORT_NAME) and _is_aveliss(damage_source):
        roll_data['value'] = 0  # a defense roll blocks on roll >= defense, so 0 never blocks


def chain_of_demise(encounter, aveliss):
    """1 Elemental to a random hero, then chain to the nearest not-yet-hit hero or
    Consort within 2 spaces of the last target, +1 damage each jump.
    PLACEHOLDER: ties for 'nearest' are broken at random; range uses the normal
    grid distance and ignores line of sight."""
    game_map = encounter.map
    heroes = [h for h in game_map.get_figures_by_type(FigureType.HERO, {TargetingContext.AOE_ABILITY_HITTABLE: True})
              if h.position is not None]
    if not heroes:
        return
    current = random.choice(heroes)
    hit = []
    damage = 1
    while current is not None:
        hit.append(current)
        origin = current.position
        game_map.deal_damage(aveliss, current, physical_damage=0, elemental_damage=damage)
        if origin is None:
            break
        candidates = [f for f in game_map.figures
                      if f not in hit and f.position is not None
                      and (f.figure_type == FigureType.HERO or f.name == CONSORT_NAME)
                      and game_map.distance_between(origin, f.position) <= encounter.tuning['chain_range']]
        if not candidates:
            break
        nearest = min(game_map.distance_between(origin, f.position) for f in candidates)
        current = random.choice([f for f in candidates if game_map.distance_between(origin, f.position) == nearest])
        damage += 1


def enrage(encounter, aveliss):
    encounter.enraged = True
    print(f"{aveliss.name} Enrages!")


def placeholder_card(encounter, aveliss):
    pass


aveliss_cards = [
    {'id': 1, 'name': 'Chain of Demise', 'function': chain_of_demise, 'color': BLIGHT,
     'text': "1 Elemental damage to a random hero. It then chains to the nearest hero or Doomed Consort "
             "within 2 spaces that it hasn't hit yet, dealing 1 more damage each jump."},
    {'id': 2, 'name': 'Chain of Demise', 'function': chain_of_demise, 'color': BLIGHT,
     'text': "1 Elemental damage to a random hero. It then chains to the nearest hero or Doomed Consort "
             "within 2 spaces that it hasn't hit yet, dealing 1 more damage each jump."},
    {'id': 3, 'name': 'TBD card', 'function': placeholder_card,
     'text': 'Placeholder: no extra effect yet (deck not designed).'},
    {'id': 4, 'name': 'TBD card', 'function': placeholder_card,
     'text': 'Placeholder: no extra effect yet (deck not designed).'},
    {'id': 5, 'name': 'TBD card', 'function': placeholder_card,
     'text': 'Placeholder: no extra effect yet (deck not designed).'},
]

enrage_card = {
    'id': 99, 'name': 'Enrage', 'function': enrage,
    'text': "Aveliss Enrages: every round she makes 2 extra basic attacks, and each time she damages a hero "
            "their threat drops by 1 for the rest of the enemy turn. Killing a Doomed Consort ends the Enrage.",
}


class EncounterAveliss(EncounterBase):
    MODES = (NORMAL, HEROIC)
    # Not finished: playable from single-encounter mode, but the campaign treats
    # it as not built yet (api/campaign_session.fight_is_built).
    PLACEHOLDER = True
    # All PLACEHOLDER numbers. Heroic = +50% HP, nothing else yet.
    TUNING = {
        NORMAL: {'boss_health': 100, 'consort_health': 25, 'death_bolt_damage': 3,
                 'enrage_extra_attacks': 2, 'chain_range': 2},
        HEROIC: {'boss_health': 150, 'consort_health': 37, 'death_bolt_damage': 3,
                 'enrage_extra_attacks': 2, 'chain_range': 2},
    }

    def __init__(self, mode=NORMAL):
        super().__init__(mode)
        self.name = "Aveliss the Seducer"
        self.enraged = False
        self.enrages_broken = 0
        self.death_bolt_target = None  # hero Figure the bolt flies toward when it resolves
        self.shuffle_deck()
        self.get_next_card()

    # ------------------------------------------------------------------ deck

    def shuffle_deck(self):
        cards = list(aveliss_cards)
        random.shuffle(cards)
        self.deck = cards + [enrage_card]

    def get_next_card(self):
        if not self.deck:
            self.shuffle_deck()
        self.next_card = self.deck.pop(0)

    def get_card_reference(self):
        cards = []
        for card in aveliss_cards:  # copies of a card are listed once
            if card['name'] not in [c['name'] for c in cards]:
                copies = sum(c['name'] == card['name'] for c in aveliss_cards)
                cards.append({**card, 'copies': copies})
        return [{'title': 'Deck', 'cards': cards + [enrage_card],
                 'note': f"Shuffled, except that {enrage_card['name']} is always at the bottom."}]

    # ------------------------------------------------------------------ setup

    def get_deployment_zone(self):
        return [(x, y) for x in range(0, 11) for y in range(0, 2)]

    def setup_map(self, map):
        aveliss = Figure(AVELISS_NAME, FigureType.BOSS, health=self.tuning['boss_health'],
                         physical_def=4, elemental_def=4, move=2, physical_dmg=3, elemental_dmg=0,
                         attack_range=1,  # PLACEHOLDER stats
                         attack_color={'physical': METALLIC, 'elemental': BLIGHT}, icon='aveliss')
        aveliss.add_effect('aveliss', True)
        map.add_figure(aveliss, Coords(5, 8))
        for pos in (Coords(3, 7), Coords(7, 7)):
            consort = Figure(CONSORT_NAME, FigureType.MINION, health=self.tuning['consort_health'],
                             physical_def=5, elemental_def=5, move=1, physical_dmg=2, elemental_dmg=0,
                             attack_range=1, icon='consort')  # PLACEHOLDER stats ("1-2 physical")
            consort.add_effect('prefix', 'DC')
            map.add_figure(consort, pos)
        map.events.register(GameEvent.DEFENSE_ROLL, consort_true_damage_listener)
        map.events.register(GameEvent.DAMAGE_TAKEN, self._enraged_threat_listener)
        map.events.register(GameEvent.BOSS_TURN_END, self._restore_threat)
        map.events.register(GameEvent.FIGURE_DEATH, self._consort_death_listener)

    def boss(self):
        bosses = self.map.get_figures_by_type(FigureType.BOSS)
        return bosses[0] if bosses else None

    # ------------------------------------------------------------------ enrage

    def _enraged_threat_listener(self, figure, damage_taken, damage_source=None, **kwargs):
        if not (self.enraged and _is_aveliss(damage_source) and figure.figure_type == FigureType.HERO):
            return
        if damage_taken['physical_damage_taken'] + damage_taken['elemental_damage_taken'] <= 0:
            return
        # Tracked as a delta (not modify_stat_temporarily, which restores absolute
        # values and so mis-stacks with a Taunt that reverts on a different event).
        figure.targeting_parameters[TargetingContext.TARGETING_PRIORITY] -= 1
        figure.add_effect('aveliss_threat_drop', figure.get_effect('aveliss_threat_drop', 0) + 1, overwrite=True)
        print(f"{figure.name}'s threat drops (Aveliss is Enraged)")

    def _restore_threat(self, **kwargs):
        for hero in self.map.get_figures_by_type(FigureType.HERO):
            drop = hero.get_effect('aveliss_threat_drop', 0)
            if drop:
                hero.targeting_parameters[TargetingContext.TARGETING_PRIORITY] += drop
                hero.add_effect('aveliss_threat_drop', None, overwrite=True)

    def _consort_death_listener(self, figure, **kwargs):
        if not figure.is_called(CONSORT_NAME):
            return
        if self.enraged:
            self.enraged = False
            self.enrages_broken += 1
            combat_trace.record('banner', text="Aveliss's Enrage is broken!")
            # PLACEHOLDER: the deck starts over with Enrage at the bottom again.
            self.shuffle_deck()
            self.get_next_card()

    # ------------------------------------------------------------------ Death Bolt

    def death_bolt_hit(self):
        """The figure the pending Death Bolt would hit right now, or None."""
        aveliss = self.boss()
        target = self.death_bolt_target
        if aveliss is None or target is None or target.position is None or aveliss.position is None:
            return None
        return first_figure_on_line(self.map, aveliss.position, target.position, ignore=(aveliss,))

    def resolve_death_bolt(self):
        aveliss = self.boss()
        victim = self.death_bolt_hit()
        self.death_bolt_target = None
        if victim is None:
            return
        combat_trace.record('banner', text=f"Death Bolt hits {victim.name}")
        with combat_trace.color(BLIGHT):
            combat_trace.record('line', source=aveliss, to=victim.position, physical=0,
                                elemental=self.tuning['death_bolt_damage'])
            self.map.deal_damage(aveliss, victim, physical_damage=0, elemental_damage=self.tuning['death_bolt_damage'])

    def aim_death_bolt(self):
        heroes = [h for h in self.map.get_figures_by_type(FigureType.HERO, {TargetingContext.ENEMY_TARGETABLE: True})
                  if h.position is not None]
        self.death_bolt_target = random.choice(heroes) if heroes else None

    # ------------------------------------------------------------------ turn

    def perform_boss_turn(self):
        # PLACEHOLDER order: bolt lands, Consorts act, card, basic attack(s), aim the next bolt.
        aveliss = self.boss()
        if aveliss is None:
            return
        self.resolve_death_bolt()
        for consort in list(self.map.get_figures_by_name(CONSORT_NAME)):
            if consort in self.map.figures:
                basic_action(self.map, consort)
        card = self.next_card
        combat_trace.record('banner', text=f"{self.name}: {card['name']}")
        with combat_trace.color(card.get('color')):
            card['function'](self, aveliss)
        if self.next_card is card:  # (a Consort dying mid-card reshuffles and draws already)
            self.get_next_card()
        attacks = 1 + (self.tuning['enrage_extra_attacks'] if self.enraged else 0)
        for _ in range(attacks):
            if aveliss not in self.map.figures:
                break
            basic_action(self.map, aveliss)
        self.aim_death_bolt()

    # ------------------------------------------------------------------ display

    def get_figure_notes(self, figure):
        if figure.figure_type == FigureType.BOSS:
            attacks = 1 + (self.tuning['enrage_extra_attacks'] if self.enraged else 0)
            return [f"Each enemy turn: her Death Bolt lands, the Consorts act, she plays the card shown on the right, moves "
                    f"toward the nearest hero and attacks{f' {attacks} times' if attacks > 1 else ''}, then aims another Death Bolt."]
        if figure.is_called(CONSORT_NAME):
            return ["Moves toward the nearest hero and attacks. Aveliss's own damage to it ignores its defenses, and it can "
                    "block her Death Bolt.", "Killing one ends her Enrage."]
        return []

    def get_boss_display_info(self):
        items = super().get_boss_display_info()
        target = self.death_bolt_target
        if target is not None and target.position is not None:
            hit = self.death_bolt_hit()
            items.append({'name': 'Death Bolt', 'text': (
                f"Aimed at {target.name}. Next enemy turn it deals {self.tuning['death_bolt_damage']} Elemental "
                f"to the first figure in the way" + (f" (right now: {hit.name})." if hit else "."))})
        if self.enraged:
            items.append({'name': 'ENRAGED', 'text': enrage_card['text']})
        items.append({'name': 'Doomed Consorts', 'text': (
            f"{len(self.map.get_figures_by_name(CONSORT_NAME)) if self.map else 2} left. Aveliss's damage to a "
            f"Consort ignores its defense. Enrages broken: {self.enrages_broken}.")})
        return items

    def get_cell_highlights(self):
        highlights = super().get_cell_highlights()
        aveliss = self.boss() if self.map else None
        target = self.death_bolt_target
        if aveliss is not None and target is not None and target.position is not None and aveliss.position is not None:
            line = squares_on_line(aveliss.position, target.position)
            hit = self.death_bolt_hit()
            if hit is not None and hit.position in line:
                line = line[:line.index(hit.position) + 1]  # the bolt stops at whatever it hits
            highlights.append({'kind': 'zone', 'coords': line, 'color': 'rgba(91,107,31,0.45)',
                               'tip': "Death Bolt's path: it hits the first figure in the way next enemy turn."})
        return highlights
