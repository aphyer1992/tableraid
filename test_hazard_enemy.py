"""
Test: hazard damage when moving to a destination that requires passing through
lava (directly or diagonally crossing) because an enemy blocks the clear path.

Grid layout (3x3 for isolation):
  (0,0)R  (1,0)O  (2,0)O
  (0,1)O  (1,1)L  (2,1)O
  (0,2)E  (1,2)D  (2,2)O

R=Rogue, O=Empty, L=Lava (hazard_damage=2), E=Enemy (impassible), D=Destination
With Move 2 the rogue cannot reach D without incurring lava damage.
"""

from map import Map
from figure import Figure, FigureType
from coords import Coords
from encounters.encounter_base import EncounterBase
from heroes.hero_archetypes import hero_archetypes
from heroes.hero import Hero


class HazardEnemyEncounter(EncounterBase):
    def setup_map(self, game_map):
        lava = Figure("LAVA", FigureType.MARKER, cell_color="#ff4500", hazard_damage=2)
        game_map.add_figure(lava, Coords(1, 1), on_occupied="colocate")
        enemy = Figure("Enemy", FigureType.MINION, health=10)
        game_map.add_figure(enemy, Coords(0, 2))

    def get_deployment_zone(self):
        return [Coords(x, y) for x in range(3) for y in range(3)]

    def get_map_dimensions(self):
        return (3, 3)


def run_test():
    game_map = Map(HazardEnemyEncounter())
    hero = Hero(hero_archetypes[2])  # Rogue
    game_map.add_figure(hero.figure, Coords(0, 0))

    print("Grid layout:")
    print("  (0,0)R  (1,0)O")
    print("  (0,1)O  (1,1)L")
    print("  (0,2)E  (1,2)D")
    print()

    move_info = hero.get_valid_move_destinations(2)

    print("Valid destinations with Move 2:")
    for coords, info in sorted(move_info.items(), key=lambda x: (x[0].x, x[0].y)):
        path_str = " -> ".join(f"({c.x},{c.y})" for c in info["path"])
        print(f"  ({coords.x},{coords.y}): cost={info['move_cost']}, "
              f"hazard={info['hazard_damage']}, path={path_str}")

    print()
    dest = Coords(1, 2)
    if dest not in move_info:
        print("FAIL: (1,2) is NOT reachable with Move 2!")
        return

    info = move_info[dest]
    print(f"Destination (1,2): cost={info['move_cost']}, hazard_damage={info['hazard_damage']}")
    path = info["path"]
    print(f"Path: {' -> '.join(f'({c.x},{c.y})' for c in path)}")

    # Manually replay the hazard calculation that move_figure will perform
    print()
    print("Replaying move_figure hazard calculation on stored path:")
    total_hazard = 0
    for i, step in enumerate(path[1:], start=1):
        dest_hazard = game_map._get_hazard_damage(step, hero.figure)
        prev = path[i - 1]
        dx = abs(step.x - prev.x)
        dy = abs(step.y - prev.y)
        diag_info = ""
        if dx == 1 and dy == 1:
            can, crossing = game_map.can_move_diagonal(prev, step, hero.figure.impassible_types)
            diag_info = f", diagonal crossing hazard={crossing}"
            total_hazard += crossing
        print(f"  step {i} ({step.x},{step.y}): dest_hazard={dest_hazard}{diag_info}")
        total_hazard += dest_hazard
    print(f"  => total hazard damage applied: {total_hazard}")

    lava_dmg = 2
    if total_hazard == lava_dmg:
        print(f"\nPASS: Rogue correctly takes {lava_dmg} hazard damage moving to (1,2).")
    else:
        print(f"\nFAIL: Expected hazard damage={lava_dmg}, got {total_hazard}.")
        print("      The stored path avoids lava even though all 2-move routes require it.")


if __name__ == "__main__":
    run_test()
