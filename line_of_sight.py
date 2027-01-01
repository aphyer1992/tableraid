"""
Line of sight / "first thing in the way" geometry for the grid.

A line runs between the *centres* of two squares. A square is on the line if
the line passes through its interior; a line that only grazes a square's
corner (e.g. a perfect diagonal slipping between two diagonal neighbours)
does NOT count as passing through either of them. That is the permissive
reading: two figures standing diagonally next to each other don't block a
shot that runs exactly between them. Whether corners should block is an open
design question (see docs/ENCOUNTER_DESIGNS.md, Aveliss); flip it by passing
corners_block=True.

First used by Aveliss's Death Bolt ("hits the first figure on the way"), but
nothing here is encounter-specific.
"""

import math

from coords import Coords
from figure import FigureType

# How far inside a square's edge the line must pass to count as crossing it.
# Small, so a line that misses a corner by a hair still counts.
_EPS = 1e-6

DEFAULT_BLOCKING_TYPES = (FigureType.HERO, FigureType.BOSS, FigureType.MINION, FigureType.OBSTACLE)


def _segment_enters_box(ax, ay, bx, by, x0, y0, x1, y1):
    """Liang-Barsky: the parameter t in [0, 1] at which segment a->b first enters
    the open box (x0,y0)-(x1,y1), or None if it misses it."""
    dx, dy = bx - ax, by - ay
    t_enter, t_exit = 0.0, 1.0
    for p, q in ((-dx, ax - x0), (dx, x1 - ax), (-dy, ay - y0), (dy, y1 - ay)):
        if p == 0:
            if q <= 0:
                return None  # parallel to this edge and outside (or exactly on it)
            continue
        t = q / p
        if p < 0:
            t_enter = max(t_enter, t)
        else:
            t_exit = min(t_exit, t)
        if t_enter >= t_exit:
            return None
    return t_enter


def squares_on_line(origin, target, corners_block=False):
    """Squares the line from origin's centre to target's centre passes through,
    in order from origin to target, NOT including origin itself but including
    target. corners_block=True also counts squares the line only touches at a
    corner (both diagonal neighbours of a perfect diagonal step).
    origin can be between squares (Map.center_of a 2x2 figure): the squares around it count."""
    if origin == target:
        return []
    shrink = -_EPS if corners_block else _EPS  # grow the boxes slightly to catch corner touches
    hits = []
    for x in range(math.floor(min(origin.x, target.x)), math.ceil(max(origin.x, target.x)) + 1):
        for y in range(math.floor(min(origin.y, target.y)), math.ceil(max(origin.y, target.y)) + 1):
            square = Coords(x, y)
            if square == origin:
                continue
            t = _segment_enters_box(origin.x, origin.y, target.x, target.y,
                                    x - 0.5 + shrink, y - 0.5 + shrink, x + 0.5 - shrink, y + 0.5 - shrink)
            if t is not None:
                hits.append((t, square))
    hits.sort(key=lambda h: (h[0], h[1].x, h[1].y))
    return [square for _, square in hits]


def figures_on_line(game_map, origin, target, blocking_types=DEFAULT_BLOCKING_TYPES, ignore=(), corners_block=False):
    """Figures of blocking_types standing on the line origin->target (target square
    included), nearest first. Figures on the origin square, and anything in
    `ignore`, are skipped."""
    found = []
    for square in squares_on_line(origin, target, corners_block=corners_block):
        if not game_map.coords_in_bounds(square):
            continue
        for figure in game_map.get_square_contents(square):
            if figure.figure_type in blocking_types and figure not in ignore:
                found.append(figure)
    return found


def first_figure_on_line(game_map, origin, target, blocking_types=DEFAULT_BLOCKING_TYPES, ignore=(), corners_block=False):
    """The first figure a projectile from origin toward target would hit, or None."""
    found = figures_on_line(game_map, origin, target, blocking_types, ignore, corners_block)
    return found[0] if found else None


def has_line_of_sight(game_map, origin, target, blocking_types=DEFAULT_BLOCKING_TYPES, ignore=(), corners_block=False):
    """True if nothing of blocking_types stands strictly between origin and target
    (whatever is on the target square itself doesn't block its own sight line)."""
    squares = squares_on_line(origin, target, corners_block=corners_block)[:-1]  # drop target square
    for square in squares:
        if not game_map.coords_in_bounds(square):
            continue
        if any(f.figure_type in blocking_types and f not in ignore for f in game_map.get_square_contents(square)):
            return False
    return True
