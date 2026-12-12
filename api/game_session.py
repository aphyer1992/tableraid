"""
GameSession manages the full lifecycle of one game instance.
It owns the Map, Hero list, GameController, and exposes action methods
that the FastAPI routes call.
"""

import sys
import os
import random
import functools
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from map import Map
from figure import FigureType
from heroes.hero import Hero
from heroes.hero_archetypes import hero_archetypes
from game_state_snapshot import GameStateSnapshot
from coords import Coords
from game_events import GameEvent

from api.game_controller import GameController
from game_log import attach_game_log, logged_action

def _resolve_display_names(archetype_names: list[str]) -> list[tuple[str, str]]:
    """Auto-number duplicate archetypes: ['Mage','Rogue','Mage'] → [('Mage','Mage'),('Rogue','Rogue'),('Mage','Mage 2')]"""
    from collections import Counter
    counts = Counter(archetype_names)
    seen = {}
    result = []
    for name in archetype_names:
        seen[name] = seen.get(name, 0) + 1
        suffix = '' if counts[name] == 1 or seen[name] == 1 else f' {seen[name]}'
        result.append((name, name + suffix))
    return result

# Available encounters by name
ENCOUNTER_REGISTRY = {}
try:
    from encounters.encounter_sael import EncounterSael
    ENCOUNTER_REGISTRY['sael'] = EncounterSael
except Exception:
    pass
try:
    from encounters.encounter_como import EncounterComo
    ENCOUNTER_REGISTRY['como'] = EncounterComo
except Exception:
    pass
try:
    from encounters.encounter_across import EncounterAcross
    ENCOUNTER_REGISTRY['across'] = EncounterAcross
except Exception:
    pass


def get_encounter_display_name(encounter_id: str) -> str:
    """The encounter's own display name (its `name` attribute), not a guess
    derived from its registry id. Falls back to a capitalized id for an
    unknown/unregistered encounter."""
    encounter_class = ENCOUNTER_REGISTRY.get(encounter_id)
    if not encounter_class:
        return encounter_id.capitalize()
    # Building an encounter shuffles its deck; don't let a display-name lookup
    # (called on every campaign response) disturb anyone's dice.
    state = random.getstate()
    try:
        return encounter_class().name
    finally:
        random.setstate(state)


# Where per-fight game logs (JSON lines, see game_log.py) are written. None = in-memory only
# (session.game_log.entries). api/main.py points this at logs/ for the web app;
# TABLERAID_LOG_DIR overrides it (set it to 'off' to disable files).
DEFAULT_LOG_DIR = os.environ.get('TABLERAID_LOG_DIR') or None

UNDO_STACK_MAX = 30  # defensive cap only; a round realistically pushes well under this


