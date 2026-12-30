from figure import Figure, FigureType
import copy

from game_targeting import TargetingContext
from game_events import GameEvent

class Hero:
    def __init__(self, archetype, name_override=None):
        self.name = name_override if name_override else archetype['name']
        self.archetype = archetype
        self.figure = Figure.from_hero_archetype(archetype)
        self.figure.name = self.name
        self.figure.hero = self
        self.max_energy = 5
        self.current_energy = self.max_energy
        self.abilities = [copy.deepcopy(ability) for ability in archetype['abilities']]
        for ability in self.abilities:
            ability.hero = self
        self.activated = False
        self.can_activate = True
        self.move_available = False
        self.attack_available = False
        self.energy_spent_abilities = 0   # ability-cast energy this turn (Frozen Crown)
        self.ability_cost_modifier = 0    # flat reduction to all ability costs (Mana Storm)
        self.low_hp_activation_discount = 0  # activation costs this much less below half HP (Choker of Torment)
        self.last_activation_cost = 0
        # Pets (e.g. the Warlock's Voidwalker) are Heroes of their own so they can be
        # healed, targeted, moved and attack like any hero, but they have no energy,
        # can't be activated by hand, and act whenever their owner activates.
        self.team = None    # which player's hero this is in a two-player fight (0 or 1)
        self.owner = None   # the Hero this pet belongs to (None for a normal hero)
        self.pets = []      # this hero's pets
        self.items = []     # Items equipped for this fight (their effects are applied separately)

    @property
    def map(self):
        return self.figure.map

    def gain_energy(self, amount=1):
        self.current_energy = min(self.max_energy, self.current_energy + amount)

    def spend_energy(self, amount=1):
        if amount > self.current_energy:
            raise ValueError("Not enough energy to spend")
        self.current_energy -= amount

    def get_valid_move_destinations(self, distance):
        """
        Get valid move destinations with optimal path information.
        
        Returns:
            dict mapping Coords to path info:
            {
                coords: {
                    'move_cost': int,
                    'hazard_damage': int,
                    'path': [Coords]
                }
            }
        """
        # Use hazard-aware BFS to get all reachable squares with path info
        path_info = self.map.bfs_with_hazards(
            self.figure.position, 
            impassible_types=self.figure.impassible_types,
            max_distance=distance,
            figure=self.figure
        )
        
        # Filter out squares that contain blocking figures (but allow markers)
        valid_destinations = {}
        for coords, info in path_info.items():
            square_contents = self.map.get_square_contents(coords)
            blocking_figures = [f for f in square_contents if f.solid]
            if not blocking_figures:
                valid_destinations[coords] = info
        
        # Always allow staying in current position (no move)
        if self.figure.position not in valid_destinations:
            valid_destinations[self.figure.position] = {
                'move_cost': 0,
                'hazard_damage': 0,
                'path': [self.figure.position]
            }
        
        return valid_destinations

    def get_valid_attack_targets(self, range):
        figures = self.map.get_figures_within_distance(self.figure.position, range)
        figures = [f for f in figures if f.targeting_parameters[TargetingContext.ENEMY_TARGETABLE] and f.figure_type in [FigureType.BOSS, FigureType.MINION]]
        return figures
    
    def reset_turn(self):
        self.move_available = False
        self.attack_available = False
        self.activated = False
        self.gain_energy(1)
        self.energy_spent_abilities = 0
        self.ability_cost_modifier = 0
        for ability in self.abilities:
            ability.used = False

    @property
    def is_pet(self):
        return self.owner is not None

    def make_pet_of(self, owner):
        self.owner = owner
        owner.pets.append(self)
        self.max_energy = 0
        self.current_energy = 0
        self.can_activate = False  # activates with its owner, never on its own

    def activation_cost(self):
        """Energy this hero would pay to activate now: one per hero already activated this round."""
        if self.is_pet:
            return 0
        # Before a hero is placed (e.g. a campaign fight's placement phase) its
        # figure isn't on a map yet: nobody has activated, so the base cost is 0.
        cost = self.map.activations(self.team) if self.map is not None else 0
        if self.low_hp_activation_discount and self.figure.current_health * 2 < self.figure.max_health:
            cost -= self.low_hp_activation_discount
        return max(0, cost)

    @property
    def on_board(self):
        """False before placement and once dead (dead figures are removed from the map)."""
        return self.map is not None and self.figure in self.map.figures

    def activation_blocker(self):
        """Why this hero can't activate right now (a message for the player), or None if it can."""
        if self.is_pet:
            return f'{self.name} acts when {self.owner.name} activates'
        if not self.on_board:
            return f'{self.name} is not on the board'
        if self.activated:
            return f'{self.name} has already activated this round'
        if not self.can_activate:
            return f'{self.name} cannot activate (disabled)'
        cost = self.activation_cost()
        if cost > self.current_energy:
            return f'{self.name} needs {cost} energy to activate and has {self.current_energy}'
        return None

    def activate(self):
        blocker = self.activation_blocker()
        if blocker is not None:
            print(blocker)
            return False
        print('ACTIVATING HERO:', self.name)
        cost = self.activation_cost()
        self.current_energy -= cost
        self.last_activation_cost = cost
        self.activated = True
        self.map.count_activation(self.team)
        self.move_available = True
        self.attack_available = True
        meter = getattr(self.map, 'combat_meter', None)
        if meter is not None:
            meter.record_activation(self.figure, cost)
        self.map.events.trigger(GameEvent.HERO_ACTIVATED, figure=self.figure)
        for pet in self.pets:
            pet._activate_with_owner()
        return True

    def _activate_with_owner(self):
        """A pet gets its move and attack when its owner activates: free, and it doesn't
        count towards the activation cost of the other heroes."""
        if self.figure.map is None or self.figure not in self.map.figures:
            return  # dead (not on the board)
        if self.figure.get_condition('Stunned') is not None:
            return
        self.activated = True
        self.move_available = True
        self.attack_available = True
        self.map.events.trigger(GameEvent.HERO_ACTIVATED, figure=self.figure)
            