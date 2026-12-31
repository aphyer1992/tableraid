"""
combat_trace: a tiny hook the engine calls at visually interesting moments
(defense dice, HP loss, healing, movement, attacks, spawns, boss card plays).

The engine never depends on who is listening. A listener (e.g. the web
session, which turns each record into an animation step for the frontend)
subscribes with `with recording(callback): ...` for the duration of one
action. Outside of a `recording` block `record()` is a no-op, so tests,
simulations and snapshot/restore are unaffected.

Listeners are kept in a ContextVar so concurrent requests (FastAPI runs sync
routes in a threadpool) never see each other's records.

Record kinds and their data (figures are passed as Figure objects; the
listener decides how to serialize them):
    'attack'  source, target, physical, elemental
    'aoe'     source, origin (Coords), radius (None = whole board), physical, elemental,
              optionally toward (Coords) + half_angle (degrees) for a cone,
              and waves (how many rings follow each other, default 1)
              (recorded inside the simultaneous() block of an area attack; the
              frontend draws an expanding ring instead of one streak per target)
    'line'    source, to (Coords), physical, elemental
              (a line attack, recorded inside its simultaneous() block: the
              frontend draws one attack streak from source to `to`, the far end
              of the line, instead of one streak per target)
    'defense' figure, rolls: [{'type': 'Physical'|'Elemental', 'roll', 'target', 'blocked'}]
    'hp'      figure, amount, source            (after health is reduced, before any death removal)
    'heal'    figure, amount                    (actual HP restored, after the heal)
              ('attack' and 'heal' also carry drawn_from (Coords) inside jumping_from())
    'move'    figure, path: [Coords, ...]       (after the figure is repositioned)
    'spawn'   figure                            (after a figure is added)
    'banner'  text                              (e.g. the boss card being played)

Simultaneous effects (an AOE hitting several heroes, every figure's Burn/Bleed
ticking at end of round) are wrapped in `with simultaneous(): ...`, which
brackets their records with 'group_start' / 'group_end' (nesting is allowed;
listeners should only close a group at the outermost end). The web frontend
plays a group as one beat: all attacks together, then all dice, then all HP.
"""

import contextvars
from contextlib import contextmanager

_listeners = contextvars.ContextVar('combat_trace_listeners', default=())
_color = contextvars.ContextVar('combat_trace_color', default=None)
_jump = contextvars.ContextVar('combat_trace_jump', default=None)


def record(kind, **data):
    listeners = _listeners.get()
    if listeners and 'color' not in data and _color.get() is not None:
        data['color'] = _color.get()  # the ability/card in effect (see color())
    if listeners and kind in ('attack', 'heal') and _jump.get() is not None:
        figure, origin = _jump.get()
        if data.get('source') is figure:
            data['drawn_from'] = origin  # see jumping_from()
    for listener in listeners:
        try:
            listener(kind, data)
        except Exception as e:  # a trace listener must never break the game
            print(f"combat_trace listener error on '{kind}': {e!r}")


def is_recording():
    return bool(_listeners.get())


@contextmanager
def recording(listener):
    token = _listeners.set(_listeners.get() + (listener,))
    try:
        yield
    finally:
        _listeners.reset(token)


@contextmanager
def simultaneous():
    """Mark the records made inside as happening at the same time."""
    record('group_start')
    try:
        yield
    finally:
        record('group_end')


def current_color():
    return _color.get()


@contextmanager
def color(value):
    """Records made inside carry `color` (a CSS colour, or {'physical': .., 'elemental': ..})
    unless they set their own: how an ability or boss card gives everything it does its
    colour. None leaves the current colour unchanged. See attack_colors.py."""
    if value is None:
        yield
        return
    token = _color.set(value)
    try:
        yield
    finally:
        _color.reset(token)


@contextmanager
def jumping_from(figure, origin):
    """Attacks and heals by `figure` made inside are drawn starting at `origin` (Coords)
    instead of at the figure: the second hit of an ability that jumps from its first target."""
    token = _jump.set((figure, origin))
    try:
        yield
    finally:
        _jump.reset(token)
