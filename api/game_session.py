"""
GameSession manages the full lifecycle of one game instance.
It owns the Map, Hero list, GameController, and exposes action methods
that the FastAPI routes call.
"""

import combat_trace
import contextlib
import io
import sys
import os
import random
import functools
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from map import Map
from figure import FigureType
from encounters.encounter_base import EncounterBase
from heroes.hero import Hero
from heroes.hero_archetypes import hero_archetypes
from game_state_snapshot import GameStateSnapshot
from coords import Coords
from game_events import GameEvent

from api.game_controller import GameController
from game_log import attach_game_log, logged_action

MAX_HERO_NAME = 16


def hero_name(custom: str, archetype: str, taken) -> str:
    """What to call a hero: the name the player chose, tidied, or its class if that's blank. Everything
    refers to a hero by name, so one that's already in `taken` gets a number ('Mage 2')."""
    custom = ' '.join(word for word in (custom or '').split() if word.isprintable())[:MAX_HERO_NAME].strip()
    base = name = custom or archetype
    taken = {t.casefold() for t in taken}
    number = 1
    while name.casefold() in taken:
        number += 1
        name = f'{base} {number}'
    return name


def _resolve_display_names(archetype_names: list[str], custom_names: list[str] = None) -> list[tuple[str, str]]:
    """Name a party: ['Mage','Rogue','Mage'] → [('Mage','Mage'),('Rogue','Rogue'),('Mage','Mage 2')]
    custom_names, if given, has the name the player chose for each hero, or ''."""
    if custom_names is None:
        custom_names = [''] * len(archetype_names)
    if len(custom_names) != len(archetype_names):
        raise ValueError("Need one name per hero (it can be blank)")
    result = []
    for archetype, custom in zip(archetype_names, custom_names):
        result.append((archetype, hero_name(custom, archetype, [name for _, name in result])))
    return result

def _with_pets(heroes: list[Hero]) -> list[Hero]:
    """Add each hero's pets (archetype 'pet', e.g. the Warlock's Voidwalker) right after
    their owner, so they're placed next and listed under them. A pet is named after
    its archetype, or "<owner>'s <pet>" if there's more than one of that pet."""
    pet_counts = {}
    for h in heroes:
        if h.archetype.get('pet'):
            pet_counts[h.archetype['pet']['name']] = pet_counts.get(h.archetype['pet']['name'], 0) + 1
    result = []
    for h in heroes:
        result.append(h)
        pet_arch = h.archetype.get('pet')
        if pet_arch:
            name = pet_arch['name'] if pet_counts[pet_arch['name']] == 1 else f"{h.name}'s {pet_arch['name']}"
            pet = Hero(pet_arch, name_override=name)
            pet.make_pet_of(h)
            pet.team = h.team
            result.append(pet)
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
try:
    from encounters.encounter_smite import EncounterSmite
    ENCOUNTER_REGISTRY['smite'] = EncounterSmite
except Exception:
    pass
try:
    from encounters.encounter_darkstar import EncounterDarkstar
    ENCOUNTER_REGISTRY['darkstar'] = EncounterDarkstar
except Exception:
    pass
# Placeholder scaffolding for campaign fights 3 and 4 (PLACEHOLDER = True on the
# class): playable from single-encounter mode, skipped by campaign runs until finished.
try:
    from encounters.encounter_ramparts import EncounterRamparts
    ENCOUNTER_REGISTRY['ramparts'] = EncounterRamparts
except Exception:
    pass
try:
    from encounters.encounter_aveliss import EncounterAveliss
    ENCOUNTER_REGISTRY['aveliss'] = EncounterAveliss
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

MAX_PARTY_SIZE = EncounterBase.PARTY_SIZE  # a campaign party; each encounter can set its own PARTY_SIZE

UNDO_STACK_MAX = 30  # defensive cap only; a round realistically pushes well under this

