import combat_trace
from encounters.encounter_base import EncounterBase, NORMAL, HEROIC, DUO
from figure import Figure, FigureType
from coords import Coords
from encounters.enemy_ai import basic_action
from game_events import GameEvent
from encounters.card_effects_como import (
    como_aim_meteor,
    como_call,
    como_flames_of_the_pit,
    como_meteor_shower,
    como_visage,
    como_rite,
    como_form_champion,
    como_form_inferno,
    como_form_swap,
    como_hellfire_listener,
    add_lava,
)

como_basic_cards = [
    {   
        "id" : 1,
        "name": "Call of the Legion",
        "text" : "When the meteor Comorragh summons this round lands, it spawns a Doomguard at its location.  A Doomguard has 6HP, Move 1, Attack 2 Physical.",
        "function" : como_call,
    },
    {
        "id" : 2,
        "name": "Flames of the Pit",
        "text" : "Each hero takes 1 Elemental damage for every lava tile within 1 space of them.",
        "function" : como_flames_of_the_pit,
    }
]

como_special_cards = [
    {
        "id" : 101,
        "name": "Meteor Shower",
        "text" : "Comorragh summons 2 additional Meteors this turn",
        "function" : como_meteor_shower,
    },
    {
        "id" : 102,
        "name": "Visage of Terror",
        "text" : "All heroes must move 3 spaces away from Comorragh.  Any hero unable to move the full distance loses 1 health per unspent move.",
        "function" : como_visage,
    },
    {
        "id" : 103,
        "name": "Rite of Flame",
        "text" : "Comorragh moves to the lava tile furthest from any hero and gains 10 Shield Counters.  While the shield holds, at the start of each of his turns Comorragh heals 1 HP per 2 Shield Counters.",
        "function" : como_rite,
    }
]

como_forms = [
    {
        'id' : 1,
        'name' : 'Form of the Champion',
        'text': 'While in the Form of the Champion, Comorragh gains +1 Physical Defense but -1 Elemental Defense.  His attacks deal 5 Physical damage and also hit any target within Range 3 in a straight line behind his target.',
        'function': como_form_champion,
    },
    {
        'id' : 2,
        'name' : 'Form of the Inferno',
        'text': 'While in the Form of the Inferno, Comorragh gains +1 Elemental Defense but -1 Physical Defense.  His attacks deal 2 Physical and 2 Elemental damage and also deal 1 Elemental damage to all other heroes within Range 1 of his target.',
        'function': como_form_inferno,
    }
]

