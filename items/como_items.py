from game_events import GameEvent
from game_conditions import Condition
from figure import FigureType
from items.item_base import Item, ItemSlot
from heroes.ability import Ability
from attack_colors import FIRE


NEGATIVE_CONDITIONS = {Condition.BURN.value, Condition.BLEED.value,
                       Condition.SLOWED.value, Condition.STUNNED.value}

# deal_damage() sources used by conditions.py for damage-over-time ticks
CONDITION_DAMAGE_SOURCES = {"Burning condition", "Bleeding condition"}


# ---------------------------------------------------------------------------
# Pain and Suffering set (Crown of Agony + Choker of Torment)
# ---------------------------------------------------------------------------

PAIN_AND_SUFFERING_PIECES = '_pain_and_suffering_pieces'


def _add_pain_and_suffering_piece(hero, fight_map):
    """Each set piece calls this from apply(). The 2-piece bonus switches on when the
    second piece is applied, whichever order the hero's items are applied in."""
    pieces = hero.figure.get_effect(PAIN_AND_SUFFERING_PIECES, 0) + 1
    hero.figure.add_effect(PAIN_AND_SUFFERING_PIECES, pieces, overwrite=True)
    if pieces != 2:
        return

    def damage_listener(figure, damage_taken, damage_source=None, **kwargs):
        # 2pcs: you can never die to condition damage (Burn/Bleed ticks)
        if figure != hero.figure or damage_source not in CONDITION_DAMAGE_SOURCES:
            return
        max_loss = max(0, figure.current_health - 1)
        excess = damage_taken['physical_damage_taken'] + damage_taken['elemental_damage_taken'] - max_loss
        if excess <= 0:
            return
        cut = min(excess, damage_taken['physical_damage_taken'])
        damage_taken['physical_damage_taken'] -= cut
        damage_taken['elemental_damage_taken'] -= excess - cut
        print(f"{hero.name}: Pain and Suffering — survived {damage_source} damage at 1 HP.")

    fight_map.events.register(GameEvent.DAMAGE_TAKEN, damage_listener)


# ---------------------------------------------------------------------------
# Crown of Agony — Head
# ---------------------------------------------------------------------------

class CrownOfAgony(Item):
    def __init__(self):
        super().__init__(
            id='crown_of_agony',
            name='Crown of Agony',
            slot=ItemSlot.HEAD,
            description=("When a new negative condition is applied to you, regain 1 Health. "
                         "SET: Pain and Suffering (1/2). 2pcs: You can never die to Condition damage."),
        )

    def apply(self, hero, fight_map):
        is_new_key = '_crown_of_agony_new_condition'

        def applying_listener(figure, condition, **kwargs):
            # Only a condition you didn't already have counts as "new"
            if figure == hero.figure:
                figure.add_effect(is_new_key, condition not in figure.conditions, overwrite=True)

        def added_listener(figure, condition, **kwargs):
            if figure != hero.figure or condition not in NEGATIVE_CONDITIONS:
                return
            if figure.get_effect(is_new_key) and figure.current_health > 0:
                figure.heal(1, source=figure)
                print(f"{hero.name}: Crown of Agony — regained 1 Health ({condition}).")

        fight_map.events.register(GameEvent.CONDITION_APPLYING, applying_listener)
        fight_map.events.register(GameEvent.CONDITION_ADDED, added_listener)
        _add_pain_and_suffering_piece(hero, fight_map)


# ---------------------------------------------------------------------------
# Doomfists — Gloves
# ---------------------------------------------------------------------------

class Doomfists(Item):
    def __init__(self):
        super().__init__(
            id='doomfists',
            name='Doomfists',
            slot=ItemSlot.GLOVES,
            description="Once per turn, force an enemy to re-roll a 6 it got against your melee attack.",
        )

    def apply(self, hero, fight_map):
        import random
        used_key = '_doomfists_used'

        def defense_listener(figure, roll_data, damage_source=None, **kwargs):
            if damage_source != hero.figure or hero.figure.get_effect(used_key):
                return
            if figure.figure_type not in (FigureType.BOSS, FigureType.MINION):
                return
            if roll_data['value'] != 6:
                return
            # Melee = the enemy is adjacent to you (diagonals included)
            if hero.figure.position is None or figure.position is None:
                return
            if fight_map.distance_between(hero.figure.position, figure.position) > 1:
                return
            hero.figure.add_effect(used_key, True, overwrite=True)
            roll_data['value'] = random.randint(1, 6)
            print(f"{hero.name}: Doomfists — {figure.name} re-rolls its 6 ({roll_data['value']}).")

        def turn_start_listener(**kwargs):
            hero.figure.add_effect(used_key, False, overwrite=True)

        fight_map.events.register(GameEvent.DEFENSE_ROLL, defense_listener)
        fight_map.events.register(GameEvent.HERO_TURN_START, turn_start_listener)


# ---------------------------------------------------------------------------
# Hellchargers — Boots
# ---------------------------------------------------------------------------

STRAIGHT_LINE_DIRECTIONS = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]


