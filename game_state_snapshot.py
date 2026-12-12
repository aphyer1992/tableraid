"""
Whole-game-state snapshots for Undo and Restart Round.

Instead of hand-picking fields to save and restore, a snapshot copies the
entire live object graph reachable from the fight: the Map (figures,
positions, cells, EventManager and every registered listener), the encounter,
the Hero objects, the GameController, plus the global RNG state.

Restoring never mutates the live objects back into shape. It builds a *fresh*
copy of the saved graph and hands it back; the caller (GameSession) swaps it
in for the old one. That way:
  - figures that died this round come back (they're simply in the saved graph),
  - event listeners registered/deregistered this round are reverted too,
  - a snapshot can be restored any number of times (Restart Round twice).

Why not copy.deepcopy? It treats functions as atomic (and since 3.12 checks
that before any hook), so a copied EventManager would keep listener closures
whose cells still point at the *old* map/figures. Instead we pickle the graph
in memory with two hooks:
  - reducer_override: functions with closures/defaults/attributes are rebuilt
    from their code object plus *copied* closure cells, so they're rebound to
    the copied figures/map. (Cell contents are set after the function is
    memoized, so self-referencing closures work.)
  - persistent_id: things that must be shared by reference rather than
    copied (code objects, module globals, plain module-level functions, and
    any `pinned` objects such as GameSession) go into a side table instead of
    the byte stream.
Nothing here is ever written to disk or sent anywhere; pickle is just the
fastest stdlib graph copier with a hook for functions.
"""

import io
import pickle
import random
import sys
import types

_EMPTY_CELL = object()  # marker for a closure cell that hasn't been assigned yet


def _new_function(code, globals_dict, name, n_cells):
    cells = tuple(types.CellType() for _ in range(n_cells)) or None
    return types.FunctionType(code, globals_dict, name, None, cells)


def _set_function_state(fn, state):
    cell_values, defaults, kwdefaults, attrs, qualname, module, doc = state
    for cell, value in zip(fn.__closure__ or (), cell_values):
        if value is not _EMPTY_CELL:
            cell.cell_contents = value
    fn.__defaults__ = defaults
    fn.__kwdefaults__ = kwdefaults
    fn.__dict__.update(attrs)
    fn.__qualname__ = qualname
    fn.__module__ = module
    fn.__doc__ = doc
    return fn


def _cell_value(cell):
    try:
        return cell.cell_contents
    except ValueError:
        return _EMPTY_CELL


def _is_plain_function(fn):
    """A function with no per-instance state: safe (and cheaper) to share by reference."""
    return not fn.__closure__ and not fn.__defaults__ and not fn.__kwdefaults__ and not fn.__dict__


class _GraphPickler(pickle.Pickler):
    def __init__(self, file, refs, pinned_ids):
        super().__init__(file, protocol=pickle.HIGHEST_PROTOCOL)
        self._refs = refs          # side table: index -> object shared by reference
        self._ref_index = {}       # id(obj) -> index in refs
        self._pinned_ids = pinned_ids

    def _by_ref(self, obj):
        idx = self._ref_index.get(id(obj))
        if idx is None:
            idx = len(self._refs)
            self._refs.append(obj)
            self._ref_index[id(obj)] = idx
        return idx

    def persistent_id(self, obj):
        if id(obj) in self._pinned_ids:
            return self._by_ref(obj)
        t = type(obj)
        if t is types.CodeType or t is types.ModuleType:
            return self._by_ref(obj)
        if t is types.FunctionType and _is_plain_function(obj):
            return self._by_ref(obj)
        if t is dict:
            module = sys.modules.get(obj.get('__name__')) if '__name__' in obj else None
            if module is not None and module.__dict__ is obj:
                return self._by_ref(obj)  # a module's globals (a closure's __globals__)
        return None

    def reducer_override(self, obj):
        if type(obj) is types.FunctionType:
            n_cells = len(obj.__closure__ or ())
            state = (
                [_cell_value(c) for c in obj.__closure__ or ()],
                obj.__defaults__, obj.__kwdefaults__, obj.__dict__,
                obj.__qualname__, obj.__module__, obj.__doc__,
            )
            return (_new_function, (obj.__code__, obj.__globals__, obj.__name__, n_cells),
                    state, None, None, _set_function_state)
        return NotImplemented


class _GraphUnpickler(pickle.Unpickler):
    def __init__(self, file, refs):
        super().__init__(file)
        self._refs = refs

    def persistent_load(self, pid):
        return self._refs[pid]


def copy_graph(obj, pinned=()):
    """Return a deep copy of `obj` in which closures are rebound to the copied
    objects and `pinned` objects are shared rather than copied."""
    return _Frozen(obj, pinned).thaw()


class _Frozen:
    """An object graph frozen to bytes + a side table of by-reference objects."""

    def __init__(self, obj, pinned=()):
        self._refs = []
        buf = io.BytesIO()
        _GraphPickler(buf, self._refs, {id(p) for p in pinned}).dump(obj)
        self._data = buf.getvalue()

    def thaw(self):
        return _GraphUnpickler(io.BytesIO(self._data), self._refs).load()


class GameStateSnapshot:
    """A frozen copy of a fight's whole state, restorable any number of times.

    `state` is whatever root object(s) the caller wants saved, e.g. a dict
    {'map': ..., 'heroes': ..., 'controller': ...}. Everything reachable from
    it is copied except `pinned` objects (shared by reference) and code/
    module-level functions (immutable, shared).
    """

    def __init__(self, state, pinned=()):
        self.rng_state = random.getstate()
        self._frozen = _Frozen(state, pinned)

    def restore(self):
        """Reset the global RNG and return a fresh live copy of the saved state."""
        random.setstate(self.rng_state)
        return self._frozen.thaw()
