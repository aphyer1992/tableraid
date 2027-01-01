"""
Headless playtest harness: drives a GameSession without the web UI, so fights
can be played by scripted strategies or an LLM and summarised for balance work.

The interface is deliberately tiny so any kind of player can sit on top of it:

    game = PlaytestGame('sael', ['Warrior', 'Priest', 'Mage'], seed=1)
    while not game.over:
        actions = game.legal_actions()          # list[Action], each with a human label
        game.apply(pick_one(actions))           # same flow as clicking in the UI
    game.result                                 # 'victory' | 'defeat' | 'timeout' | 'error'

Every decision point the web UI has (place a hero, activate, move, attack,
cast an ability with X energy, pick a cell for a pending interaction, cancel,
end turn) is exposed as an Action, and nothing else is: the harness goes
through GameSession's own action_* methods, so a playtest exercises exactly the
code paths a human game does (including any bugs in them).

Games are deterministic given (encounter, party, items, seed, action list),
which is what lets `playtest.interactive` save a game as a short JSON file and
replay it, and lets any interesting game be re-run exactly.
"""

import contextlib
import io
import os
import random
import sys
import traceback
from dataclasses import dataclass, field

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from api.game_session import GameSession, ENCOUNTER_REGISTRY, _resolve_display_names  # noqa: E402
from figure import FigureType  # noqa: E402
from game_targeting import TargetingContext  # noqa: E402

DEFAULT_MAX_ROUNDS = 60
ENEMY_TYPES = (FigureType.BOSS, FigureType.MINION)


class FastSession(GameSession):
    """GameSession without undo snapshots: playtests never undo (replays do
    that more cheaply), and a whole-fight pickle per click adds up over
    thousands of simulated games."""

    def _take_snapshot(self):
        return None

    def _push_undo(self, hero):
        self.undo_stack.append(None)  # a placeholder: GameSession pops one when an action is refused

    def _trim_undo_stack(self):
        pass


@dataclass(frozen=True)
class Action:
    """One thing the player can do right now. `key` is a stable string used for
    replays; `label` is what a human or LLM reads."""
    key: str
    label: str
    kind: str                 # place | activate | move | attack | cast | select | cancel | end_turn
    hero: str = None
    ability_index: int = None
    energy: int = None
    x: int = None
    y: int = None


@dataclass
class RoundRecord:
    round: int
    hero_actions: list = field(default_factory=list)   # labels, in order
    boss_card: str = None
    hp_before_boss: dict = field(default_factory=dict)
    hp_after_boss: dict = field(default_factory=dict)
    engine_output: list = field(default_factory=list)  # boss-turn prints, minus debug noise


