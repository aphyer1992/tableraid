import random
import math
from figure import FigureType
from game_targeting import TargetingContext

def chebyshev(pos1, pos2):
    """Chebyshev distance — treats diagonals as distance 1. Used for attack range checks,
    which don't care about movement obstacles."""
    return max(abs(pos1.x - pos2.x), abs(pos1.y - pos2.y))

def reach(map, figure, target_figure, coords=None):
    """How far a figure's nearest square is from its target, as attack ranges count it (chebyshev),
    from where it stands or from coords."""
    return min(chebyshev(square, target_figure.position) for square in map.squares_of(figure, coords))

def movement_cost_to_reach_range(map, figure, target_figure):
    """
    Minimum movement cost for figure to reach a square from which it can attack target_figure.
    Already-in-range and attack-range checks use Chebyshev (no movement obstacles);
    only the pathfinding to get *there* respects impassable figures.
    """
    if reach(map, figure, target_figure) <= figure.attack_range:
        return 0
    if figure.size > 1:
        bfs_costs, _ = map.walkable_positions(figure, target_figure.position)
    else:
        bfs_costs = map.bfs(figure.position, figure.impassible_types)
    min_cost = float('inf')
    for coord, cost in bfs_costs.items():
        if reach(map, figure, target_figure, coord) <= figure.attack_range:
            min_cost = min(min_cost, cost)
    return min_cost

def pythagorean_distance(pos1, pos2):
    """Calculate straight-line pythagorean distance between two positions."""
    return math.sqrt((pos1.x - pos2.x) ** 2 + (pos1.y - pos2.y) ** 2)

def choose_target_hero(map, figure):
    closest_heroes = []
    closest_distance = float('inf')
    for hero_figure in map.get_figures_by_type(FigureType.HERO, {TargetingContext.ENEMY_TARGETABLE: True}):
        distance = movement_cost_to_reach_range(map, figure, hero_figure)
        priority = hero_figure.targeting_parameters[TargetingContext.TARGETING_PRIORITY]
        print(f"DEBUG:   {hero_figure.name} at distance {distance}, targeting priority {priority}")

        if distance < closest_distance:
            closest_distance = distance
            closest_heroes = [hero_figure]
        elif distance == closest_distance:
            closest_heroes.append(hero_figure)

    if not closest_heroes:
        return None

    random.shuffle(closest_heroes)
    closest_heroes.sort(key=lambda h: h.targeting_parameters[TargetingContext.TARGETING_PRIORITY], reverse=True)
    return closest_heroes[0]


def basic_action(map, figure, after_attack=None):
    """Move toward the nearest hero and attack them. after_attack(target) is called if it got to attack."""
    print(f"Enemy AI: {figure.name} is taking a basic action.")
    target_hero = choose_target_hero(map, figure)
    if not target_hero:
        print(f"No targetable heroes found for {figure.name}.")
        return 0
    print(f"Enemy AI: {figure.name} is targeting {target_hero.name} at position {target_hero.position}.")

    make_enemy_move(map, enemy=figure, player=target_hero)

    if reach(map, figure, target_hero) <= figure.attack_range:
        dmg_dealt = map.deal_damage(figure, target_hero, figure.physical_dmg, figure.elemental_dmg)
        if after_attack is not None:
            after_attack(target_hero)
        return dmg_dealt

    return 0

def _path_toward(game_map, enemy, player, move_range):
    """make_enemy_move's route for an enemy bigger than one square, or one that can't get next to the
    hero, which then goes as close as it can."""
    costs, came_from = game_map.walkable_positions(enemy, player.position)

    # It may pass over other enemies, but not stop on them. It can stop on obstacles if they don't block it.
    def occupied(coords):
        return any(f is not enemy and f.solid
                   and (f.figure_type != FigureType.OBSTACLE or f.blocks(enemy.impassible_types)) for square in game_map.squares_of(enemy, coords)
                   for f in game_map.get_square_contents(square))

    def order(coords):
        offset = (enemy.size - 1) / 2
        straight = math.hypot(coords.x + offset - player.position.x, coords.y + offset - player.position.y)
        return max(1, reach(game_map, enemy, player, coords)), costs[coords], straight

    current = min((c for c in costs if not occupied(c)), key=order)
    while current != enemy.position and (costs[current] > move_range or occupied(current)):
        current = came_from[current]
    path = []
    while current != enemy.position:
        path.append(current)
        current = came_from[current]
    return path[::-1]

def make_enemy_move(game_map, enemy, player, move_range=None, impassible_types=None):
    """Move enemy toward player until it's adjacent or out of movement.
    Returns the squares it stepped onto, in order (empty if it didn't move)."""
    if move_range is None:
        move_range = enemy.move
    if impassible_types is None:
        impassible_types = enemy.impassible_types
    
    # Check if enemy is already in attack range
    if reach(game_map, enemy, player) <= enemy.attack_range:
        print(f"Enemy AI: {enemy.name} is already in range ({reach(game_map, enemy, player)} <= {enemy.attack_range}), not moving.")
        return []
    
    def walk(path):
        for square in path:
            game_map.move_figure(enemy, square)
        return path

    if enemy.size > 1:
        return walk(_path_toward(game_map, enemy, player, move_range))

    def occupied(square):
        # Enemies may path through allies, but must not end their move on another figure's square.
        return square != enemy.position and any(
            f is not enemy and f.solid
            for f in game_map.get_square_contents(square))

    # Get all adjacent squares to the player, preferring ones nobody else is standing on
    adjacent_squares = game_map.get_horver_neighbors(player.position) + game_map.get_diag_neighbors(player.position)
    free_squares = [sq for sq in adjacent_squares if not occupied(sq)]
    if free_squares:
        adjacent_squares = free_squares
    
    # Find the closest square(s) by pathfinding distance
    min_dist = float('inf')
    best_candidates = []
    
    for square in adjacent_squares:
        dist = game_map.distance_between(enemy.position, square, impassible_types)
        if dist < min_dist:
            min_dist = dist
            best_candidates = [square]
        elif dist == min_dist:
            best_candidates.append(square)
    
    if min_dist == float('inf'):  # the hero is walled in, e.g. by other heroes
        return walk(_path_toward(game_map, enemy, player, move_range))

    # Tiebreak by pythagorean distance to player (naturally prefers orthogonal over diagonal)
    best_square = min(best_candidates, key=lambda sq: pythagorean_distance(sq, player.position))
    
    print(f"Enemy AI: {enemy.name} at {enemy.position} moving towards {best_square} near player at {player.position}.")

    # Use BFS with pythagorean distance tiebreaker to ensure predictable pathing
    path_costs, path_came_from = game_map.bfs(
        enemy.position, 
        impassible_types, 
        target=best_square, 
        return_paths=True,
        tiebreaker_target=player.position
    )
    
    # Walk backwards from best_square to find the square we can reach with our movement
    current = best_square
    while current != enemy.position and (path_costs[current] > move_range or occupied(current)):
        current = path_came_from[current]
    
    destination = current
    print(f"Enemy AI: {enemy.name} will move to {destination}.")

    # Build path from enemy position to destination
    path_to_walk = []
    current = destination
    while current != enemy.position:
        path_to_walk.append(current)
        current = path_came_from[current]
    path_to_walk.reverse()  # reverse the path to walk from start to end

    return walk(path_to_walk)
    