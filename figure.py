import random
import combat_trace
from enum import Enum
from game_events import GameEvent
from game_conditions import Condition
from game_targeting import default_targeting_parameters, marker_targeting_parameters
class FigureType(Enum):
    BOSS = 'boss'
    HERO = 'hero'
    MINION = 'minion'
    OBSTACLE = 'obstacle'
    MARKER = 'marker'


BEST_DEFENSE = 2  # however many bonuses stack, a defense is never better than 2+


class Figure:
    def __init__(self, name, figure_type, health=None, physical_def=0, elemental_def=0, move=0, physical_dmg=0, elemental_dmg=0, attack_range=1, fixed_representation=None, cell_color=None, icon=None, hazard_damage=0, attack_color=None, shares_square=False, size=1):
        self.name = name
        self.figure_type = figure_type
        self.max_health = health if health is not None else 1
        self.current_health = self.max_health
        self.physical_def = physical_def
        self.elemental_def = elemental_def
        self.base_move = move
        self.physical_dmg = physical_dmg
        self.elemental_dmg = elemental_dmg
        self.attack_range = attack_range
        self.hazard_damage = hazard_damage  # Elemental damage taken when moving through this square
        self.shares_square = shares_square  # others can move through and stand on its square (Falling Stars)
        # Squares along each side: 2 for a 2x2 boss. Its position is then its bottom-left square, so
        # measure to it with Map.distance_to_figure and find what it covers with Map.squares_of.
        self.size = size
        self.impassible_types = [FigureType.OBSTACLE]
        if self.figure_type in [FigureType.BOSS, FigureType.MINION]:
            self.impassible_types.append(FigureType.HERO)
        elif self.figure_type == FigureType.HERO:
            self.impassible_types.append(FigureType.BOSS)
            self.impassible_types.append(FigureType.MINION)
        self.targeting_parameters = marker_targeting_parameters.copy() if self.figure_type == FigureType.MARKER else default_targeting_parameters.copy()
        self.conditions = {}  # e.g. { 'Burn' : 2, 'Bleed': 1 }
        self.active_effects = {} # e.g. { 'gained_combo_points': True, 'combo_points': 0 }
        self.fixed_representation = fixed_representation
        self.cell_color = cell_color
        self.attack_color = attack_color  # animation colour, see attack_colors.py
        self.icon = icon  # Web frontend image key (e.g. 'sael' -> /images/sael.png); None falls back to text
        self.map = None  # Will be set when added to a map

    @classmethod
    def from_hero_archetype(cls, hero_archetype):
        hero_figure = cls(
            name=hero_archetype['name'],
            figure_type=FigureType.HERO,
            health=hero_archetype['max_health'],
            physical_def=hero_archetype['physical_def'],
            elemental_def=hero_archetype['elemental_def'],
            physical_dmg=hero_archetype['physical_dmg'],
            elemental_dmg=hero_archetype['elemental_dmg'],
            attack_range=hero_archetype['attack_range'],
            move=hero_archetype['move'],
            attack_color=hero_archetype.get('attack_color'),
        )
        return hero_figure

    def is_called(self, name):
        """Whether it's the enemy, marker etc. with this name. Never a hero: players can name theirs anything."""
        return self.name == name and self.figure_type != FigureType.HERO

    @property
    def solid(self):
        """Takes up its square: nobody else can stop there."""
        return self.figure_type != FigureType.MARKER and not self.shares_square

    def blocks(self, impassible_types):
        """Whether it's in the way of a figure that can't pass through `impassible_types`."""
        return self.figure_type in impassible_types and not self.shares_square

    @property
    def position(self):
        return self.map.get_figure_position(self)
    
    @property
    def move(self):
        move_data = {"value": self.base_move}
        self.map.events.trigger(GameEvent.GET_MOVE, figure=self, move_data=move_data)
        return move_data["value"]

    # physical_def / elemental_def add up every bonus and can go below BEST_DEFENSE, so each
    # bonus comes off cleanly when it ends. Anything that rolls against, predicts or shows a
    # defense should read these instead: a 1 never blocks.
    @property
    def effective_physical_def(self):
        return max(BEST_DEFENSE, self.physical_def)

    @property
    def effective_elemental_def(self):
        return max(BEST_DEFENSE, self.elemental_def)

    def roll_defense(self, damage_type, damage_source=None):
        if damage_type == 'Physical':
            effective_def = self.effective_physical_def
        elif damage_type == 'Elemental':
            effective_def = self.effective_elemental_def
        else:
            raise ValueError("Invalid damage type")
        
        roll_data = {"value": random.randint(1, 6)}

        self.map.events.trigger(GameEvent.DEFENSE_ROLL, figure=self, roll_data=roll_data, damage_type=damage_type, damage_source=damage_source)
        roll = roll_data["value"]
        print('Defense roll for {} against {} damage: {}'.format(self.name, damage_type, roll))
        blocked = roll >= effective_def  # successful defense
        if getattr(self, '_trace_rolls', None) is not None:
            trace = {'type': damage_type, 'roll': roll, 'target': effective_def, 'blocked': blocked}
            if 'rerolled_from' in roll_data:  # an item (e.g. Glacial Bulwark) re-rolled this die
                trace['rerolled_from'] = roll_data['rerolled_from']
                trace['reroll_source'] = roll_data.get('reroll_source')
            self._trace_rolls.append(trace)
        return blocked
    
    def take_damage(self, physical_damage, elemental_damage, damage_source=None, reduce_health=True, true_damage=False):
        """true_damage: no defense rolls, all of it gets through (shields still absorb it). Always so for
        damage from whoever the 'true_damage_from' effect names."""
        if isinstance(damage_source, Figure) and damage_source.is_called(self.get_effect('true_damage_from')):
            true_damage = True
        meter = getattr(self.map, 'combat_meter', None)
        if reduce_health and meter is not None and not true_damage:
            meter.record_damage_rolls(self, damage_source, physical_damage, elemental_damage)
        self._trace_rolls = trace_rolls = []
        # Each entry is whether that point of damage was blocked
        physical_rolls = [not true_damage and self.roll_defense('Physical', damage_source) for _ in range(physical_damage)]
        elemental_rolls = [not true_damage and self.roll_defense('Elemental', damage_source) for _ in range(elemental_damage)]
        self._trace_rolls = None
        damage_taken = {
            'physical_damage_taken' : sum(1 for roll in physical_rolls if not roll),
            'elemental_damage_taken' : sum(1 for roll in elemental_rolls if not roll)
        } # defined this way so listeners can edit.
        if trace_rolls:
            combat_trace.record('defense', figure=self, rolls=trace_rolls)
        # damage_dealt: the incoming damage before defense rolls (e.g. Hellfire counts this)
        damage_dealt = {'physical': physical_damage, 'elemental': elemental_damage}
        self.map.events.trigger(GameEvent.DAMAGE_TAKEN, figure=self, damage_taken=damage_taken, damage_dealt=damage_dealt,
                                damage_source=damage_source, reduce_health=reduce_health)
        health_before = self.current_health
        if reduce_health:
            self.lose_health(damage_taken['physical_damage_taken'] + damage_taken['elemental_damage_taken'], source=damage_source)
        self.map.events.trigger(GameEvent.DAMAGE_RESOLVED, figure=self, damage_source=damage_source,
                                health_lost=health_before - self.current_health)

        return(damage_taken['physical_damage_taken'] + damage_taken['elemental_damage_taken'])

    def lose_health(self, amount, source=None):
        if amount < 0:
            raise ValueError("Health loss amount must be positive")
        if self.get_effect('min_health'):  # can't be taken below this (Doomed Spirits)
            amount = min(amount, max(0, self.current_health - self.get_effect('min_health')))
        in_overtime = bool(self.get_effect('overtime'))
        was_alive = self.current_health > 0 or in_overtime
        health_before = self.current_health
        overtime_allowed = (self.figure_type == FigureType.BOSS
                            and getattr(self.map, 'boss_overtime_enabled', False))
        if in_overtime or overtime_allowed:
            # Overtime bosses don't die: health goes negative and keeps counting damage
            self.current_health -= amount
        else:
            self.current_health = max(0, self.current_health - amount)
        meter = getattr(self.map, 'combat_meter', None)
        if meter is not None:
            meter.record_hp_loss(self, health_before - self.current_health, source)
        if amount > 0:
            combat_trace.record('hp', figure=self, amount=amount, source=source)
            if self.figure_type == FigureType.BOSS:
                dealt = self.max_health - self.current_health
                if dealt > self.get_effect('peak_damage', 0):
                    self.add_effect('peak_damage', dealt, overwrite=True)
        if was_alive and self.current_health <= 0 and not in_overtime:
            if overtime_allowed:
                self.add_effect('overtime', True, overwrite=True)
                self.map.events.trigger(GameEvent.BOSS_DEFEATED, figure=self)
                return
            self.map.events.trigger(GameEvent.FIGURE_DEATH, figure=self)
            self.map.remove_figure(self)

    def heal(self, amount, source=None):
        if amount < 0:
            raise ValueError("Healing amount must be positive")
        healed = min(self.max_health, self.current_health + amount) - self.current_health
        self.current_health = min(self.max_health, self.current_health + amount)
        meter = getattr(self.map, 'combat_meter', None)
        if meter is not None:
            meter.record_heal(self, healed, amount - healed, source)
        if healed > 0:
            combat_trace.record('heal', figure=self, amount=healed, source=source)
        self.map.events.trigger(GameEvent.HEALED, figure=self, amount=amount, source=source)

    def add_effect(self, effect_key, effect_value, overwrite=False):
        if effect_key in self.active_effects and not overwrite:
            raise ValueError(f"Effect '{effect_key}' already exists and overwrite is not allowed.")
        else:
            self.active_effects[effect_key] = effect_value

    def get_effect(self, effect_key, default_value=None):
        # add_effect(key, None) is the codebase's idiom for clearing an effect, so a
        # stored None means "not set" and falls back to the default.
        value = self.active_effects.get(effect_key)
        return default_value if value is None else value

    def _normalize_condition_name(self, condition_name):
        """Convert condition name to string, supporting both Condition enum and string inputs."""
        if isinstance(condition_name, Condition):
            return condition_name.value
        return condition_name

    def add_condition(self, condition, duration, incremental=True, source=None):
        """source: the Figure applying the condition, if any (items like Ritualist's Cape care)."""
        condition_name = self._normalize_condition_name(condition)
        duration_data = {'value': duration}
        self.map.events.trigger(GameEvent.CONDITION_APPLYING, figure=self, condition=condition_name,
                                duration_data=duration_data, source=source)
        duration = duration_data['value']
        if condition_name in self.conditions:
            if incremental:
                self.conditions[condition_name] += duration
            else:
                self.conditions[condition_name] = max(duration, self.conditions[condition_name])
        else:
            self.conditions[condition_name] = duration
        meter = getattr(self.map, 'combat_meter', None)
        if meter is not None:
            meter.note_condition(self, condition_name, source)
        self.map.events.trigger(GameEvent.CONDITION_ADDED, figure=self, condition=condition_name, duration=duration, source=source)

    def remove_condition(self, condition):
        condition_name = self._normalize_condition_name(condition)
        if condition_name in self.conditions:
            del self.conditions[condition_name]
            self.map.events.trigger(GameEvent.CONDITION_REMOVED, figure=self, condition=condition_name)

    def get_condition(self, condition, default_value=None):
        condition_name = self._normalize_condition_name(condition)
        return self.conditions.get(condition_name, default_value)