class PlaytestGame:
    def __init__(self, encounter, party, seed=None, items=None, max_rounds=DEFAULT_MAX_ROUNDS,
                 verbose=False, fast_distance=None, log_dir=None, bonus_energy=0):
        """
        log_dir: if set (and the session supports game_log.py logging), also write the
                 full JSON-lines game log there, for review_log.py
        encounter: registry id ('sael', 'como', 'across')
        party: list of archetype names, duplicates allowed (['Priest', 'Priest', 'Warrior'])
        items: optional {display_name: [item_id, ...]} applied as in a campaign fight
               (display names are auto-numbered: 'Priest', 'Priest 2', ...)
        bonus_energy: playtest handicap, not a game rule. N bonus energy per round:
               during the hero turn the player may N times pick a living hero to gain
               1 energy (capped at max energy) with the 'bonus:<Hero>' action.
        """
        self.encounter_id = encounter.lower()
        if self.encounter_id not in ENCOUNTER_REGISTRY:
            raise ValueError(f"Unknown encounter {encounter!r}; available: {sorted(ENCOUNTER_REGISTRY)}")
        self.party = list(party)
        self.items = dict(items or {})
        self.seed = seed if seed is not None else random.randrange(2 ** 31)
        self.max_rounds = max_rounds
        self.verbose = verbose
        self.bonus_energy = int(bonus_energy or 0)
        self.bonus_used = 0        # bonus energy handed out this round

        self.history = []          # action keys applied, in order (replay script)
        self.rounds = []           # RoundRecord per round
        self.result = None         # victory | defeat | timeout | error
        self.error = None          # traceback text if the engine raised
        self.last_output = []      # engine prints from the most recent action
        self.false_victories = 0   # see _undo_false_gauntlet_victory
        self.undos = 0
        self._round_start_index = 0

        random.seed(self.seed)
        self.session = FastSession()
        if hasattr(self.session, 'log_dir'):
            self.session.log_dir = log_dir  # None = in-memory only (session.game_log.entries)
        with self._capture():
            # pass the seed through: GameSession.start reseeds the RNG itself (for replays)
            self.session.start(self.encounter_id, _resolve_display_names(self.party), seed=self.seed)
            if self.items:
                from items import get_item
                for display_name, item_ids in self.items.items():
                    hero = self.session._get_hero(display_name)
                    for item_id in item_ids:
                        get_item(item_id).apply(hero, self.session.map)
        self._new_round_record()

    # ------------------------------------------------------------------
    # Convenience accessors
    # ------------------------------------------------------------------

    @property
    def map(self):
        return self.session.map

    @property
    def heroes(self):
        return self.session.heroes

    @property
    def pending(self):
        return self.session.controller.pending_interaction

    @property
    def phase(self):
        return self.session.phase

    @property
    def round(self):
        return self.map.current_round

    @property
    def over(self):
        return self.result is not None

    def hero_alive(self, hero):
        return hero.figure in self.map.positions

    def living_heroes(self):
        return [h for h in self.heroes if self.hero_alive(h)]

    def enemies(self):
        return [f for f in self.map.figures if f.figure_type in ENEMY_TYPES]

    def bosses(self):
        return self.map.get_figures_by_type(FigureType.BOSS)

    def hero_by_name(self, name):
        return self.session._get_hero(name)

    # ------------------------------------------------------------------
    # Legal actions
    # ------------------------------------------------------------------

    def legal_actions(self):
        if self.over:
            return []
        if self.phase == 'placement':
            hero = self.session.placement_queue[0]
            return [Action(f"place:{c.x},{c.y}", f"Place {hero.name} at ({c.x},{c.y})", 'place',
                           hero=hero.name, x=c.x, y=c.y)
                    for c in self.session.placement_zone]
        if self.phase == 'enemy_turn' and self.pending is not None:
            # An enemy effect (Comorragh's Visage of Terror) wants a forced choice
            # before the next hero turn starts; it can't be cancelled.
            pi = self.pending
            paths = pi.get('move_paths') or {}
            return [Action(f"flee:{c['x']},{c['y']}",
                           f"{pi.get('message') or pi['type']} -> ({c['x']},{c['y']}) "
                           f"[cost {paths.get('%d,%d' % (c['x'], c['y']), {}).get('move_cost', '?')}]",
                           'flee', x=c['x'], y=c['y'])
                    for c in pi['valid_choices']]
        if self.phase != 'hero_turn':
            return []

        if self.pending is not None:
            return self._pending_actions()

        actions = []
        if self.phase == 'hero_turn' and self.bonus_used < self.bonus_energy:
            for hero in self.living_heroes():
                if hero.current_energy < hero.max_energy:
                    actions.append(Action(f"bonus:{hero.name}",
                                          f"Handicap: give {hero.name} +1 energy (has {hero.current_energy}; "
                                          f"{self.bonus_energy - self.bonus_used} bonus left this round)",
                                          'bonus', hero=hero.name))
        cost = self.map.heroes_activated
        for hero in self.living_heroes():
            name = hero.name
            if not hero.activated:
                if hero.can_activate and hero.current_energy >= cost:
                    actions.append(Action(f"activate:{name}",
                                          f"Activate {name} (costs {cost} energy, has {hero.current_energy})",
                                          'activate', hero=name))
            else:
                if hero.move_available:
                    actions.append(Action(f"move:{name}", f"{name}: basic move (up to {hero.figure.move})",
                                          'move', hero=name))
                if hero.attack_available and hero.get_valid_attack_targets(hero.archetype['attack_range']):
                    dmg = _dmg_text(hero.archetype['physical_dmg'], hero.archetype['elemental_dmg'])
                    actions.append(Action(f"attack:{name}",
                                          f"{name}: basic attack ({dmg}, range {hero.archetype['attack_range']})",
                                          'attack', hero=name))
            for idx, ability in enumerate(hero.abilities):
                if not ability.is_castable():
                    continue
                base = ability.effective_cost()
                # For X-cost abilities the action's `energy` is X; the energy paid
                # is ability.cost_for_x(X) (less than X under Mana Storm Potion).
                spends = range(ability.min_x(), ability.max_x() + 1) if ability.variable_cost else [base]
                for energy in spends:
                    x_text = f" with X={energy}" if ability.variable_cost else ""
                    paid = ability.cost_for_x(energy) if ability.variable_cost else energy
                    actions.append(Action(
                        f"cast:{name}:{idx}:{energy}",
                        f"{name}: cast {ability.name}{x_text} ({paid} energy) - {ability.description}",
                        'cast', hero=name, ability_index=idx, energy=energy))
        if self._undoable_count():
            actions.append(Action("undo", "Undo your last action this round (like the game's Undo: "
                                          "dice already rolled are not re-rolled)", 'undo'))
        actions.append(Action("end_turn", "End the hero turn (boss acts)", 'end_turn'))
        return actions

    def _undoable_count(self):
        """How many trailing history entries the last undoable action spans
        (the action plus any cell selections it led to), limited to this round."""
        start = self._round_start_index
        i = len(self.history)
        while i > start and self.history[i - 1].split(':')[0] in ('select', 'flee'):
            i -= 1
        if i <= start:
            return 0
        return len(self.history) - (i - 1)

    def undo(self):
        """Rebuild the game without the last action this round. Replays from the
        seed, so every die rolled before that action comes out the same."""
        n = self._undoable_count()
        if not n:
            raise ValueError("Nothing to undo this round")
        self._rebuild(self.history[:-n])
        self.undos += 1

    def _cancel_action(self):
        """Cancel an action at its first choice. The session would restore a snapshot, which
        FastSession doesn't take, so replay up to just before the action (always the last one)."""
        self._rebuild(self.history[:-1])

    def _rebuild(self, history):
        """Become the game that `history` leads to."""
        rebuilt = replay(self.encounter_id, self.party, self.seed, history, items=self.items,
                         max_rounds=self.max_rounds, bonus_energy=self.bonus_energy)
        undos, verbose = self.undos, self.verbose
        self.__dict__.update(rebuilt.__dict__)
        self.undos, self.verbose = undos, verbose

    def _pending_actions(self):
        pi = self.pending
        kind = pi['type']
        actions = []
        for choice in pi['valid_choices']:
            x, y = choice['x'], choice['y']
            if kind == 'hero_move':
                info = pi.get('move_paths', {}).get(f"{x},{y}", {})
                hazard = info.get('hazard_damage', 0)
                hz = f", passes {hazard} hazard dmg" if hazard else ""
                label = f"{pi.get('hero_name', '')} moves to ({x},{y}) [cost {info.get('move_cost', 0)}{hz}]"
            else:
                label = f"Choose ({x},{y}): {self._describe_cell(x, y)}"
            actions.append(Action(f"select:{x},{y}", label, 'select', x=x, y=y))
        if pi.get('cancellable') is not False:
            actions.append(Action("cancel", "Cancel this action (refunds it)", 'cancel'))
        return actions

    def _describe_cell(self, x, y):
        figs = [f for f in self.map.cell_contents[y][x] if f.figure_type != FigureType.MARKER]
        if not figs:
            return "empty"
        return ", ".join(f"{f.name} {f.current_health}/{f.max_health}hp" for f in figs)

    # ------------------------------------------------------------------
    # Applying actions
    # ------------------------------------------------------------------

    def apply(self, action):
        """Apply an Action (or its key). Returns the list of engine print lines."""
        key = action.key if isinstance(action, Action) else action
        legal = {a.key: a for a in self.legal_actions()}
        if key not in legal:
            raise ValueError(f"Illegal action {key!r} (phase={self.phase})")
        action = legal[key]
        if action.kind == 'undo':
            self.undo()
            return []
        if action.kind == 'cancel' and self.pending.get('undo'):
            self._cancel_action()
            return []
        self.history.append(key)
        record = self.rounds[-1]
        if action.kind != 'end_turn':
            record.hero_actions.append(action.label)

        s = self.session
        try:
            with self._capture():
                if action.kind == 'place':
                    s.action_place_hero(action.x, action.y)
                elif action.kind == 'activate':
                    s.action_activate_hero(action.hero)
                elif action.kind == 'move':
                    s.action_basic_move(action.hero)
                elif action.kind == 'attack':
                    s.action_basic_attack(action.hero)
                elif action.kind == 'cast':
                    s.action_cast_ability(action.hero, action.ability_index, action.energy)
                elif action.kind == 'select':
                    s.action_select(action.x, action.y)
                elif action.kind == 'cancel':
                    s.action_cancel()
                elif action.kind == 'bonus':
                    hero = self.hero_by_name(action.hero)
                    hero.gain_energy(1)
                    self.bonus_used += 1
                elif action.kind == 'end_turn':
                    self._end_turn(record)
                elif action.kind == 'flee':
                    s.action_select(action.x, action.y)
        except Exception:
            # Only legal actions get here, so any exception (ValueError included)
            # is an engine bug: stop the game and keep the traceback for the report.
            self._fail(traceback.format_exc())

        if action.kind == 'flee' and self.phase == 'hero_turn' and self.map.current_round != record.round:
            self._new_round_record()
        if action.kind in ('place', 'flee') and self.phase == 'hero_turn':
            self._round_start_index = len(self.history)  # placement / enemy-turn choices can't be undone
        self._undo_false_gauntlet_victory()
        self._check_over()
        return self.last_output

    def _undo_false_gauntlet_victory(self):
        """WORKAROUND for a game bug, not a rule: GameSession declares victory as
        soon as a figure is removed while no BOSS is on the map, which is always
        true during Across the Wall's gauntlet phase (the boss spawns later). Until
        the session gets a real win condition, keep playing in that case."""
        enc = self.map.encounter
        if (self.phase == 'game_over' and not self.bosses() and self.living_heroes()
                and getattr(enc, 'phase', None) == 'GAUNTLET'):
            self.session.phase = 'hero_turn'
            self.false_victories += 1

    def _end_turn(self, record):
        record.hp_before_boss = self.hp_table()
        record.boss_card = self._current_card_name()
        self.session.action_end_turn()
        record.hp_after_boss = self.hp_table()
        record.engine_output = list(self.last_output)
        if self.phase != 'game_over' and self.map.current_round != record.round:  # else it's paused for a choice
            self._new_round_record()

    def _new_round_record(self):
        self.rounds.append(RoundRecord(round=self.map.current_round))
        self._round_start_index = len(self.history)
        self.bonus_used = 0

    def _current_card_name(self):
        card = getattr(self.map.encounter, 'next_card', None)
        return card.get('name') if isinstance(card, dict) else None

    def _fail(self, message):
        self.result = 'error'
        self.error = message

    def _check_over(self):
        if self.result is not None:
            return
        if self.phase == 'game_over':
            self.result = 'victory' if not self.bosses() else 'defeat'
            if not self.living_heroes():
                self.result = 'defeat'
        elif self.phase == 'hero_turn' and self.map.current_round > self.max_rounds:
            self.result = 'timeout'

    @contextlib.contextmanager
    def _capture(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            try:
                yield
            finally:
                pass
        lines = [ln for ln in buf.getvalue().splitlines()
                 if ln.strip() and not ln.startswith('DEBUG') and not ln.startswith('Defense roll')]
        self.last_output = lines
        if self.verbose:
            for ln in lines:
                print("   |", ln)

    # ------------------------------------------------------------------
    # State summaries
    # ------------------------------------------------------------------

    def hp_table(self):
        table = {}
        for h in self.heroes:
            table[h.name] = h.figure.current_health if self.hero_alive(h) else 0
        for f in self.enemies():
            table[f"{f.name}#{f.id}"] = f.current_health
        return table

    def summary(self):
        """Compact per-game stats for batch analysis."""
        boss_hp = sum(b.current_health for b in self.bosses())
        boss_max = sum(b.max_health for b in self.bosses()) or 1
        return {
            'encounter': self.encounter_id,
            'party': '+'.join(self.party),
            'seed': self.seed,
            'bonus_energy': self.bonus_energy,
            'result': self.result,
            'rounds': self.map.current_round - (0 if self.result == 'victory' else 1),
            'heroes_alive': len(self.living_heroes()),
            'hero_hp_left': sum(h.figure.current_health for h in self.living_heroes()),
            'hero_hp_max': sum(h.figure.max_health for h in self.heroes),
            'boss_hp_left': boss_hp,
            'boss_hp_frac': round(boss_hp / boss_max, 3),
            'first_hero_death_round': self._first_death_round(),
            'undos': self.undos,
            'error': (self.error or '').strip().splitlines()[-1] if self.error else None,
        }

    def _first_death_round(self):
        names = [h.name for h in self.heroes]
        for rec in self.rounds:
            after = rec.hp_after_boss or {}
            if any(after.get(n, 1) == 0 for n in names):
                return rec.round
        return None

    def describe(self, include_rules=False):
        """Text view of the whole state, written for an LLM (or a human in a terminal)."""
        m = self.map
        lines = [f"=== {m.encounter.name} | Round {m.current_round} | phase: {self.phase} ==="]
        for item in m.encounter.get_boss_display_info():
            name = item.get('name', '')
            lines.append(f"Boss card/info: {name}: {item.get('text', '')}")
        lines.append("")
        lines.append(self.ascii_map())
        lines.append("")
        lines.append("Heroes (defense: a d6 roll >= the stat blocks 1 damage, so LOWER defense is better):")
        for h in self.heroes:
            f = h.figure
            if not self.hero_alive(h):
                lines.append(f"  {h.name}: {'not placed yet' if self.phase == 'placement' else 'DEAD'}")
                continue
            state = "activated" if h.activated else ("can't activate" if not h.can_activate else "not activated")
            extras = []
            if h.activated:
                extras.append(f"move {'available' if h.move_available else 'used'}")
                extras.append(f"attack {'available' if h.attack_available else 'used'}")
            lines.append(
                f"  {h.name} @({f.position.x},{f.position.y}) HP {f.current_health}/{f.max_health} "
                f"energy {h.current_energy}/{h.max_energy} def P{f.effective_physical_def}/E{f.effective_elemental_def} "
                f"move {f.move} range {h.archetype['attack_range']} "
                f"dmg {_dmg_text(h.archetype['physical_dmg'], h.archetype['elemental_dmg'])} "
                f"[{state}{'; ' + ', '.join(extras) if extras else ''}]{_status_text(f)}")
        lines.append(f"Next activation costs {m.heroes_activated} energy.")
        if self.bonus_energy:
            lines.append(f"Handicap: {self.bonus_energy - self.bonus_used} of {self.bonus_energy} bonus energy left this round (bonus:<Hero>).")
        lines.append("")
        lines.append("Enemies:")
        for f in self.enemies():
            tgt = '' if f.targeting_parameters.get(TargetingContext.ENEMY_TARGETABLE, True) else ' UNTARGETABLE'
            lines.append(
                f"  {f.name}#{f.id} ({f.figure_type.value}) @({f.position.x},{f.position.y}) "
                f"HP {f.current_health}/{f.max_health} def P{f.effective_physical_def}/E{f.effective_elemental_def} "
                f"move {f.move} range {f.attack_range} dmg {_dmg_text(f.physical_dmg, f.elemental_dmg)}"
                f"{tgt}{_status_text(f)}")
        markers = [f for f in m.figures if f.figure_type in (FigureType.MARKER, FigureType.OBSTACLE)]
        if markers:
            lines.append("Terrain/markers: " + "; ".join(
                f"{f.name}@({f.position.x},{f.position.y})"
                + (f" hazard {f.hazard_damage}" if getattr(f, 'hazard_damage', 0) else "")
                for f in markers))
        if self.pending is not None:
            lines.append("")
            lines.append(f"PENDING: {self.pending['type']} - choose one of the listed cells.")
        return "\n".join(lines)

    def ascii_map(self):
        """y=0 (the hero deployment rows) is printed at the bottom."""
        m = self.map
        legend = {}
        rows = []
        for y in reversed(range(m.height)):
            row = [f"{y:2d} "]
            for x in range(m.width):
                contents = m.cell_contents[y][x]
                solid = [f for f in contents if f.figure_type != FigureType.MARKER]
                marks = [f for f in contents if f.figure_type == FigureType.MARKER]
                if solid:
                    f = solid[0]
                    sym = _symbol(f)
                    legend[sym] = f.name
                elif marks:
                    sym = '~' if any(getattr(mk, 'hazard_damage', 0) for mk in marks) else '*'
                    legend[sym] = '/'.join(sorted({mk.name for mk in marks}))
                else:
                    sym = '.'
                row.append(f"{sym:>3}")
            rows.append("".join(row))
        rows.append("   " + "".join(f"{x:>3}" for x in range(m.width)))
        rows.append("Legend: " + ", ".join(f"{k}={v}" for k, v in sorted(legend.items())))
        return "\n".join(rows)

    def round_log_text(self, last_n=None):
        recs = self.rounds if last_n is None else self.rounds[-last_n:]
        out = []
        for rec in recs:
            if not rec.hero_actions and not rec.boss_card:
                continue
            out.append(f"Round {rec.round}:")
            for a in rec.hero_actions:
                out.append(f"  hero: {a}")
            if rec.boss_card or rec.hp_after_boss:
                out.append(f"  boss card: {rec.boss_card}")
                changes = []
                for k in sorted(set(rec.hp_before_boss) | set(rec.hp_after_boss)):
                    b, a = rec.hp_before_boss.get(k), rec.hp_after_boss.get(k)
                    if b != a:
                        changes.append(f"{k} {b if b is not None else '-'}->{a if a is not None else 'gone'}")
                if changes:
                    out.append("  boss turn HP changes: " + ", ".join(changes))
                for ln in rec.engine_output[:12]:
                    out.append(f"    | {ln}")
        return "\n".join(out)


def _dmg_text(phys, elem):
    parts = []
    if phys:
        parts.append(f"{phys}P")
    if elem:
        parts.append(f"{elem}E")
    return "+".join(parts) or "0"


def _status_text(figure):
    bits = [f"{k}{v}" for k, v in figure.conditions.items() if v]
    bits += [f"{k}={v}" for k, v in figure.active_effects.items()
             if not str(k).startswith('_') and v not in (None, 0, False)]
    return f" status: {', '.join(bits)}" if bits else ""


def _symbol(figure):
    if figure.figure_type == FigureType.HERO:
        name = figure.name
        sym = name[:2]
        if name[-1].isdigit():
            sym += name[-1]
        return sym
    if figure.figure_type == FigureType.BOSS:
        return 'B'
    if figure.figure_type == FigureType.OBSTACLE:
        return '#'
    return 'm' + str(figure.id % 10)


def replay(encounter, party, seed, history, items=None, max_rounds=DEFAULT_MAX_ROUNDS, bonus_energy=0):
    """Rebuild a game exactly by re-applying its action keys."""
    game = PlaytestGame(encounter, party, seed=seed, items=items, max_rounds=max_rounds,
                        bonus_energy=bonus_energy)
    for key in history:
        game.apply(key)
    return game


def play(game, agent, max_decisions=20000):
    """Run a game to completion with an agent (anything with choose(game, actions) -> Action)."""
    decisions = 0
    while not game.over and decisions < max_decisions:
        actions = game.legal_actions()
        if not actions:
            game._fail(f"No legal actions in phase {game.phase}")
            break
        game.apply(agent.choose(game, actions))
        decisions += 1
    if not game.over:
        game._fail("Decision limit reached (agent probably looping)")
    return game
