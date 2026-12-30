from coords import Coords
from figure import Figure, FigureType
import combat_trace
from events import EventManager
from combat_meter import CombatMeter
from game_events import GameEvent
from conditions import setup_condition_listeners
import math
import random

class Map:
    def __init__(self, encounter):
        self.encounter = encounter
        self.encounter.map = self
        self.width, self.height = encounter.get_map_dimensions()
        self.figures = []
        self.positions = {}  # Maps figures to their (x, y) coordinates
        self.cell_contents = [[[] for _ in range(self.width)] for _ in range(self.height)]
        self.next_figure_id = 0
        self.squares = [Coords(x, y) for y in range(self.height) for x in range(self.width)]
        self.events = EventManager()
        self.combat_meter = CombatMeter()  # Recount-style per-hero stats (combat_meter.py)

        self.encounter.setup_map(self)
        self.heroes_activated = 0
        self.team_activations = {}  # the same per player, see activations()
        self.current_round = 1
        
        # the general condition handlers
        setup_condition_listeners(self)

    def get_next_figure_id(self):
        figure_id = self.next_figure_id
        self.next_figure_id += 1
        return figure_id
    
    def nearest_empty_square(self, coords):
        visited = set()
        queue = [(coords, 0)]
        while queue:
            current, dist = queue.pop(0)
            if current in visited:
                continue
            visited.add(current)
            # Check if the square is open
            if not self.cell_contents[current.y][current.x]:
                return current
            # Add neighbors to the queue
            for neighbor in self.get_horver_neighbors(current) + self.get_diag_neighbors(current):
                if neighbor not in visited:
                    # Optionally, you can check for impassible_types here if needed
                    queue.append((neighbor, dist + 1))
        return None
    
    def add_figure(self, figure, coords, on_occupied='fail'):
        figure.map = self
        figure.id = self.get_next_figure_id()
        self.figures.append(figure)
        if not self.coords_in_bounds(coords):
            raise ValueError("Coordinates out of bounds")
        current_contents = self.cell_contents[coords.y][coords.x]
        blocking = [c for c in current_contents if c.solid]
        if blocking:
            if on_occupied == 'displace':
                assert(len(blocking) == 1), "There should be at most one blocking figure in a square"
                # Displace the existing figure
                existing_figure = blocking[0]
                nearest_empty = self.nearest_empty_square(coords)
                if nearest_empty is None:
                    raise ValueError("No empty square found to displace the figure")
                self.move_figure(existing_figure, nearest_empty)
            elif on_occupied == 'replace':
                assert(len(blocking) == 1), "There should be at most one blocking figure in a square"
                existing_figure = blocking[0]
                self.remove_figure(existing_figure)
            elif on_occupied == 'find_empty':
                nearest_empty = self.nearest_empty_square(coords)
                if nearest_empty is None:
                    raise ValueError("No empty square found to place the figure")
                coords = nearest_empty
            elif on_occupied == 'colocate':
                pass
            elif on_occupied == 'fail':
                raise ValueError("Square is occupied by another figure")
            else:
                raise ValueError(f"Unknown on_occupied action: {on_occupied}")


        squares = self.squares_of(figure, coords)
        if figure.size > 1 and not all(self.coords_in_bounds(c) and not any(f.solid for f in self.get_square_contents(c))
                                       for c in squares):
            raise ValueError("There isn't room for a figure this big")
        for c in squares:
            self.cell_contents[c.y][c.x].append(figure)
        self.positions[figure] = coords

        if figure.figure_type == FigureType.HERO:
            for ability in figure.hero.abilities:
                if ability.setup_routine is not None:
                    ability.setup_routine(figure.hero)

        if figure.figure_type in (FigureType.BOSS, FigureType.MINION):
            combat_trace.record('spawn', figure=figure)
        self.events.trigger(GameEvent.FIGURE_ADDED, figure=figure, coords=coords)
        
    def remove_figure(self, figure):
        if figure not in self.figures:
            raise ValueError("Figure not found on the map")
        coords = self.positions[figure]
        for c in self.squares_of(figure):
            self.cell_contents[c.y][c.x].remove(figure)
        del self.positions[figure]
        self.figures.remove(figure)
        self.events.trigger(GameEvent.FIGURE_REMOVED, figure=figure, coords=Coords(x=coords.x, y=coords.y))

    def move_figure(self, figure, coords, path=None):
        """
        Move a figure to new coordinates, optionally along a specified path.
        
        Args:
            figure: The figure to move
            coords: Destination coordinates
            path: Optional list of coordinates representing the path (includes start and end)
                  If provided, figure will take hazard damage along the path
        """
        if figure not in self.figures:
            raise ValueError("Figure not found on the map")
        old_coords = self.positions[figure]
        
        # DEBUG: Print path info
        print(f"DEBUG: move_figure called for {figure.name} from {old_coords} to {coords}, path={path}")
        
        # If a path is provided, apply hazard damage
        if path is not None:
            total_hazard_damage = 0
            # Skip the starting position, check damage on all squares moved through
            for i, step in enumerate(path[1:], start=1):
                # Add hazard from the destination square
                hazard_damage = self._get_hazard_damage(step, figure)
                print(f"DEBUG: Checking hazard at {step}: {hazard_damage}")
                if hazard_damage > 0:
                    total_hazard_damage += hazard_damage
                
                # Check if this was a diagonal move and add crossing hazard
                prev = path[i - 1]
                dx = abs(step.x - prev.x)
                dy = abs(step.y - prev.y)
                if dx == 1 and dy == 1:
                    # This is a diagonal move - check for diagonal crossing hazard
                    _, crossing_hazard = self.can_move_diagonal(prev, step, figure.impassible_types)
                    if crossing_hazard > 0:
                        print(f"DEBUG: Diagonal crossing from {prev} to {step}: {crossing_hazard}")
                        total_hazard_damage += crossing_hazard
            
            # Apply accumulated hazard damage as elemental damage with defense rolls
            if total_hazard_damage > 0:
                # Use a generic hazard source (first hazard figure found, or None)
                hazard_source = None
                for step in path[1:]:
                    for fig in self.cell_contents[step.y][step.x]:
                        if fig.hazard_damage > 0:
                            hazard_source = fig
                            break
                    if hazard_source:
                        break
                
                damage_dealt = self.deal_damage(hazard_source, figure, physical_damage=0, elemental_damage=total_hazard_damage)
                if damage_dealt > 0:
                    print(f"{figure.name} takes {damage_dealt} elemental damage from hazards!")
                if figure not in self.figures:
                    return  # the hazards killed it on the way (already removed from the map)
        
        # Execute the movement
        for c in self.squares_of(figure, old_coords):
            self.cell_contents[c.y][c.x].remove(figure)
        for c in self.squares_of(figure, coords):
            self.cell_contents[c.y][c.x].append(figure)
        self.positions[figure] = coords
        if old_coords != coords:
            trace_path = list(path) if path else [old_coords, coords]
            combat_trace.record('move', figure=figure, path=trace_path)
        self.events.trigger(GameEvent.FIGURE_MOVED, figure=figure, old_coords=old_coords, new_coords=coords)

    def get_figure_position(self, figure):
        return self.positions.get(figure)

    def squares_of(self, figure, coords=None):
        """The squares a figure covers where it is, or would cover at coords: one, unless it's big
        (Figure.size)."""
        if coords is None:
            coords = self.positions[figure]
        if figure.size == 1:
            return [coords]
        return [Coords(coords.x + dx, coords.y + dy) for dy in range(figure.size) for dx in range(figure.size)]

    def distance_to_figure(self, coords, figure):
        """distance_between coords and the nearest square of a figure."""
        return min(self.distance_between(coords, c) for c in self.squares_of(figure))

    def nearest_square_of(self, figure, coords):
        """The square of a (big) figure that is nearest to coords in a straight line."""
        return min(self.squares_of(figure), key=lambda c: (c.x - coords.x) ** 2 + (c.y - coords.y) ** 2)

    def center_of(self, figure):
        """The middle of a figure, between squares for a 2x2 one."""
        offset = (figure.size - 1) / 2
        position = self.positions[figure]
        return Coords(position.x + offset, position.y + offset) if offset else position

    def get_square_contents(self, coords):
        return self.cell_contents[coords.y][coords.x]
    
    def get_figures_by_type(self, figure_type, targeting_filters=None):
        """
        Get figures by type, optionally filtered by targeting parameters.
        
        Args:
            figure_type: FigureType or list of FigureTypes to filter by
            targeting_filters: Dict of {TargetingContext: expected_value} to filter by
                              Only figures where ALL filters match will be returned
        
        Returns:
            List of figures matching the criteria
        """
        # Handle both single type and list of types
        if isinstance(figure_type, list):
            figures = [figure for figure in self.figures if figure.figure_type in figure_type]
        else:
            figures = [figure for figure in self.figures if figure.figure_type == figure_type]
        
        # Apply targeting parameter filters if provided
        if targeting_filters:
            filtered_figures = []
            for figure in figures:
                matches_all_filters = True
                for context, expected_value in targeting_filters.items():
                    if figure.targeting_parameters[context] != expected_value:
                        matches_all_filters = False
                        break
                if matches_all_filters:
                    filtered_figures.append(figure)
            return filtered_figures
        
        return figures

    def get_figures_by_name(self, name):
        """Enemies, markers and so on. Never heroes: players can name theirs anything."""
        return [figure for figure in self.figures if figure.name == name and figure.figure_type != FigureType.HERO]

    def get_figures_within_distance(self, origin, distance, impassible_types=None):
        """origin: a square, or a figure to measure from every square of it."""
        squares = [origin] if isinstance(origin, Coords) else self.squares_of(origin)
        return [figure for figure in self.figures if figure.position is not None
                and min(self.distance_to_figure(c, figure) for c in squares) <= distance]

    def get_squares_within_distance(self, coords, distance, impassible_types=None):
        return [square for square in self.squares if self.distance_between(coords, square, impassible_types=impassible_types) <= distance]

    def coords_in_bounds(self, coords):
        return 0 <= coords.x < self.width and 0 <= coords.y < self.height

    def get_horver_neighbors(self, coords):
        x, y = coords.x, coords.y
        neighbors = [c for c in [
            Coords(x+1, y),
            Coords(x-1, y),
            Coords(x, y+1),
            Coords(x, y-1),
        ] if self.coords_in_bounds(c)]
        return neighbors

    def get_diag_neighbors(self, coords):
        x, y = coords.x, coords.y
        neighbors = [c for c in [
            Coords(x+1, y+1),
            Coords(x-1, y+1),
            Coords(x+1, y-1),
            Coords(x-1, y-1),
        ] if self.coords_in_bounds(c)]
        return neighbors

    def can_move_diagonal(self, from_coords, to_coords, impassible_types):
        """Check if diagonal movement is allowed and return (allowed, extra_hazard_damage)"""
        dx = to_coords.x - from_coords.x
        dy = to_coords.y - from_coords.y
        
        assert abs(dx) == 1 and abs(dy) == 1, \
            f"can_move_diagonal called with non-diagonal coordinates: from {from_coords} to {to_coords}"
        
        adj1 = Coords(to_coords.x, from_coords.y)
        adj2 = Coords(from_coords.x, to_coords.y)
        
        # Check both adjacent squares
        adj1_blocked = any(figure.blocks(impassible_types) for figure in self.cell_contents[adj1.y][adj1.x])
        adj2_blocked = any(figure.blocks(impassible_types) for figure in self.cell_contents[adj2.y][adj2.x])
        
        # If both squares are blocked, cannot move diagonally
        if adj1_blocked and adj2_blocked:
            return False, 0
        
        # If at least one is passable, can move
        # But if crossing through hazards, take the damage from whichever is lower
        adj1_hazard = 999999 if adj1_blocked else 0
        for fig in self.cell_contents[adj1.y][adj1.x]:
            adj1_hazard += fig.hazard_damage
        adj2_hazard = 999999 if adj2_blocked else 0
        for fig in self.cell_contents[adj2.y][adj2.x]:
            adj2_hazard += fig.hazard_damage
        
        return True, min(adj1_hazard, adj2_hazard)  # Take the lesser hazard damage of the two

    def walkable_positions(self, figure, tiebreaker_target):
        """bfs() that also works for a figure bigger than one square: (costs, came_from) for each position it can walk
        to, by its bottom-left square. Same movement costs, but everything it covers must be free."""
        def free(coords):
            return all(self.coords_in_bounds(c) and not any(f.blocks(figure.impassible_types) for f in self.get_square_contents(c))
                       for c in self.squares_of(figure, coords))

        def tiebreak(coords):
            return math.hypot(coords.x - tiebreaker_target.x, coords.y - tiebreaker_target.y)

        start = figure.position
        costs, came_from, done = {start: 0.0}, {}, set()
        while len(done) < len(costs):
            current = min((c for c in costs if c not in done), key=lambda c: costs[c])
            done.add(current)
            steps = [(c, 1) for c in self.get_horver_neighbors(current)]
            steps += [(c, 1.5) for c in self.get_diag_neighbors(current)
                      if free(Coords(c.x, current.y)) or free(Coords(current.x, c.y))]
            for neighbor, step in steps:
                if neighbor in done or not free(neighbor):
                    continue
                cost = costs[current] + step
                if (neighbor not in costs or cost < costs[neighbor]
                        or cost == costs[neighbor] and tiebreak(current) < tiebreak(came_from[neighbor])):
                    costs[neighbor], came_from[neighbor] = cost, current
        return {c: int(cost) for c, cost in costs.items()}, came_from  # rounded down as in bfs()

    def bfs(self, start, impassible_types=None, max_distance=None, target=None, return_paths=False, tiebreaker_target=None):
        if impassible_types is None:
            impassible_types = set()
        visited = {}
        came_from = {}
        parent_cost = {}  # cost of the route through came_from[sq]
        queue = [(start, 0.0)]

        def _set_parent(neighbor, new_cost):
            # Keep the cheapest parent; only use the pythagorean tiebreaker between
            # equally cheap routes. (Previously the tiebreaker could swap a diagonal
            # step for an orthogonal two-step detour, so enemies walked L-shapes.)
            if neighbor not in came_from or new_cost < parent_cost[neighbor]:
                came_from[neighbor] = current
                parent_cost[neighbor] = new_cost
            elif tiebreaker_target is not None and new_cost == parent_cost[neighbor]:
                current_parent = came_from[neighbor]
                current_dist = math.sqrt((current_parent.x - tiebreaker_target.x) ** 2 + (current_parent.y - tiebreaker_target.y) ** 2)
                new_dist = math.sqrt((current.x - tiebreaker_target.x) ** 2 + (current.y - tiebreaker_target.y) ** 2)
                if new_dist < current_dist:
                    came_from[neighbor] = current
        while queue:
            current, cost = queue.pop(0)
            if current in visited:
                continue
            visited[current] = cost
            if max_distance is not None and cost > max_distance:
                continue
            if target is not None and current == target:
                break
            for neighbor in self.get_horver_neighbors(current):
                if (
                    neighbor not in visited
                    and (neighbor == target or not any(figure.blocks(impassible_types) for figure in self.cell_contents[neighbor.y][neighbor.x]))
                ):
                    queue.append((neighbor, cost + 1))
                    _set_parent(neighbor, cost + 1)
            for neighbor in self.get_diag_neighbors(current):
                can_move, _ = self.can_move_diagonal(current, neighbor, impassible_types)
                if (
                    neighbor not in visited
                    and can_move
                    and (neighbor == target or not any(figure.blocks(impassible_types) for figure in self.cell_contents[neighbor.y][neighbor.x]))
                ):
                    queue.append((neighbor, cost + 1.5))
                    _set_parent(neighbor, cost + 1.5)
        # Floor all costs to match D&D rounding
        costs = {coord: int(cost) for coord, cost in visited.items()}
        if return_paths:
            return costs, came_from
        return costs

    def bfs_with_hazards(self, start, impassible_types=None, max_distance=None, figure=None, valid_directions=None):
        """
        Enhanced BFS that tracks optimal paths considering both movement cost and hazard damage.
        Uses D&D movement rules: diagonal moves alternate between costing 1 and 2 move points.
        
        Args:
            start: Starting coordinates
            impassible_types: Set of FigureTypes that block movement
            max_distance: Maximum movement distance
            figure: The figure moving (used to determine hazard damage)
            valid_directions: Optional set of (dx, dy) tuples to restrict movement directions
            
        Returns:
            dict mapping each reachable coord to:
            {
                'move_cost': int,        # Movement points needed
                'hazard_damage': int,    # Elemental damage from hazards (e.g., lava)
                'path': [Coords],        # List of coordinates from start to destination (inclusive)
            }
        """
        if impassible_types is None:
            impassible_types = set()
        
        # Track ALL Pareto-optimal paths to each square
        # Each square maps to a list of non-dominated (move_cost, hazard_damage, next_diag_expensive, path) tuples
        pareto_paths = {}  # coord -> [(cost, hazard, next_diag_expensive, path), ...]
        
        # Priority queue: (hazard_damage, move_cost, counter, current_pos, path, next_diag_expensive)
        # pareto_paths entries are (move_cost, hazard_damage, next_diag_expensive, path)
        import heapq
        counter = 0
        queue = [(0, 0, counter, start, [start], False)]
        
        while queue:
            current_hazard, current_cost, _, current, path, next_diag_expensive = heapq.heappop(queue)
            
            # Skip if this destination exceeds max distance
            if max_distance is not None and current_cost > max_distance:
                continue
            
            # Check if this path is dominated by existing paths to this square.
            # A path's state is (cost, hazard, next_diag_expensive): an existing path only
            # dominates if it is no worse in all three, since one whose next diagonal is
            # cheap can still reach squares (or avoid lava) that this one can't.
            if current in pareto_paths:
                dominated = False
                for existing_cost, existing_hazard, existing_expensive, _ in pareto_paths[current]:
                    if (existing_cost <= current_cost and existing_hazard <= current_hazard
                            and existing_expensive <= next_diag_expensive):
                        # This path is dominated, skip it
                        dominated = True
                        break
                if dominated:
                    continue
                
                # Remove any existing paths that this path dominates
                pareto_paths[current] = [
                    (c, h, e, p) for c, h, e, p in pareto_paths[current]
                    if not (current_cost <= c and current_hazard <= h and next_diag_expensive <= e)
                ]
            else:
                pareto_paths[current] = []
            
            # Add this path to the Pareto set
            pareto_paths[current].append((current_cost, current_hazard, next_diag_expensive, path.copy()))
            
            # Don't expand further if we've hit max distance
            if max_distance is not None and current_cost >= max_distance:
                continue
            
            # Explore horizontal/vertical neighbors (always cost 1, don't affect diagonal counter)
            for neighbor in self.get_horver_neighbors(current):
                # Check if this direction is allowed
                if valid_directions is not None:
                    dx = neighbor.x - current.x
                    dy = neighbor.y - current.y
                    if (dx, dy) not in valid_directions:
                        continue
                
                if not any(fig.blocks(impassible_types) for fig in self.cell_contents[neighbor.y][neighbor.x]):
                    new_cost = current_cost + 1
                    new_hazard = current_hazard + self._get_hazard_damage(neighbor, figure)
                    new_path = path + [neighbor]
                    counter += 1
                    # Horizontal/vertical moves don't change the diagonal cost alternation
                    heapq.heappush(queue, (new_hazard, new_cost, counter, neighbor, new_path, next_diag_expensive))
            
            # Explore diagonal neighbors (alternate between cost 1 and 2)
            for neighbor in self.get_diag_neighbors(current):
                # Check if this direction is allowed
                if valid_directions is not None:
                    dx = neighbor.x - current.x
                    dy = neighbor.y - current.y
                    if (dx, dy) not in valid_directions:
                        continue
                
                can_move, crossing_hazard = self.can_move_diagonal(current, neighbor, impassible_types)
                if (can_move and
                    not any(fig.blocks(impassible_types) for fig in self.cell_contents[neighbor.y][neighbor.x])):
                    # D&D rules: first diagonal costs 1, second costs 2, third costs 1, etc.
                    diag_cost = 2 if next_diag_expensive else 1
                    new_cost = current_cost + diag_cost
                    # Add hazard from destination square AND from crossing diagonal
                    new_hazard = current_hazard + self._get_hazard_damage(neighbor, figure) + crossing_hazard
                    new_path = path + [neighbor]
                    counter += 1
                    # Toggle the diagonal cost for the next diagonal move
                    heapq.heappush(queue, (new_hazard, new_cost, counter, neighbor, new_path, not next_diag_expensive))
        
        # Convert Pareto paths to the expected return format
        # For each square, choose the "best" path: the least hazard damage among the paths
        # that fit in max_distance (all of these do), then the lowest cost. A hero with the
        # movement to walk around lava goes around it rather than through it.
        best_paths = {}
        for coord, paths in pareto_paths.items():
            cost, hazard, _, path = min(paths, key=lambda p: (p[1], p[0]))  # (hazard, cost)
            best_paths[coord] = {
                'move_cost': cost,
                'hazard_damage': hazard,
                'path': path
            }
        
        return best_paths
    
    def _get_hazard_damage(self, coords, figure):
        """
        Calculate hazard damage for a figure moving into a square.
        Checks all figures in the square for their hazard_damage property.
        """
        total_damage = 0
        for fig in self.cell_contents[coords.y][coords.x]:
            total_damage += fig.hazard_damage
        return total_damage

    def squares_within_distance(self, pos1, impassible_types, distance):
        costs = self.bfs(pos1, impassible_types, max_distance=distance)
        return {coord for coord, cost in costs.items() if cost <= distance}

    def squares_within_cone(self, origin, target, distance, impassible_types=None, angle_threshold = math.sqrt(2) / 2):
        dx = target.x - origin.x
        dy = target.y - origin.y
        hypot = math.sqrt(dx**2 + dy**2)
        dx, dy = (dx / hypot, dy / hypot)  # Normalize the direction vector

        # distance None: out to the edge of the board. The origin can then be between squares (center_of).
        in_range = self.squares if distance is None else self.squares_within_distance(origin, impassible_types, distance)
        cone_squares = set()
        for square in in_range:
            if square == origin:
                continue
            v_x, v_y = square.x - origin.x, square.y - origin.y
            hypot = math.sqrt(v_x**2 + v_y**2)
            v_x, v_y = (v_x / hypot, v_y / hypot) # should never be 0
            dot = dx * v_x + dy * v_y
            if dot >= angle_threshold - 1e-9:
                cone_squares.add(square)
        return cone_squares

    def distance_between(self, pos1, pos2, impassible_types=None):
        if not impassible_types:
            # With nothing blocking, the BFS below is pure grid geometry (diagonals
            # alternating 1 and 2), i.e. this closed form. Same answer, no BFS:
            # this is called per square when drawing e.g. the blizzard zone, which
            # made every animation-step snapshot slow. playtest/test_playtest.py
            # checks the two agree for every pair of squares.
            if not self.coords_in_bounds(pos2):
                return float('inf')
            dx, dy = abs(pos1.x - pos2.x), abs(pos1.y - pos2.y)
            return max(dx, dy) + min(dx, dy) // 2
        visited = self.bfs(pos1, impassible_types, target=pos2)
        return visited.get(pos2, float('inf'))
    
    def move_away_squares(self, fleeing_figure, threat_figure, max_distance=None):
        """
        Returns all squares where fleeing_figure can move while fleeing from threat_figure.
        
        Fleeing logic: You can flee along any horizontal/vertical/diagonal direction within 
        45 degrees of 'directly away from the threat'. This gives 2-3 valid directions 
        depending on whether you're on a cardinal/diagonal line or not.
        
        Args:
            fleeing_figure: The figure trying to flee
            threat_figure: The figure being fled from
            
        Returns:
            dict mapping Coords to path info (same format as bfs_with_hazards):
            {
                coords: {
                    'move_cost': int,
                    'hazard_damage': int,
                    'path': [Coords]
                }
            }
        """
        flee_pos = fleeing_figure.position
        threat_pos = threat_figure.position
        
        # Calculate direction vector from threat to fleeing figure
        dx = flee_pos.x - threat_pos.x
        dy = flee_pos.y - threat_pos.y
        
        if dx == 0 and dy == 0:
            return {}  # Can't flee if on same square
        
        # The 8 possible movement directions (dx, dy)
        directions = [
            (1, 0),   # E
            (1, 1),   # NE
            (0, 1),   # N
            (-1, 1),  # NW
            (-1, 0),  # W
            (-1, -1), # SW
            (0, -1),  # S
            (1, -1)   # SE
        ]
        
        # Calculate which directions are valid for fleeing
        import math
        valid_directions = []
        for dir_dx, dir_dy in directions:
            dot_product = dir_dx * dx + dir_dy * dy
            
            if dot_product > 0:
                away_magnitude = math.sqrt(dx*dx + dy*dy)
                dir_magnitude = math.sqrt(dir_dx*dir_dx + dir_dy*dir_dy)
                cos_angle = dot_product / (away_magnitude * dir_magnitude)
                
                # cos(45°) ≈ 0.707, so accept directions within 45 degrees
                if cos_angle >= 0.707:
                    valid_directions.append((dir_dx, dir_dy))
        
        # Use existing BFS with direction filter
        all_paths = self.bfs_with_hazards(
            start=flee_pos,
            impassible_types={FigureType.HERO, FigureType.BOSS, FigureType.MINION, FigureType.OBSTACLE},
            max_distance=fleeing_figure.move if max_distance is None else max_distance,
            figure=fleeing_figure,
            valid_directions=set(valid_directions)
        )
        
        # Remove starting position from results
        if flee_pos in all_paths:
            del all_paths[flee_pos]
        
        return all_paths
    
    def knock_back(self, figure, knockback_origin, knockback_distance):
        if figure not in self.figures:  # e.g. killed by Biting Cold during the hit that knocks it back
            return
        # Determine direction vector (dx, dy)
        dx = figure.position.x - knockback_origin.x
        dy = figure.position.y - knockback_origin.y
        if dx == 0 and dy == 0:
            raise(Exception("Cannot knock back figure from its own position"))

        remaining_distance = knockback_distance
        diagonal_move_expensive = False
        collided = False
        while remaining_distance > 0 and not collided:
            valid_knockbacks = []
            if dx != 0 and dy != 0 and (remaining_distance > 1 or (not diagonal_move_expensive)):
                valid_knockbacks.append((1 if dx > 0 else -1, 1 if dy > 0 else -1))  # Diagonal move
            if abs(dx) > abs(dy) or (abs(dx) == abs(dy) and diagonal_move_expensive and remaining_distance == 1):
                valid_knockbacks.append((1 if dx > 0 else -1, 0))
            if abs(dy) > abs(dx) or (abs(dx) == abs(dy) and diagonal_move_expensive and remaining_distance == 1):
                valid_knockbacks.append((0, 1 if dy > 0 else -1))
            if not valid_knockbacks:
                raise ValueError("No valid knockback directions found")
            
            knockback = random.choice(valid_knockbacks)
            knockback_dx = knockback[0]
            knockback_dy = knockback[1]


            new_x = figure.position.x + knockback_dx
            new_y = figure.position.y + knockback_dy
            new_coords = Coords(new_x, new_y)


            # Check map bounds
            if not self.coords_in_bounds(new_coords):
                collided = True
            else:
                # Check for impassible terrain or figures
                # you can move through an ally but not knockback through them
                impassible_types = {FigureType.OBSTACLE, FigureType.HERO, FigureType.BOSS, FigureType.MINION}
                if any(f.blocks(impassible_types) for f in self.cell_contents[new_y][new_x]):
                    collided = True
            
            if not collided:
                self.move_figure(figure, new_coords)
                move_cost = 1
                if knockback_dx != 0 and knockback_dy != 0:
                    if diagonal_move_expensive:
                        move_cost = 2
                        diagonal_move_expensive = False
                    else:
                        diagonal_move_expensive = True
                remaining_distance -= move_cost

        # If not moved full distance, take damage for each remaining step
        if remaining_distance > 0:
            figure.take_damage(physical_damage=remaining_distance, elemental_damage=0, damage_source="Knockback collision")

    def deal_damage(self, source, target, physical_damage, elemental_damage, reduce_health=True):
        if (isinstance(source, Figure) and source is not target and source in self.positions
                and source.figure_type in (FigureType.HERO, FigureType.BOSS, FigureType.MINION)
                and (physical_damage or elemental_damage)):
            combat_trace.record('attack', source=source, target=target,
                                physical=physical_damage, elemental=elemental_damage)
        damage_taken = target.take_damage(physical_damage, elemental_damage, damage_source=source, reduce_health=reduce_health)
        return damage_taken

    def activations(self, team=None):
        """How many heroes have activated this round, which is what the next one costs. With two
        players each has a team, which counts separately (Hero.team; None in a one-player fight)."""
        return self.heroes_activated if team is None else self.team_activations.get(team, 0)

    def count_activation(self, team=None):
        self.heroes_activated += 1
        if team is not None:
            self.team_activations[team] = self.activations(team) + 1

    def begin_hero_turn(self):
        self.events.trigger(GameEvent.HERO_TURN_START)
        self.heroes_activated = 0
        self.team_activations = {}
        with combat_trace.simultaneous():
            for hero_figure in self.get_figures_by_type(FigureType.HERO):
                hero_figure.hero.reset_turn()
                self.events.trigger(GameEvent.START_FIGURE_ACTION, figure=hero_figure)
    
    def end_hero_turn(self):
        with combat_trace.simultaneous():
            for hero_figure in self.get_figures_by_type(FigureType.HERO):
                self.events.trigger(GameEvent.END_FIGURE_ACTION, figure=hero_figure)
        self.events.trigger(GameEvent.HERO_TURN_END)

    def execute_boss_turn(self):
        combat_trace.record('banner', text='Enemy turn')
        self.events.trigger(GameEvent.BOSS_TURN_START)
        with combat_trace.simultaneous():
            for figure in self.get_figures_by_type([FigureType.BOSS, FigureType.MINION]):
                self.events.trigger(GameEvent.START_FIGURE_ACTION, figure=figure)

        self.encounter.perform_boss_turn()
        if not self.encounter.turn_paused:
            self.finish_boss_turn()

    def finish_boss_turn(self):
        """The end of the enemy turn. An encounter that paused its turn for a player's choice
        (EncounterBase.turn_paused) calls this once the turn is over."""
        with combat_trace.simultaneous():
            for figure in self.get_figures_by_type([FigureType.BOSS, FigureType.MINION]):
                self.events.trigger(GameEvent.END_FIGURE_ACTION, figure=figure)
        self.events.trigger(GameEvent.BOSS_TURN_END)
        
        # Increment round counter at the end of boss turn
        self.current_round += 1