# After the boss is beaten the party may keep fighting for damage milestones: every
# OVERTIME_MILESTONE_STEP of damage past 0 health (e.g. 150, 200, ... for a 100 HP boss).
OVERTIME_MILESTONE_STEP = 50
# In a two-player fight it's a part of the boss's health instead: every quarter of it.
DUO_MILESTONES_PER_HEALTH_BAR = 4


class GameSession:
    def __init__(self, allow_overtime: bool = False):
        self.map = None
        self.players = 1  # 2 in a two-player fight (EncounterBase.DUO_MODES), run by api/duo.py
        self.heroes = []
        self.controller = None
        self.undo_stack: list[GameStateSnapshot] = []  # [0] is always the round-start baseline
        self.placement_queue = []
        self.placement_zone = []  # valid coords for hero placement
        self.placements = []  # (hero name, team, Coords, snapshot from just before), until round 2
        self.phase = 'idle'  # idle | placement | hero_turn | enemy_turn | victory | game_over
        self.log_messages = []
        # Overtime: when on, beating the boss pauses the fight in phase 'victory' so the player
        # can end it (action_end_fight) or keep fighting (action_continue_fight) for damage
        # milestones. Off by default so headless callers (playtest sim) still end at the kill.
        self.allow_overtime = allow_overtime
        self.victory = False         # the boss has been beaten (stays True through overtime)
        self.overtime = False        # the player chose to keep fighting after the victory
        self._phase_before_victory = None
        self.game_log = None  # set by start(); see game_log.py
        self.log_dir = DEFAULT_LOG_DIR

    # -------------------------------------------------------------------------
    # Setup
    # -------------------------------------------------------------------------

    def start(self, encounter_name: str, hero_specs: list[tuple[str, str]], seed: int = None,
              mode: str = 'normal'):
        """Initialise a new game. hero_specs is a list of (archetype_name, display_name) tuples.
        mode is the encounter's difficulty ('normal' / 'heroic', see EncounterBase.MODES).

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
        encounter_class = ENCOUNTER_REGISTRY[encounter_name]
        duo = mode in encounter_class.DUO_MODES
        if duo and len(hero_specs) != 2 * encounter_class.DUO_PARTY_SIZE:
            raise ValueError(f"Each player needs {encounter_class.DUO_PARTY_SIZE} heroes")
        if not duo and len(hero_specs) > encounter_class.PARTY_SIZE:
            raise ValueError(f"At most {encounter_class.PARTY_SIZE} heroes can fight")

        selected_specs = [(archetype_by_name[arch], disp) for arch, disp in hero_specs]

        self.rng_seed = seed if seed is not None else random.SystemRandom().randrange(2 ** 32)
        random.seed(self.rng_seed)  # before the encounter is built: it shuffles its deck
        if mode not in encounter_class.MODES + encounter_class.DUO_MODES:
            raise ValueError(f"{get_encounter_display_name(encounter_name)} has no {mode} mode")
        self.mode = mode
        self.encounter_id = encounter_name
        encounter = encounter_class(mode=mode)
        self.map = Map(encounter)
        self.heroes = [Hero(arch, name_override=disp) for arch, disp in selected_specs]
        self.players = 2 if duo else 1
        if duo:  # the first player's party comes first
            for i, hero in enumerate(self.heroes):
                hero.team = i // encounter_class.DUO_PARTY_SIZE
        self.heroes = _with_pets(self.heroes)
        names = [h.name.casefold() for h in self.heroes]
        clash = next((h.name for h in self.heroes if h.is_pet and names.count(h.name.casefold()) > 1), None)
        if clash:
            raise ValueError(f"{clash} is a pet's name in this fight. Choose another name for your hero.")
        self.controller = GameController(self.map, self.heroes)

        # Expose controller as map.ui so encounter card effects can call it
        self.map.ui = self.controller

        # Run passive ability setups (after figure is on map, so we do this after placement)
        self.placement_zone = [Coords(x, y) for (x, y) in encounter.get_deployment_zone()]
        self.placement_queue = list(self.heroes)
        if len(self.placement_queue) > len(self.placement_zone):
            raise ValueError("There isn't room for that many heroes and pets. Pick fewer Warlocks.")
        for hero in self.heroes:
            self.map.combat_meter.register_hero(hero.figure)
        self.phase = 'placement'
        mode_note = f" ({mode})" if mode != 'normal' else ''
        self.log_messages = [f"Game started: {encounter_name.capitalize()}{mode_note}. Place your heroes."]

        # Check win/loss after any figure is removed from the map
        def _on_figure_removed(**kwargs):
            if self.phase == 'game_over':
                return
            bosses = self.map.get_figures_by_type(FigureType.BOSS)
            # Pets (the Warlock's Voidwalker) don't keep a fight going on their own
            heroes_alive = [f for f in self.map.get_figures_by_type(FigureType.HERO) if not f.hero.is_pet]
            if not bosses:
                self.victory = True
                self.phase = 'game_over'
                self.log_messages.append("Victory! All bosses defeated.")
            elif not heroes_alive:
                self.phase = 'game_over'
                if self.victory:
                    self.log_messages.append(
                        f"All heroes have fallen. Fight over: {self.boss_damage()} damage dealt "
                        f"(milestone {self.damage_milestone()}).")
                else:
                    self.log_messages.append("Defeat. All heroes have fallen.")

        # Boss beaten with overtime allowed (see Figure.lose_health): it stays on the board
        def _on_boss_defeated(**kwargs):
            if self.victory or self.phase == 'game_over':
                return  # already won: overtime damage just keeps counting
            bosses = self.map.get_figures_by_type(FigureType.BOSS)
            if not all(b.get_effect('overtime') for b in bosses):
                return
            self.victory = True
            self._phase_before_victory = self.phase
            self.phase = 'victory'
            self.log_messages.append(
                f"Victory! {', '.join(b.name for b in bosses)} defeated. End the fight, or keep "
                f"fighting for {self.next_damage_milestone()}+ damage.")

        self.map.boss_overtime_enabled = self.allow_overtime
        self.map.events.register(GameEvent.FIGURE_REMOVED, _on_figure_removed)
        self.map.events.register(GameEvent.BOSS_DEFEATED, _on_boss_defeated)

        log_dir = None if (self.log_dir or '').lower() == 'off' else self.log_dir
        attach_game_log(self, encounter_name, hero_specs, log_dir=log_dir)
        self.rng_state = random.getstate()  # this fight's own RNG stream, see _rng_isolated

    # -------------------------------------------------------------------------
    # Overtime (keep fighting after the boss is beaten)
    # -------------------------------------------------------------------------

    def boss_damage(self) -> int:
        """Most damage the bosses have taken this fight (net of healing, peak reached)."""
        if self.map is None:
            return 0
        return sum(b.get_effect('peak_damage', 0) for b in self.map.get_figures_by_type(FigureType.BOSS))

    def boss_max_health(self) -> int:
        if self.map is None:
            return 0
        return sum(b.max_health for b in self.map.get_figures_by_type(FigureType.BOSS))

    def milestone_step(self) -> int:
        """How much more damage each milestone after the kill takes."""
        if self.players == 2:
            return max(1, round(self.boss_max_health() / DUO_MILESTONES_PER_HEALTH_BAR))
        return OVERTIME_MILESTONE_STEP

    def damage_milestone(self) -> int:
        """Highest milestone reached: the boss's max health, then every
        milestone_step() beyond it. 0 if the boss hasn't been beaten."""
        base = self.boss_max_health()
        dealt = self.boss_damage()
        if not self.victory or dealt < base:
            return 0
        step = self.milestone_step()
        return base + (dealt - base) // step * step

    def next_damage_milestone(self) -> int:
        reached = self.damage_milestone()
        return reached + self.milestone_step() if reached else self.boss_max_health()

    def fight_result(self) -> dict:
        return {
            'victory': self.victory,
            'overtime': self.overtime,
            'awaiting_choice': self.phase == 'victory',
            'boss_damage': self.boss_damage(),
            'boss_max_health': self.boss_max_health(),
            'milestone': self.damage_milestone(),
            'next_milestone': self.next_damage_milestone(),
        }

    @logged_action
    def action_continue_fight(self):
        """After a victory, keep fighting to push the damage milestone higher."""
        if self.phase != 'victory':
            raise ValueError("No victory to continue from")
        self.overtime = True
        self.phase = self._phase_before_victory or 'hero_turn'
        if self.phase not in ('hero_turn', 'enemy_turn'):
            self.phase = 'hero_turn'
        self.log_messages.append(
            f"Overtime! {self.boss_damage()} damage so far — next milestone {self.next_damage_milestone()}.")

    @logged_action
    def action_end_fight(self):
        """End a won fight now (at the victory pause, or any time during overtime)."""
        if not self.victory or self.phase == 'game_over':
            raise ValueError("Can only end the fight after a victory")
        if self.controller.pending_interaction is not None:
            self.controller.pending_interaction = None
        self.phase = 'game_over'
        msg = f"Fight over: {self.boss_damage()} damage dealt (milestone {self.damage_milestone()})."
        self.log_messages.append(msg)
        if self.game_log is not None:
            self.game_log.end_fight('victory', damage=self.boss_damage(), milestone=self.damage_milestone())

    def start_simple(self, encounter_name: str, hero_names: list[str], mode: str = 'normal',
                     items: list[list[str]] = None, names: list[str] = None):
        """Convenience wrapper: accepts a plain list of archetype names, auto-numbers duplicates.
        items, if given, is one list of item ids per hero (same order as hero_names); a hero
        uses one per slot, the last one listed. names: see _resolve_display_names."""
        from items import active_item_ids
        specs = _resolve_display_names(hero_names, names)
        if items is not None and len(items) != len(specs):
            raise ValueError("Need one item list per hero")
        self.start(encounter_name, specs, mode=mode)
        for (_, display_name), item_ids in zip(specs, items or []):
            if item_ids:
                try:
                    active = active_item_ids(item_ids)
                except KeyError as e:
                    raise ValueError(str(e))
                self.equip_items(display_name, active)

    def equip_items(self, hero_name: str, item_ids: list[str]):
        """Apply items to a hero at the start of a fight (before placement), give the
        item actives (e.g. Storm's Eye) number hotkeys 1, 2, 3... in item order, and
        log them so a replay can re-equip the same items. Doesn't enforce one item per slot:
        callers do, so fights logged before that rule still replay."""
        from items import get_item
        try:
            items = [get_item(i) for i in item_ids]
        except KeyError as e:
            raise ValueError(str(e))
        hero_obj = self._get_hero(hero_name)
        n_base_abilities = len(hero_obj.abilities)
        for item in items:
            item.apply(hero_obj, self.map)
            hero_obj.items.append(item)
        item_actives = [a for a in hero_obj.abilities[n_base_abilities:] if not a.passive and not a.hotkey]
        for number, ability in enumerate(item_actives, start=1):
            ability.hotkey = str(number)
        if self.game_log is not None:
            self.game_log.record('items', hero=hero_name, items=[i.name for i in items],
                                 item_ids=list(item_ids))

    # -------------------------------------------------------------------------
    # Actions
    # -------------------------------------------------------------------------

    @logged_action
    def action_place_hero(self, x: int, y: int, hero_name: str = None):
        """Place a hero at (x, y): the next in the placement queue unless hero_name says
        which (two players each work through their own heroes)."""
        if self.phase != 'placement':
            raise ValueError("Not in placement phase")
        coords = Coords(x, y)
        if coords not in self.placement_zone:
            raise ValueError("Invalid placement position")

        hero = next((h for h in self.placement_queue if hero_name in (None, h.name)), None)
        if hero is None:
            raise ValueError(f"{hero_name} isn't waiting to be placed")
        self._place(hero, coords)
        self.log_messages.append(f"Placed {hero.name} at ({x},{y})")

        if not self.placement_queue:
            self.phase = 'hero_turn'
            self.map.begin_hero_turn()
            self.undo_stack = [self._take_snapshot()]
            self.log_messages.append("All heroes placed. Hero turn begins!")

    def _place(self, hero, coords):
        before = self._take_snapshot()
        self.placement_queue.remove(hero)
        self.map.add_figure(hero.figure, coords)  # map.add_figure runs setup_routines for heroes
        self.placement_zone.remove(coords)
        self.placements.append((hero.name, hero.team, coords, before))

    def placement_to_undo(self, team: int = None):
        """Name of the hero whose placement Undo would take back now (the latest one, of that
        player's if `team` is given), or None. Placing the last hero starts the fight, so this
        is still possible in round 1 until someone acts."""
        if self.phase not in ('placement', 'hero_turn') or self.victory or len(self.undo_stack) > 1 \
                or self.controller.pending_interaction is not None:
            return None
        return next((name for name, t, _, _ in reversed(self.placements) if team in (None, t)), None)

    @logged_action
    def action_undo_placement(self, hero_name: str = None):
        """Take back the latest placement, or the named hero's. Heroes placed after that one stay
        where they are, so two players can each take back their own.
        Not part of action_undo: a fight logged before this existed can hold an 'undo' that was
        refused for having nothing to undo, and has to be refused again when it's replayed."""
        hero_name = hero_name or self.placement_to_undo()
        index = next((i for i, p in enumerate(self.placements) if p[0] == hero_name), None)
        if index is None or self.placement_to_undo() is None:
            raise ValueError("No hero placement to undo")
        later = self.placements[index + 1:]
        self._restore_snapshot(self.placements[index][3])
        del self.placements[index:]
        self.undo_stack = []
        self.phase = 'placement'
        if self.game_log is not None:
            self.game_log.phase = 'setup'
        for name, _, coords, _ in later:
            self._place(self._get_hero(name), coords)
        self.log_messages.append(f"Took back {hero_name}'s placement")

    def _hero_ready_to_act(self, hero_name: str) -> Hero:
        """The checks shared by every hero command (activate / move / attack / cast): it's the
        hero turn, nothing is waiting on a choice, and the hero is alive on the board.
        Raises ValueError before anything has changed; returns the hero."""
        if self.phase != 'hero_turn':
            raise ValueError("Not in hero turn")
        if self.controller.pending_interaction is not None:
            raise ValueError("Resolve or cancel the pending interaction first")
        hero = self._get_hero(hero_name)
        if not hero.on_board:
            raise ValueError(f"{hero_name} is dead")
        return hero

    @logged_action
    def action_activate_hero(self, hero_name: str):
        hero = self._hero_ready_to_act(hero_name)
        blocker = hero.activation_blocker()
        if blocker is not None:
            raise ValueError(blocker)
        self._push_undo(hero)
        if not hero.activate():
            self.undo_stack.pop()  # no-op action; discard the wasted snapshot
            raise ValueError(f"Cannot activate {hero_name}")
        self.log_messages.append(f"{hero_name} activated (cost {hero.last_activation_cost} energy)")

    @logged_action
    def action_basic_move(self, hero_name: str):
        """Initiate basic movement for a hero (consumes move_available)."""
        hero = self._hero_ready_to_act(hero_name)
        if not hero.move_available:
            raise ValueError(f"{hero_name} has no move available")
        self._push_undo(hero)
        hero.move_available = False
        self.controller.hero_move(hero)
        if self.controller.pending_interaction is not None:
            self.controller.pending_interaction['undo'] = True  # see action_cancel
        self.log_messages.append(f"{hero_name} choosing move destination")

    @logged_action
    def action_basic_attack(self, hero_name: str):
        """Initiate basic attack for a hero (consumes attack_available)."""
        hero = self._hero_ready_to_act(hero_name)
        if not hero.attack_available:
            raise ValueError(f"{hero_name} has no attack available")
        self._push_undo(hero)
        hero.attack_available = False
        self.controller.hero_attack(hero)
        if self.controller.pending_interaction is None:
            self.log_messages.append(f"{hero_name} basic attack: no valid targets")
        else:
            self.controller.pending_interaction['undo'] = True
            self.log_messages.append(f"{hero_name} choosing attack target")

    @logged_action
    def action_cast_ability(self, hero_name: str, ability_index: int, energy_amount: int = None):
        """Cast a hero ability."""
        hero = self._hero_ready_to_act(hero_name)
        if ability_index is None or ability_index < 0 or ability_index >= len(hero.abilities):
            raise ValueError("Invalid ability index")
        ability = hero.abilities[ability_index]
        if not ability.is_castable():
            raise ValueError(f"Ability '{ability.name}' is not castable right now")

        # For X-cost abilities `energy_amount` is X, the effect size the player picked;
        # the energy actually paid is X after cost modifiers (e.g. Mana Storm: X - 1).
        if ability.variable_cost:
            x_value = ability.min_x() if energy_amount is None else energy_amount
            if x_value < ability.min_x():
                raise ValueError(f"X must be at least {ability.min_x()}")
            energy_amount = ability.cost_for_x(x_value)
            if energy_amount > hero.current_energy:
                raise ValueError(f"X={x_value} costs {energy_amount} energy; "
                                 f"{hero.name} has {hero.current_energy}")
        else:
            energy_amount = ability.effective_cost()
            x_value = energy_amount

        self._push_undo(hero)
        hero.spend_energy(energy_amount)
        hero.energy_spent_abilities += energy_amount
        self.map.combat_meter.record_ability_energy(hero.figure, ability.name, energy_amount)
        if ability.move_cost:
            hero.move_available = False
        if ability.attack_cost:
            hero.attack_available = False
        ability.used = True

        # Call the effect function with the controller as ui
        with combat_trace.color(getattr(ability, 'color', None)):  # the ability's animation colour
            ability.effect_fn(hero.figure, x_value, ui=self.controller)
        energy_str = f" (X={x_value}, {energy_amount}⚡)" if ability.variable_cost else ""
        print(f"  {hero_name}: {ability.name}{energy_str}")
        if self.controller.pending_interaction is not None:
            self.controller.pending_interaction['undo'] = True
        self.log_messages.append(f"{hero_name} cast {ability.name}")

    @logged_action
    def action_select(self, x: int, y: int):
        """Resolve the current pending interaction by selecting cell (x, y)."""
        if self.phase == 'game_over':
            raise ValueError("The fight is over")
        if self.controller is None or self.controller.pending_interaction is None:
            raise ValueError("No pending interaction to resolve")
        in_enemy_turn = self.phase == 'enemy_turn'  # finishing it can win the fight (Burn on the boss)
        self.controller.resolve_selection(x, y)
        self.map.encounter.on_choice_resolved()
        self.log_messages.append(f"Selected ({x},{y})")
        if in_enemy_turn and (self.phase == 'game_over' or self.controller.pending_interaction is None):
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
        if self.phase == 'game_over':
            # The enemy turn ended the fight: there is no next round, and no going back into this one
            self.undo_stack = []
            self.placements = []
            return
        if self.phase == 'enemy_turn':
            self.phase = 'hero_turn'
        if self.phase == 'victory':
            self._phase_before_victory = 'hero_turn'
        self.map.begin_hero_turn()
        self.undo_stack = [self._take_snapshot()]
        self.placements = []
        self.log_messages.append(f"Round {self.map.current_round} begins")

    @logged_action
    def action_restart_round(self):
        """Restore game state to start of current round, discarding all undo history since."""
        if not self.undo_stack:
            raise ValueError("No snapshot available")
        if self.phase == 'enemy_turn':
            raise ValueError("Can't restart the round during the enemy turn")
        if self.phase in ('victory', 'game_over') and self.victory:
            raise ValueError("The fight is won: choose to end it or keep fighting")
        baseline = self.undo_stack[0]
        self._restore_snapshot(baseline)
        self.undo_stack = [baseline]
        self.controller.pending_interaction = None
        self.phase = 'hero_turn'
        self.log_messages.append(f"Round {self.map.current_round} restarted")

    @logged_action
    def action_undo(self):
        """Undo the most recent completed action, without discarding earlier ones this round."""
        if self.controller is not None and self.controller.pending_interaction is not None:
            raise ValueError("Resolve or cancel the pending interaction before undoing")
        if len(self.undo_stack) <= 1:
            raise ValueError("Nothing to undo this round")
        if self.phase in ('victory', 'game_over') and self.victory:
            raise ValueError("The fight is won: choose to end it or keep fighting")
        snapshot = self.undo_stack.pop()
        self._restore_snapshot(snapshot)
        self.phase = 'hero_turn'  # snapshots are only taken in it; matters when undoing a defeat
        self.log_messages.append("Action undone")

    @logged_action
    def action_cancel(self):
        """Back out of the current choice. At an action's first choice this puts the whole
        fight back to just before the action (energy, conditions, stats, everything), so
        nothing it did up front (e.g. Shield Bash's shields) is kept. A later choice in the
        same action (Spirit Link's move, Hellchargers' attack) has no 'undo' mark: cancelling
        just declines that optional part, and Undo takes the whole action back."""
        pi = self.controller.pending_interaction if self.controller is not None else None
        if pi is None:
            return
        if pi.get('cancellable') is False:
            return  # forced choice (e.g. Visage of Terror's flee): it has to be made
        if pi.get('undo'):
            self._restore_snapshot(self.undo_stack.pop())
        self.controller.pending_interaction = None
        self.map.encounter.on_choice_resolved()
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
            {'map': self.map, 'heroes': self.heroes, 'controller': self.controller,
             'placement_queue': self.placement_queue, 'placement_zone': self.placement_zone},
            pinned=(self,),
        )

    def _restore_snapshot(self, snapshot: GameStateSnapshot):
        """Swap in a fresh copy of the snapshotted fight in place of the current one."""
        state = snapshot.restore()
        self.map = state['map']
        self.heroes = state['heroes']
        self.controller = state['controller']
        self.placement_queue = state['placement_queue']
        self.placement_zone = state['placement_zone']

    @contextlib.contextmanager
    def rehearsal(self):
        """Actions run inside this happen to a copy of the fight, dice included, and leave no
        trace: nothing is changed, logged or animated afterwards. api/duo.py uses it to find out
        what an action would ask the player without holding up the other one."""
        kept = {name: getattr(self, name) for name in
                ('map', 'heroes', 'controller', 'placement_queue', 'placement_zone', 'undo_stack', 'phase', 'log_messages', 'victory', 'overtime',
                 '_phase_before_victory', 'game_log', 'rng_state')}
        dice = random.getstate()
        self._restore_snapshot(self._take_snapshot())
        self.undo_stack, self.log_messages, self.game_log = list(self.undo_stack), list(self.log_messages), None
        try:
            with contextlib.redirect_stdout(io.StringIO()):  # the engine prints as it plays
                yield
        finally:
            for name, value in kept.items():
                setattr(self, name, value)
            random.setstate(dice)

    def _push_undo(self, hero):
        """Snapshot the fight just before one of this hero's actions."""
        snapshot = self._take_snapshot()
        snapshot.team = hero.team  # with two players, only the one who acted may undo it
        self.undo_stack.append(snapshot)
        self._trim_undo_stack()

    def _trim_undo_stack(self):
        """Cap undo history defensively, always keeping the round-start baseline at [0]."""
        if len(self.undo_stack) > UNDO_STACK_MAX:
            self.undo_stack = [self.undo_stack[0]] + self.undo_stack[-(UNDO_STACK_MAX - 1):]

    def get_encounters(self) -> list[dict]:
        return [{'id': k, 'name': get_encounter_display_name(k), 'modes': list(cls.MODES),
                 'party_size': cls.PARTY_SIZE, 'duo_party_size': cls.DUO_PARTY_SIZE, 'tutorial': cls.TUTORIAL,
                 'experimental': cls.EXPERIMENTAL, 'duo': bool(cls.DUO_MODES),
                 'suggested_party': list(cls.SUGGESTED_PARTY or [])}
                for k, cls in ENCOUNTER_REGISTRY.items()]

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