class GameSession:
    def __init__(self):
        self.map = None
        self.heroes = []
        self.controller = None
        self.undo_stack: list[GameStateSnapshot] = []  # [0] is always the round-start baseline
        self.placement_queue = []
        self.placement_zone = []  # valid coords for hero placement
        self.phase = 'idle'  # idle | placement | hero_turn | game_over
        self.log_messages = []
        self.game_log = None  # set by start(); see game_log.py
        self.log_dir = DEFAULT_LOG_DIR

    # -------------------------------------------------------------------------
    # Setup
    # -------------------------------------------------------------------------

    def start(self, encounter_name: str, hero_specs: list[tuple[str, str]], seed: int = None):
        """Initialise a new game. hero_specs is a list of (archetype_name, display_name) tuples.

        The RNG is seeded per fight (fresh random seed unless one is given) and the seed is
        written to the game log, so a log can be replayed exactly (api/replay.py)."""
        encounter_name = encounter_name.lower()
        if encounter_name not in ENCOUNTER_REGISTRY:
            raise ValueError(f"Unknown encounter '{encounter_name}'. Available: {list(ENCOUNTER_REGISTRY)}")

        archetype_by_name = {a['name']: a for a in hero_archetypes}
        missing = [arch for arch, _ in hero_specs if arch not in archetype_by_name]
        if missing:
            raise ValueError(f"Unknown hero class(es): {missing}")
        if not hero_specs:
            raise ValueError("No heroes selected")

        selected_specs = [(archetype_by_name[arch], disp) for arch, disp in hero_specs]

        self.rng_seed = seed if seed is not None else random.SystemRandom().randrange(2 ** 32)
        random.seed(self.rng_seed)  # before the encounter is built: it shuffles its deck
        encounter = ENCOUNTER_REGISTRY[encounter_name]()
        self.map = Map(encounter)
        self.heroes = [Hero(arch, name_override=disp) for arch, disp in selected_specs]
        self.controller = GameController(self.map, self.heroes)

        # Expose controller as map.ui so encounter card effects can call it
        self.map.ui = self.controller

        # Run passive ability setups (after figure is on map, so we do this after placement)
        self.placement_zone = [Coords(x, y) for (x, y) in encounter.get_deployment_zone()]
        self.placement_queue = list(self.heroes)
        self.phase = 'placement'
        self.log_messages = [f"Game started: {encounter_name}. Place your heroes."]

        # Check win/loss after any figure is removed from the map
        def _on_figure_removed(**kwargs):
            if self.phase == 'game_over':
                return
            bosses = self.map.get_figures_by_type(FigureType.BOSS)
            heroes_alive = self.map.get_figures_by_type(FigureType.HERO)
            if not bosses:
                self.phase = 'game_over'
                self.log_messages.append("Victory! All bosses defeated.")
            elif not heroes_alive:
                self.phase = 'game_over'
                self.log_messages.append("Defeat. All heroes have fallen.")

        self.map.events.register(GameEvent.FIGURE_REMOVED, _on_figure_removed)

        log_dir = None if (self.log_dir or '').lower() == 'off' else self.log_dir
        attach_game_log(self, encounter_name, hero_specs, log_dir=log_dir)
        self.rng_state = random.getstate()  # this fight's own RNG stream, see _rng_isolated

    def start_simple(self, encounter_name: str, hero_names: list[str]):
        """Convenience wrapper: accepts a plain list of archetype names, auto-numbers duplicates."""
        self.start(encounter_name, _resolve_display_names(hero_names))

    # -------------------------------------------------------------------------
    # Actions
    # -------------------------------------------------------------------------

    @logged_action
    def action_place_hero(self, x: int, y: int):
        """Place next hero in placement queue at (x, y)."""
        if self.phase != 'placement':
            raise ValueError("Not in placement phase")
        coords = Coords(x, y)
        if coords not in self.placement_zone:
            raise ValueError("Invalid placement position")

        hero = self.placement_queue.pop(0)
        self.map.add_figure(hero.figure, coords)  # map.add_figure runs setup_routines for heroes

        self.placement_zone.remove(coords)
        self.log_messages.append(f"Placed {hero.name} at ({x},{y})")

        if not self.placement_queue:
            self.phase = 'hero_turn'
            self.map.begin_hero_turn()
            self.undo_stack = [self._take_snapshot()]
            self.log_messages.append("All heroes placed. Hero turn begins!")

    @logged_action
    def action_activate_hero(self, hero_name: str):
        if self.controller.pending_interaction is not None:
            raise ValueError("Resolve or cancel the pending interaction first")
        hero = self._get_hero(hero_name)
        self.undo_stack.append(self._take_snapshot())
        if not hero.activate():
            self.undo_stack.pop()  # no-op action; discard the wasted snapshot
            raise ValueError(f"Cannot activate {hero_name}")
        self._trim_undo_stack()
        self.log_messages.append(f"{hero_name} activated (cost {self.map.heroes_activated - 1} energy)")

    @logged_action
    def action_basic_move(self, hero_name: str):
        """Initiate basic movement for a hero (consumes move_available)."""
        if self.controller.pending_interaction is not None:
            raise ValueError("Resolve or cancel the pending interaction first")
        hero = self._get_hero(hero_name)
        if not hero.move_available:
            raise ValueError(f"{hero_name} has no move available")
        self.undo_stack.append(self._take_snapshot())
        self._trim_undo_stack()
        hero.move_available = False
        self.controller.hero_move(hero)
        if self.controller.pending_interaction is not None:
            self.controller.pending_interaction['undo'] = {
                'hero_name': hero_name, 'restore_move': True,
            }
        self.log_messages.append(f"{hero_name} choosing move destination")

    @logged_action
    def action_basic_attack(self, hero_name: str):
        """Initiate basic attack for a hero (consumes attack_available)."""
        if self.controller.pending_interaction is not None:
            raise ValueError("Resolve or cancel the pending interaction first")
        hero = self._get_hero(hero_name)
        if not hero.attack_available:
            raise ValueError(f"{hero_name} has no attack available")
        self.undo_stack.append(self._take_snapshot())
        self._trim_undo_stack()
        hero.attack_available = False
        self.controller.hero_attack(hero)
        if self.controller.pending_interaction is None:
            self.log_messages.append(f"{hero_name} basic attack: no valid targets")
        else:
            self.controller.pending_interaction['undo'] = {
                'hero_name': hero_name, 'restore_attack': True,
            }
            self.log_messages.append(f"{hero_name} choosing attack target")

    @logged_action
    def action_cast_ability(self, hero_name: str, ability_index: int, energy_amount: int = None):
        """Cast a hero ability."""
        if self.controller.pending_interaction is not None:
            raise ValueError("Resolve or cancel the pending interaction first")
        hero = self._get_hero(hero_name)
        if ability_index < 0 or ability_index >= len(hero.abilities):
            raise ValueError("Invalid ability index")
        ability = hero.abilities[ability_index]
        if not ability.is_castable():
            raise ValueError(f"Ability '{ability.name}' is not castable right now")

        if energy_amount is None:
            energy_amount = ability.effective_cost()

        # Validate energy
        if ability.variable_cost:
            if energy_amount < ability.effective_cost():
                raise ValueError(f"Must spend at least {ability.effective_cost()} energy")
        else:
            energy_amount = ability.effective_cost()

        self.undo_stack.append(self._take_snapshot())
        self._trim_undo_stack()
        hero.spend_energy(energy_amount)
        hero.energy_spent_abilities += energy_amount
        move_consumed = ability.move_cost
        attack_consumed = ability.attack_cost
        if ability.move_cost:
            hero.move_available = False
        if ability.attack_cost:
            hero.attack_available = False
        ability.used = True

        # Capture any figure effects that the ability's effect_fn might consume
        pre_cast_combo_points = hero.figure.get_effect('combo_points')

        # Call the effect function with the controller as ui
        ability.effect_fn(hero.figure, energy_amount, ui=self.controller)
        energy_str = f" ({energy_amount}⚡)" if ability.variable_cost else ""
        print(f"  {hero_name}: {ability.name}{energy_str}")
        if self.controller.pending_interaction is not None:
            self.controller.pending_interaction['undo'] = {
                'hero_name': hero_name,
                'restore_energy': energy_amount,
                'restore_ability_idx': ability_index,
                'restore_move': move_consumed,
                'restore_attack': attack_consumed,
                'restore_combo_points': pre_cast_combo_points,
            }
        self.log_messages.append(f"{hero_name} cast {ability.name}")

    @logged_action
    def action_select(self, x: int, y: int):
        """Resolve the current pending interaction by selecting cell (x, y)."""
        if self.controller.pending_interaction is None:
            raise ValueError("No pending interaction to resolve")
        self.controller.resolve_selection(x, y)
        self.log_messages.append(f"Selected ({x},{y})")
        if (self.phase == 'enemy_turn' and self.controller.pending_interaction is None):
            self._start_next_round()  # the enemy turn's last choice is done

    @logged_action
    def action_end_turn(self):
        """End hero turn, run boss turn, begin next hero turn."""
        if self.phase != 'hero_turn':
            raise ValueError("Not in hero turn")
        if self.controller.pending_interaction is not None:
            raise ValueError("Resolve pending interaction first")
        self.map.end_hero_turn()
        self.map.execute_boss_turn()
        if self.controller.pending_interaction is not None and self.phase != 'game_over':
            # An enemy effect (e.g. Visage of Terror) is waiting on a player choice:
            # the next hero turn starts once it's resolved (see action_select).
            self.phase = 'enemy_turn'
            self.log_messages.append("Enemy turn: waiting for your choice")
            return
        self._start_next_round()

    def _start_next_round(self):
        if self.phase == 'enemy_turn':
            self.phase = 'hero_turn'
        self.map.begin_hero_turn()
        self.undo_stack = [self._take_snapshot()]
        self.log_messages.append(f"Round {self.map.current_round} begins")

    @logged_action
    def action_restart_round(self):
        """Restore game state to start of current round, discarding all undo history since."""
        if not self.undo_stack:
            raise ValueError("No snapshot available")
        baseline = self.undo_stack[0]
        self._restore_snapshot(baseline)
        self.undo_stack = [baseline]
        self.controller.pending_interaction = None
        self.phase = 'hero_turn'
        self.log_messages.append(f"Round {self.map.current_round} restarted")

    @logged_action
    def action_undo(self):
        """Undo the most recent completed action, without discarding earlier ones this round."""
        if self.controller.pending_interaction is not None:
            raise ValueError("Resolve or cancel the pending interaction before undoing")
        if len(self.undo_stack) <= 1:
            raise ValueError("Nothing to undo this round")
        snapshot = self.undo_stack.pop()
        self._restore_snapshot(snapshot)
        self.log_messages.append("Action undone")

    @logged_action
    def action_cancel(self):
        """Cancel the current pending interaction and undo the action that triggered it."""
        pi = self.controller.pending_interaction
        if pi is None:
            return
        if pi.get('cancellable') is False:
            return  # forced choice (e.g. Visage of Terror's flee): it has to be made
        undo = pi.get('undo', {})
        if undo:
            hero = self._get_hero(undo['hero_name'])
            if undo.get('restore_move'):
                hero.move_available = True
            if undo.get('restore_attack'):
                hero.attack_available = True
            restore_energy = undo.get('restore_energy', 0)
            if restore_energy:
                hero.gain_energy(restore_energy)
            idx = undo.get('restore_ability_idx')
            if idx is not None:
                hero.abilities[idx].used = False
            restore_combo_points = undo.get('restore_combo_points')
            if restore_combo_points is not None:
                hero.figure.add_effect('combo_points', restore_combo_points, overwrite=True)
        self.controller.pending_interaction = None
        self.log_messages.append("Action cancelled")

    # -------------------------------------------------------------------------
    # Helpers
    # -------------------------------------------------------------------------

    def _get_hero(self, hero_name: str) -> Hero:
        for h in self.heroes:
            if h.name == hero_name:
                return h
        raise ValueError(f"Hero '{hero_name}' not found")

    def _take_snapshot(self) -> GameStateSnapshot:
        """Deep-copy the whole fight (map, encounter, listeners, heroes, controller).
        The session itself is pinned: its FIGURE_REMOVED listener closes over `self`,
        and we want that closure to keep pointing at this live session, not a copy."""
        return GameStateSnapshot(
            {'map': self.map, 'heroes': self.heroes, 'controller': self.controller},
            pinned=(self,),
        )

    def _restore_snapshot(self, snapshot: GameStateSnapshot):
        """Swap in a fresh copy of the snapshotted fight in place of the current one."""
        state = snapshot.restore()
        self.map = state['map']
        self.heroes = state['heroes']
        self.controller = state['controller']

    def _trim_undo_stack(self):
        """Cap undo history defensively, always keeping the round-start baseline at [0]."""
        if len(self.undo_stack) > UNDO_STACK_MAX:
            self.undo_stack = [self.undo_stack[0]] + self.undo_stack[-(UNDO_STACK_MAX - 1):]

    def get_encounters(self) -> list[dict]:
        return [{'id': k, 'name': get_encounter_display_name(k)} for k in ENCOUNTER_REGISTRY]

    def get_hero_archetypes(self) -> list[str]:
        return [a['name'] for a in hero_archetypes]


def _rng_isolated(fn):
    """Run a GameSession action on the fight's own RNG stream (session.rng_state),
    swapping the global `random` state in for the action and back out after.

    Without this, anything else that touches `random` between two actions (another
    browser tab's fight, the campaign building an encounter for a display name,
    loot rolls) would shift this fight's dice, and a replay of its log
    (api/replay.py) would stop matching. Nested action calls reuse the outer swap."""
    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        if getattr(self, '_rng_active', False) or getattr(self, 'rng_state', None) is None:
            return fn(self, *args, **kwargs)
        outside = random.getstate()
        random.setstate(self.rng_state)
        self._rng_active = True
        try:
            return fn(self, *args, **kwargs)
        finally:
            self._rng_active = False
            self.rng_state = random.getstate()
            random.setstate(outside)
    return wrapper


for _name, _fn in list(vars(GameSession).items()):
    if _name.startswith('action_') and callable(_fn):
        setattr(GameSession, _name, _rng_isolated(_fn))

