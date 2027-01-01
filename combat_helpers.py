"""Helper functions for combat actions shared between heroes, enemies, and card effects"""

import random

import combat_trace
from figure import FigureType
from game_targeting import TargetingContext


def targets_by_square(targets):
    """{square: target} for a player's choice of target: any of its squares, for a big one. Where
    several share a square (Falling Stars), the one with the least health left."""
    return {square: t for t in sorted(targets, key=lambda t: -t.current_health) for square in t.map.squares_of(t)}


def chain_effect(source, first, strike, candidates, jump_range, max_jumps=None, nearest=False,
                 priority=None):
    """An attack or heal that jumps from target to target (Arc of Lightning, Chain of Demise).
    Use this for anything of the kind: each jump is then animated from the target before it
    rather than from `source`, even if that target died or moved when it was hit.

    Args:
        source: The figure whose attack or heal it is
        first: The first target
        strike: strike(target, jump) hits or heals one target; jump is 0 for the first, then 1, 2...
        candidates: candidates() gives the figures it may jump to, asked again after every strike.
            Those already struck, off the board or out of range are left out here.
        jump_range: How far each jump reaches, from where the last target stood
        max_jumps: Jumps after the first target (default: until nobody is left to jump to)
        nearest: Jump to the nearest candidate instead of a random one (ties are random)
        priority: priority(figure) ranks the candidates in range: jump to the lowest (ties are random)

    Example:
        # 4 elemental damage, then 2 to another enemy within 2 of the first
        chain_effect(figure, target, lambda t, jump: ui.execute_attack(figure, t, 0, 2 if jump else 4),
                     enemies, jump_range=2, max_jumps=1)
    """
    game_map = source.map
    struck = []
    target, came_from = first, None
    while True:
        struck.append(target)
        squares, center = game_map.squares_of(target), game_map.center_of(target)  # before it can die
        if came_from is None:
            strike(target, 0)
        else:
            with combat_trace.jumping_from(source, came_from):
                strike(target, len(struck) - 1)
        if max_jumps is not None and len(struck) > max_jumps:
            return
        distances = {f: min(game_map.distance_to_figure(square, f) for square in squares)
                     for f in candidates() if f not in struck and f.position is not None}
        in_range = [f for f, distance in distances.items() if distance <= jump_range]
        if nearest and in_range:
            closest = min(distances[f] for f in in_range)
            in_range = [f for f in in_range if distances[f] == closest]
        if priority and in_range:
            lowest = min(priority(f) for f in in_range)
            in_range = [f for f in in_range if priority(f) == lowest]
        if not in_range:
            return
        target, came_from = random.choice(in_range), center


def aoe_attack(attacker, ui_or_map, range, physical_damage=0, elemental_damage=0, 
               target_type=None, after_attack_callback=None):
    """Execute an attack against all valid targets within range
    
    Args:
        attacker: The attacking figure
        ui_or_map: UI object (for heroes) or map object (for enemies/cards)
        range: Maximum distance for targets
        physical_damage: Physical damage to deal (default: 0)
        elemental_damage: Elemental damage to deal (default: 0)
        target_type: FigureType to target (default: enemies for heroes, heroes for enemies)
        after_attack_callback: Optional callback(attacker, target, damage_dealt, ui) to run after each attack
    
    Examples:
        # Hero ability: Deal 2 elemental damage to all enemies within range 3
        aoe_attack(figure, ui, range=3, elemental_damage=2)
        
        # Enemy ability: Deal 3 elemental to all heroes within range 1
        aoe_attack(minion, map, range=1, elemental_damage=3, target_type=FigureType.HERO)
    """
    # Determine if we have a UI or map object
    has_ui = hasattr(ui_or_map, 'execute_attack')
    map_obj = ui_or_map if not has_ui else attacker.map
    
    # Determine target type if not specified
    if target_type is None:
        if attacker.figure_type == FigureType.HERO:
            # Heroes target enemies (BOSS/MINION)
            target_types = [FigureType.BOSS, FigureType.MINION]
        else:
            # Enemies target heroes
            target_types = [FigureType.HERO]
    else:
        target_types = [target_type] if not isinstance(target_type, list) else target_type
    
    # Get figures in range
    in_range = map_obj.get_figures_within_distance(attacker, range)
    
    # Filter targets
    targets = []
    for f in in_range:
        # Not someone area attacks can't hit, e.g. a hero in a Frost Tomb
        if f.figure_type in target_types and f.targeting_parameters.get(TargetingContext.AOE_ABILITY_HITTABLE, True):
            targets.append(f)
    
    # Execute attacks
    with combat_trace.simultaneous():
        combat_trace.record('aoe', source=attacker, origin=attacker.position, radius=range,
                            physical=physical_damage, elemental=elemental_damage)
        for target in targets:
            if has_ui:
                ui_or_map.execute_attack(
                    attacker, 
                    target, 
                    physical_damage=physical_damage, 
                    elemental_damage=elemental_damage,
                    after_attack_callback=after_attack_callback
                )
            else:
                map_obj.deal_damage(
                    attacker,
                    target,
                    physical_damage=physical_damage,
                    elemental_damage=elemental_damage
                )


def aoe_attack_adjacent(attacker, map, physical_damage=0, elemental_damage=0, 
                        target_type=None, diagonal=True):
    """Attack all adjacent targets (convenience wrapper for aoe_attack with range=1)
    
    Args:
        attacker: The attacking figure
        map: The game map
        physical_damage: Physical damage to deal (default: 0)
        elemental_damage: Elemental damage to deal (default: 0)
        target_type: FigureType to target (default: HERO for enemies, BOSS/MINION for heroes)
        diagonal: Include diagonal neighbors (default: True, currently unused - D&D distance includes all 8 neighbors at range 1)
    
    Examples:
        # Enemy hits all adjacent heroes for 2 physical damage
        aoe_attack_adjacent(axe_fiend, map, physical_damage=2)
        
        # Card effect: Flamecallers deal 3 elemental to adjacent heroes
        aoe_attack_adjacent(flamecaller, map, elemental_damage=3, target_type=FigureType.HERO)
    """
    aoe_attack(attacker, map, range=1, physical_damage=physical_damage, 
               elemental_damage=elemental_damage, target_type=target_type)


def aoe_attack_all_heroes(attacker, map, physical_damage=0, elemental_damage=0):
    """Attack ALL heroes on the map (common for global effects), except any that area attacks can't hit
    
    Args:
        attacker: The attacking figure
        map: The game map  
        physical_damage: Physical damage to deal (default: 0)
        elemental_damage: Elemental damage to deal (default: 0)
    
    Example:
        # Flamecaller at 3+ counters damages all heroes
        aoe_attack_all_heroes(flamecaller, map, elemental_damage=1)
    """
    heroes = map.get_figures_by_type(FigureType.HERO, {TargetingContext.AOE_ABILITY_HITTABLE: True})
    with combat_trace.simultaneous():
        combat_trace.record('aoe', source=attacker, origin=attacker.position, radius=None,
                            physical=physical_damage, elemental=elemental_damage)
        for hero in heroes:
            map.deal_damage(attacker, hero, physical_damage=physical_damage, elemental_damage=elemental_damage)
    
    return heroes