def straight_line_destinations(figure, distance):
    """Squares the figure can reach moving only in one of the 8 straight lines,
    in the same {coords: {move_cost, hazard_damage, path}} shape as Hero.get_valid_move_destinations."""
    fight_map = figure.map
    start = figure.position
    destinations = {start: {'move_cost': 0, 'hazard_damage': 0, 'path': [start]}}
    if distance <= 0:
        return destinations
    for direction in STRAIGHT_LINE_DIRECTIONS:
        reachable = fight_map.bfs_with_hazards(start, impassible_types=figure.impassible_types,
                                               max_distance=distance, figure=figure,
                                               valid_directions={direction})
        for coords, info in reachable.items():
            if coords == start:
                continue
            # Can pass through allies, but not end on anything solid
            if any(f.figure_type != FigureType.MARKER for f in fight_map.get_square_contents(coords)):
                continue
            destinations[coords] = info
    return destinations


class Hellchargers(Item):
    def __init__(self):
        super().__init__(
            id='hellchargers',
            name='Hellchargers',
            slot=ItemSlot.BOOTS,
            description=("Move, Attack: Perform a Move action moving entirely in a straight line. "
                         "You gain +1 Move for this. At the end of the move, you may make a basic melee "
                         "attack, and if you spent at least 3 Move Points, that attack deals +1 Elemental Damage."),
        )

    def apply(self, hero, fight_map):
        def effect_fn(figure, energy_spent, ui=None):
            base_move = figure.move
            distance = base_move + 1 if base_move > 0 else 0  # +1 Move, but Stunned (0) stays 0
            destinations = straight_line_destinations(figure, distance)

            def after_move(coords):
                info = destinations[coords]
                if coords != figure.position:
                    figure.map.move_figure(figure, coords, path=info['path'])
                if figure.position is None or figure.current_health <= 0:
                    return  # died to hazards on the way
                bonus = 1 if info['move_cost'] >= 3 else 0
                if bonus:
                    print(f"{hero.name}: Hellchargers — charged {info['move_cost']} squares, +1 Elemental.")
                ui.hero_attack(hero, range=1,
                               physical_damage=hero.archetype['physical_dmg'],
                               elemental_damage=hero.archetype['elemental_dmg'] + bonus)

            ui.request_choice('hero_move', list(destinations), after_move,
                              message=f"{hero.name}: charge in a straight line",
                              hero_name=hero.name, move_paths=destinations)

        ability = Ability(
            name='Hellchargers',
            description=("Move, Attack: move up to Move+1 in a straight line, then you may make a basic "
                         "melee attack (+1 Elemental if you spent 3+ Move Points)."),
            effect_fn=effect_fn,
            energy_cost=0,
            move_cost=True,
            attack_cost=True,
            color=FIRE,
            hotkey=None,
        )
        ability.hero = hero
        hero.abilities.append(ability)


# ---------------------------------------------------------------------------
# Choker of Torment — Amulet
# ---------------------------------------------------------------------------

class ChokerOfTorment(Item):
    def __init__(self):
        super().__init__(
            id='choker_of_torment',
            name='Choker of Torment',
            slot=ItemSlot.AMULET,
            description=("While your HP is below half its maximum value, you pay 1 less Energy to activate (min 0). "
                         "SET: Pain and Suffering (2/2). 2pcs: You can never die to a negative condition."),
        )

    def apply(self, hero, fight_map):
        hero.low_hp_activation_discount += 1  # read by Hero.activation_cost()
        _add_pain_and_suffering_piece(hero, fight_map)


# ---------------------------------------------------------------------------
# Ring of Regeneration — Ring
# ---------------------------------------------------------------------------

class RingOfRegeneration(Item):
    def __init__(self):
        super().__init__(
            id='ring_of_regeneration',
            name='Ring of Regeneration',
            slot=ItemSlot.RING,
            description=("You begin the fight with Regen 5 active. "
                         "Whenever any other Regen is applied to you, increase its duration by 1."),
        )

    def apply(self, hero, fight_map):
        # Items are applied before heroes are placed, so set it directly (no map events yet)
        regen = Condition.REGEN.value
        hero.figure.conditions[regen] = hero.figure.conditions.get(regen, 0) + 5

        def listener(figure, condition, duration_data, **kwargs):
            if figure == hero.figure and condition == regen:
                duration_data['value'] += 1
                print(f"{hero.name}: Ring of Regeneration — Regen lasts 1 longer.")

        fight_map.events.register(GameEvent.CONDITION_APPLYING, listener)


# ---------------------------------------------------------------------------
# Ritualist's Cape — Cloak
# ---------------------------------------------------------------------------

class RitualistsCape(Item):
    def __init__(self):
        super().__init__(
            id='ritualists_cape',
            name="Ritualist's Cape",
            slot=ItemSlot.CLOAK,
            description="Whenever you apply a condition with 3 or more duration counters, increase its duration by 1.",
        )

    def apply(self, hero, fight_map):
        def listener(figure, condition, duration_data, source=None, **kwargs):
            if source == hero.figure and duration_data['value'] >= 3:
                duration_data['value'] += 1
                print(f"{hero.name}: Ritualist's Cape — {condition} on {figure.name} lasts 1 longer.")

        fight_map.events.register(GameEvent.CONDITION_APPLYING, listener)


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

ALL_ITEMS = [
    CrownOfAgony(),
    Doomfists(),
    Hellchargers(),
    ChokerOfTorment(),
    RingOfRegeneration(),
    RitualistsCape(),
]