class EncounterComo(EncounterBase):
    MODES = (NORMAL, HEROIC)
    DUO_MODES = (DUO,)
    DUO_PARTY_SIZE = 5
    # Heroic: 50% more HP (Comorragh, Doomguards, Rite of Flame shield), harder
    # form attacks, Hellfire explosions at 6 Burning, and one extra meteor a round.
    #   lava_heal: HP that Comorragh and his minions regain each turn they end in lava.
    #   hellfire_explosion_burning: a Hellfire proc that leaves a hero on this much
    #     Burning or more makes them explode (None = never), for hellfire_explosion_damage Elemental to them
    #     and every adjacent hero.
    #   champion_attacks: how many times he attacks in Form of the Champion (see como_form_champion_attack)
    #   inferno_splash: Elemental damage to heroes 1, 2... squares from an Inferno attack's target.
    #   shower_meteors: how many meteors Meteor Shower adds to the round's usual ones.
    #   doomguard_per_meteor: whether Call of the Legion puts a Doomguard in every meteor, or just the first to land.
    COMMON = {'shower_meteors': 2, 'doomguard_per_meteor': False, 'board_size': 11, 'boss_size': 1, 'boss_start': (5, 5), 'boss_icon': 'como',
              'champion_attacks': 1, 'inferno_splash': (1,), 'hellfire_explodes_if_burning': False,
              'initial_lava': ((1, 5), (9, 5), (5, 1), (5, 9), (2, 2), (8, 2), (2, 8), (8, 8))}
    TUNING = {
        NORMAL: {**COMMON, 'boss_health': 120, 'doomguard_health': 6, 'rite_shield': 10, 'lava_heal': 1,
                 'champion_physical': 5, 'inferno_physical': 2, 'inferno_elemental': 2,
                 'meteors_per_round': 1,
                 'hellfire_explosion_burning': None, 'hellfire_explosion_damage': 0},
        HEROIC: {**COMMON, 'boss_health': 180, 'doomguard_health': 9, 'rite_shield': 15, 'lava_heal': 1,
                 'champion_physical': 7, 'inferno_physical': 3, 'inferno_elemental': 3,
                 'meteors_per_round': 2,
                 'hellfire_explosion_burning': 6, 'hellfire_explosion_damage': 6},
        # Two players, 10 heroes: a slightly bigger arena without lava, and a 2x2 Comorragh.
        #   hellfire_explodes_if_burning: a Hellfire proc on a hero who is already Burning makes
        #     them explode, for hellfire_explosion_damage Elemental to every hero on the board.
        DUO: {**COMMON, 'boss_health': 240, 'doomguard_health': 6, 'doomguard_per_meteor': True, 'rite_shield': 20, 'lava_heal': 1,
              'champion_physical': 3, 'inferno_physical': 3, 'inferno_elemental': 3,
              'meteors_per_round': 2,
              'hellfire_explosion_burning': None, 'hellfire_explosion_damage': 1,
              'shower_meteors': 3, 'board_size': 12, 'boss_size': 2, 'boss_icon': 'como_large',
              'champion_attacks': 3, 'inferno_splash': (2, 1), 'hellfire_explodes_if_burning': True,
              'initial_lava': ()},
    }

    def __init__(self, mode=NORMAL):
        super().__init__(mode)
        self.name = "Comorragh"
        self.current_form = None  # Can be 'champion' or 'inferno'
        self.spawn_doomguard_on_meteor = False  # Set by Call of the Legion
        self.cards_since_form_swap = 0  # Track cards to swap form every 3
        self.visage_flee_queue = None  # heroes still to flee from Visage of Terror
        self.visage_meteor_deferred = False  # meteor aim waits for Visage fleeing to finish
        self.hellfire_suppressed = False  # set while Hellfire explosions resolve
        self.basic_cards, self.special_cards, self.forms = self._cards_for_mode()
        self.initial_lava_coords = [Coords(x, y) for x, y in self.tuning['initial_lava']]
        self.build_deck()
        self.get_next_card()
    
    def _cards_for_mode(self):
        """Card and form lists with this mode's numbers in their text."""
        t = self.tuning
        replacements = {
            ('card', 1): [('A Doomguard has 6HP', f"A Doomguard has {t['doomguard_health']}HP")],
            ('card', 101): [('summons 2 additional', f"summons {t['shower_meteors']} additional")],
            ('card', 103): [('gains 10 Shield Counters', f"gains {t['rite_shield']} Shield Counters")],
            ('form', 1): [('deal 5 Physical damage', f"deal {t['champion_physical']} Physical damage")],
            ('form', 2): [('deal 2 Physical and 2 Elemental damage',
                           f"deal {t['inferno_physical']} Physical and {t['inferno_elemental']} Elemental damage")],
        }

        if self.mode == DUO:
            near, far = t['inferno_splash']
            replacements['card', 1].append(('When the meteor Comorragh summons this round lands, it spawns a Doomguard at its location.',
                                            'Each meteor that lands next enemy turn spawns a Doomguard at its location.'))
            replacements['form', 1] = [(
                'His attacks deal 5 Physical damage and also hit any target within Range 3 in a straight line behind his target.',
                f"He attacks {t['champion_attacks']} times in a row.  Each attack deals {t['champion_physical']} Physical damage and also hits any "
                "target within Range 3 in a straight line behind his target.  Each time he targets a hero, their targeting "
                "priority is 1 lower for the rest of the turn.")]
            replacements['form', 2].append((
                'deal 1 Elemental damage to all other heroes within Range 1 of his target',
                f'deal {near} Elemental damage to other heroes 1 square from his target and {far} to those 2 squares away'))

        def adjust(kind, entries):
            out = []
            for entry in entries:
                entry = dict(entry)
                for old, new in replacements.get((kind, entry['id']), []):
                    assert old in entry['text'], f"{entry['name']}: {old!r}"
                    entry['text'] = entry['text'].replace(old, new)
                out.append(entry)
            return out
        return adjust('card', como_basic_cards), adjust('card', como_special_cards), adjust('form', como_forms)

    def build_deck(self):
        self.deck = []
        for s in self.special_cards:
            for c in self.basic_cards:
                self.deck.append(c)
            self.deck.append(s)

    def get_next_card(self):
        if len(self.deck) == 0:
            self.build_deck()

        self.next_card = self.deck.pop(0)

    def get_card_reference(self):
        basics = ' then '.join(c['name'] for c in self.basic_cards)
        rules = self._meteor_and_hellfire_info()
        return [
            {'title': 'Cards that keep coming back', 'cards': self.basic_cards,
             'note': f"His deck isn't shuffled: it's always {basics}, then the next special card."},
            {'title': 'Special cards', 'cards': self.special_cards,
             'note': 'They come in this order, then start over. He changes form after each one.'},
            {'title': 'Forms', 'cards': self.forms, 'note': f"He starts in {self.forms[0]['name']}."},
            {'title': 'Always in play', 'note': None, 'cards': rules},
        ]

    def get_map_dimensions(self):
        return self.tuning['board_size'], self.tuning['board_size']

    def get_deployment_zone(self):
        zone = []
        for x in range(0, self.tuning['board_size']):
            zone.append((x, 0))
            zone.append((x, 1))
        
        return zone

    def setup_map(self, map):
        como = Figure(
            "Comorragh, Hellfire Sentinel", FigureType.BOSS,
            health=self.tuning['boss_health'], physical_def=4, elemental_def=4, move=3, physical_dmg=4, elemental_dmg=0, attack_range=1,
            icon=self.tuning['boss_icon'], size=self.tuning['boss_size']
        )
        # como starts in the middle
        map.add_figure(como, Coords(*self.tuning['boss_start']))

        # Create actual LAVA figures at the initial lava tile locations
        for lava_coord in self.initial_lava_coords:
            add_lava(map, lava_coord)
        
        # Start in champion form
        self.current_form = 'champion'
        como.physical_def -= 1  # +1 Physical Defense bonus
        como.elemental_def += 1  # -1 Elemental Defense penalty
        print(f"Comorragh begins in Form of the Champion! Physical Def: {como.physical_def}, Elemental Def: {como.elemental_def}")
        
        # Set up Hellfire passive effect
        map.events.register(GameEvent.DAMAGE_TAKEN, como_hellfire_listener)
        # Heroes still standing on lava when their turn ends get burned
        map.events.register(GameEvent.HERO_TURN_END, self.lava_end_of_hero_turn)
    

    def activate_doomguards(self):
        doomguards = self.map.get_figures_by_name("Doomguard")
        for doomguard in doomguards:
            print('Activating Doomguard at {}'.format(doomguard.position))
            basic_action(self.map, doomguard)

    def activate_boss(self):
        print("Comorragh is activating his next card: {}".format(self.next_card['name']))
        combat_trace.record('banner', text=f"{self.name}: {self.next_card['name']}")
        with combat_trace.color(self.next_card.get('color')):  # a card may set its own animation colour
            self.next_card['function'](self.map)
        self.get_next_card()
        
        # Swap forms every 3 cards (after each special card)
        self.cards_since_form_swap += 1
        if self.cards_since_form_swap >= 3:
            self.cards_since_form_swap = 0
            como_form_swap(self.map)

    def get_boss_display_info(self):
        items = super().get_boss_display_info()
        if self.current_form == 'champion':
            form_info = self.forms[0]
        elif self.current_form == 'inferno':
            form_info = self.forms[1]
        else:
            form_info = None
        if form_info:
            items = items + [{'name': f"Current Form: {form_info['name']}", 'text': form_info['text']}]
        return items + self._meteor_and_hellfire_info()

    def _meteor_and_hellfire_info(self):
        """The rules that apply all fight, as display items."""
        from encounters.card_effects_como import METEOR_TEXT, LAVA_TEXT, HELLFIRE_THRESHOLD, HELLFIRE_BURN
        hellfire = (f"A hero hit by {HELLFIRE_THRESHOLD}+ Elemental damage at once gains Burn {HELLFIRE_BURN}, "
                    f"even if they block it all.")
        items = [{'name': 'Meteors', 'text': METEOR_TEXT}, {'name': 'Lava', 'text': LAVA_TEXT}]
        if self.tuning['hellfire_explodes_if_burning']:
            items = items + [{'name': 'Hellfire (Two Players)', 'text': (
                f"{hellfire} If they were already Burning, they also explode for "
                f"{self.tuning['hellfire_explosion_damage']} Elemental damage to all heroes. "
                f"{self.tuning['meteors_per_round']} meteors fall each round.")}]
        elif self.tuning['hellfire_explosion_burning']:
            items = items + [{'name': 'Hellfire (Heroic)', 'text': (
                f"{hellfire} Any Hellfire proc that leaves a hero on "
                f"{self.tuning['hellfire_explosion_burning']}+ Burning makes them explode for "
                f"{self.tuning['hellfire_explosion_damage']} Elemental damage to themself and every adjacent "
                f"hero (this doesn't proc Hellfire). {self.tuning['meteors_per_round']} meteors fall each round.")}]
        else:
            items = items + [{'name': 'Hellfire', 'text': hellfire}]
        return items

    def get_figure_attack(self, figure):
        # His attack comes from his form, not his own damage stats
        if figure.figure_type == FigureType.BOSS:
            t = self.tuning
            if self.current_form == 'champion':
                return {'physical': t['champion_physical'], 'elemental': 0, 'range': figure.attack_range,
                        'note': 'Also hits heroes in a line behind the target.' if t['champion_attacks'] == 1 else
                                f"{t['champion_attacks']} attacks. Each also hits heroes in a line behind its target."}
            if self.current_form == 'inferno':
                return {'physical': t['inferno_physical'], 'elemental': t['inferno_elemental'],
                        'range': figure.attack_range, 'note': 'Also burns heroes next to the target.' if len(t['inferno_splash']) == 1 else
                                f"Also burns heroes within {len(t['inferno_splash'])} squares of the target."}
        return super().get_figure_attack(figure)

    def get_figure_notes(self, figure):
        from encounters.card_effects_como import METEOR_TEXT, LAVA_TEXT
        lava_heal = f"Ending the enemy turn on lava heals {self.tuning['lava_heal']} HP."
        if figure.figure_type == FigureType.BOSS:
            swap_in = 3 - self.cards_since_form_swap
            return ["Each enemy turn: Doomguards act, meteors land, Comorragh moves toward the nearest hero and attacks, "
                    "his card (shown on the right) takes effect, and he aims "
                    f"{self.tuning['meteors_per_round']} more at random heroes.",
                    f"He changes form after {swap_in} more card{'' if swap_in == 1 else 's'}, which changes his attack and defenses.",
                    lava_heal]
        if figure.is_called('Doomguard'):
            return ["Acts first each enemy turn: moves toward the nearest hero and attacks.", lava_heal]
        if figure.is_called('LAVA'):
            return [LAVA_TEXT, f"Comorragh and his Doomguards heal {self.tuning['lava_heal']} HP when they end the enemy turn on lava."]
        if figure.is_called('Incoming Meteor'):
            notes = ["Lands next enemy turn. " + METEOR_TEXT]
            if self.spawn_doomguard_on_meteor:
                notes.append("It also brings a Doomguard." if self.tuning['doomguard_per_meteor']
                             else "The first meteor to land also brings a Doomguard.")
            return notes
        return []

    def resolve_hellfire_explosions(self):
        """Heroic: set off every hero that Hellfire pushed to the explosion threshold
        (marked by como_hellfire_listener during the hit), now that the hit is over.
        Two players: every hero it hit while Burning, once per proc, and the blast reaches everyone."""
        damage = self.tuning['hellfire_explosion_damage']
        bosses = self.map.get_figures_by_type(FigureType.BOSS)
        source = bosses[0] if bosses else None
        radius = None if self.tuning['hellfire_explodes_if_burning'] else 1  # None: the whole board
        while True:
            exploding = [h for h in self.map.get_figures_by_type(FigureType.HERO) if h.position is not None
                         for _ in range(h.get_effect('hellfire_explosion_pending', 0))]
            for hero in self.map.get_figures_by_type(FigureType.HERO):
                hero.add_effect('hellfire_explosion_pending', None, overwrite=True)
            if not exploding:
                return
            self.hellfire_suppressed = True
            try:
                for hero in exploding:
                    if hero.position is None:
                        continue  # killed by an earlier explosion
                    origin = hero.position
                    combat_trace.record('banner', text=f"{hero.name} explodes!")
                    with combat_trace.simultaneous():
                        combat_trace.record('aoe', source=source, origin=origin, radius=radius,
                                            physical=0, elemental=damage)
                        victims = [h for h in self.map.get_figures_by_type(FigureType.HERO)
                                   if h.position is not None and (radius is None or self.map.distance_between(origin, h.position) <= radius)]
                        for victim in victims:
                            if victim.position is not None:
                                self.map.deal_damage(source, victim, physical_damage=0, elemental_damage=damage)
            finally:
                self.hellfire_suppressed = False

    def on_choice_resolved(self):
        # Two players: walking or fleeing through lava can set off Hellfire too. Explosions wait
        # until nobody is still choosing, as they could kill whoever is.
        if self.tuning['hellfire_explodes_if_burning'] and self.map.ui.pending_interaction is None:
            self.resolve_hellfire_explosions()

    def lava_end_of_hero_turn(self):
        """Heroes on lava when the heroes' turn ends take 3 Elemental (Hellfire counts it);
        any Hellfire explosions that sets off go off straight away."""
        from encounters.card_effects_como import como_lava_end_of_hero_turn
        como_lava_end_of_hero_turn(self.map)
        self.resolve_hellfire_explosions()

    def lava_heal(self):
        """Heal all Boss and Minion figures standing in lava (1 HP, 2 on heroic)"""
        # Find all lava tiles by getting LAVA figures
        lava_tiles = self.map.get_figures_by_name("LAVA")
        lava_coords = [lava.position for lava in lava_tiles]
        
        # Get all Boss and Minion figures
        bosses_and_minions = self.map.get_figures_by_type([FigureType.BOSS, FigureType.MINION])
        
        for figure in bosses_and_minions:
            if any(c in lava_coords for c in self.map.squares_of(figure)) and figure.current_health < figure.max_health:
                figure.heal(self.tuning['lava_heal'], source=figure)
                print(f"{figure.name} heals {self.tuning['lava_heal']} HP from standing in lava! (now at {figure.current_health}/{figure.max_health})")

    def process_meteor_impacts(self):
        """Process any meteors that impact this turn (called after boss activates)"""
        from encounters.card_effects_como import como_meteor_falls_listener
        como_meteor_falls_listener(self.map, self)

    def aim_meteors(self):
        for _ in range(self.tuning['meteors_per_round']):
            como_aim_meteor(self.map, self)

    def perform_boss_turn(self):
        self.activate_doomguards()
        self.process_meteor_impacts()  # Meteors land after boss acts, so new Doomguards don't activate this turn
        self.resolve_hellfire_explosions()
        self.activate_boss()
        self.resolve_hellfire_explosions()
        if self.visage_flee_queue:
            # Visage of Terror is waiting on heroes to pick where they flee: aim the
            # meteor once they're done (como_visage_process_next_flee), not at the
            # squares they're about to leave.
            self.visage_meteor_deferred = True
        else:
            self.aim_meteors()  # Aim new meteor(s) for next turn
        self.lava_heal()