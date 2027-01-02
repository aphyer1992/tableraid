"""
CampaignSession manages the multi-week campaign lifecycle.
It holds a roster of heroes that persist across weeks, tracks boss progress,
and owns a GameSession for the currently active fight.
"""

import uuid
import json
import base64
import random
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from api.game_session import GameSession, _resolve_display_names, hero_name, ENCOUNTER_REGISTRY, OVERTIME_MILESTONE_STEP, MAX_PARTY_SIZE
from api.replay import pack_replay
from encounters.encounter_base import DUO
from figure import FigureType
from items import active_item_ids

# hero_id in a loot assignment that throws the item away instead of giving it to anyone
DISCARD = 'discard'
from items.sael_items import ALL_ITEMS as SAEL_ITEMS
from items.como_items import ALL_ITEMS as COMO_ITEMS
from items.crafted_items import ALL_ITEMS as CRAFTED_ITEMS

NORMAL = 'normal'
HEROIC = 'heroic'
CAMPAIGN_MODES = (NORMAL, HEROIC)

# The dungeon, in order. Each week the party may run it on normal and on heroic
# (two separate runs, each starting from the first fight). 'id' is the
# ENCOUNTER_REGISTRY key; a fight whose id isn't registered isn't built yet
# (design notes in docs/ENCOUNTER_DESIGNS.md), and a run stops there.
# Heart of Corruption only exists on heroic, drops no loot, and beating it wins
# the campaign.
# A two-player campaign (api/duo_campaign.py) has one run a week, on DUO. It plays the fights
# whose encounter has DUO in its DUO_MODES, and stops at the first that doesn't yet.
CAMPAIGN_FIGHTS = [
    {'id': 'sael', 'name': "Sa'el, Frozen Queen", 'modes': (NORMAL, HEROIC, DUO), 'loot': True},
    {'id': 'como', 'name': 'Comorragh, Hellfire Sentinel', 'modes': (NORMAL, HEROIC, DUO), 'loot': True},
    {'id': 'ramparts', 'name': 'Blazing Ramparts', 'modes': (NORMAL, HEROIC, DUO), 'loot': True},
    {'id': 'aveliss', 'name': 'Aveliss the Seducer', 'modes': (NORMAL, HEROIC, DUO), 'loot': True},
    {'id': 'twin_dragons', 'name': 'Twin Dragons', 'modes': (NORMAL, HEROIC, DUO), 'loot': True},
    {'id': 'heart', 'name': 'Heart of Corruption', 'modes': (HEROIC, DUO), 'loot': False, 'final': True},
]

# Which items drop from each boss. Derived from each boss's own item list
# (items/<boss>_items.py) rather than hand-copied, so the two can't drift.
# Normal and heroic currently share a table.
BOSS_LOOT_TABLES = {
    'sael': [item.id for item in SAEL_ITEMS],
    'como': [item.id for item in COMO_ITEMS],
}


# CampaignSession.crafted_per_week of these are crafted at random at the end of every week, win or lose, so a
# party that keeps wiping still gets a bit stronger.
CRAFTABLE_ITEMS = [item.id for item in CRAFTED_ITEMS]


# Loot rolls for a kill: BASE_LOOT_ROLLS at the boss's max HP, +1 for every
# overtime milestone (OVERTIME_MILESTONE_STEP more damage) beyond it.
# E.g. a 100 HP boss: 100 damage -> 2 items, 150 -> 3, 200 -> 4.
BASE_LOOT_ROLLS = 2


def loot_rolls_for_milestone(milestone: int, boss_max_health: int, base: int = BASE_LOOT_ROLLS,
                             step: int = OVERTIME_MILESTONE_STEP) -> int:
    if milestone < boss_max_health or boss_max_health <= 0:
        return 0
    return base + (milestone - boss_max_health) // step


def roll_loot(table: list[str], rolls: int) -> list[str]:
    """Draw `rolls` items: no repeats until the table runs out, then repeats."""
    drops = []
    while rolls > 0 and table:
        batch = random.sample(table, min(rolls, len(table)))
        drops += batch
        rolls -= len(batch)
    return drops


def fights_for_mode(mode: str) -> list[dict]:
    """The fights of one mode's run, in order."""
    return [f for f in CAMPAIGN_FIGHTS if mode in f['modes']]


def fight_is_built(fight: dict, mode: str = NORMAL) -> bool:
    # A registered encounter flagged PLACEHOLDER (scaffolding for an unfinished
    # fight, playable from single-encounter mode) still counts as not built here.
    encounter_class = ENCOUNTER_REGISTRY.get(fight['id'])
    if encounter_class is None or getattr(encounter_class, 'PLACEHOLDER', False):
        return False
    return mode != DUO or DUO in encounter_class.DUO_MODES


def _mode_label(mode: str) -> str:
    return mode.capitalize()


class CampaignSession:
    modes = CAMPAIGN_MODES  # the runs there are each week
    base_loot_rolls = BASE_LOOT_ROLLS
    crafted_per_week = 1
    # What session_store.py saves, besides the fight in progress
    SAVED_FIELDS = ('campaign_id', 'verified', 'week', 'progress', 'runs_ended', 'best_kills', 'first_kills', 'phase', 'fight_mode', 'roster',
                    'week_party', 'pending_loot', 'loot_source', 'log')

    def __init__(self):
        self.campaign_id = str(uuid.uuid4())  # which row of the leaderboard is this campaign's
        # Everything in it happened on this server. False once imported from a save string that this
        # server didn't sign (api/save_signing.py); it then can't go on the leaderboard
        self.verified = True
        self.week = 1
        # Next fight (index into fights_for_mode(mode)) of each mode's run this week
        self.progress = {m: 0 for m in self.modes}
        # Runs that wiped (or resigned) this week; they can't continue until next week
        self.runs_ended = {m: False for m in self.modes}
        # phase: 'hub' | 'fight' | 'loot' | 'finished'
        self.phase = 'hub'
        self.fight_mode = None  # mode of the fight in progress / being looted
        # list of {hero_id, archetype, display_name, loot: [item_id]}. loot is everything the
        # hero owns; they use one item per slot, the latest in the list (items.active_item_ids)
        self.roster = []
        self.week_party = []   # hero_ids selected for this week's fights
        self.pending_loot = [] # item_ids awaiting player assignment (during 'loot' phase)
        # 'boss' (dropped by the fight just won: goes to that fight's party) or
        # 'crafted' (the weekly crafted item: any roster hero can take it)
        self.loot_source = None
        # Best kill of each fight so far: {mode: {fight_id: loot_rolls}}. A fight with a
        # record can be farmed: skipped in later weeks, as if won the same way again.
        self.best_kills = {m: {} for m in self.modes}
        # The first kill of each boss, on any difficulty: {fight_id: {week, overtime, mode, replay}}. This is
        # the campaign's score (api/leaderboard.py). overtime: damage beyond the boss's health, or
        # None if the kill is from before this was recorded. replay: the fight (replay.pack_replay), or None
        self.first_kills = {}
        self.current_fight = None  # GameSession when in fight
        self.log = []

    # -------------------------------------------------------------------------
    # Run state
    # -------------------------------------------------------------------------

    def next_fight(self, mode: str):
        """The fight this mode's run is up to, or None if it's been cleared."""
        fights = fights_for_mode(mode)
        index = self.progress[mode]
        return fights[index] if index < len(fights) else None

    def run_status(self, mode: str) -> str:
        """'open' (next fight playable), 'wiped' (ended this week), 'cleared' (every
        fight beaten this week) or 'unbuilt' (the next fight isn't implemented yet)."""
        if self.runs_ended[mode]:
            return 'wiped'
        fight = self.next_fight(mode)
        if fight is None:
            return 'cleared'
        return 'open' if fight_is_built(fight, mode) else 'unbuilt'

    def current_boss(self):
        if self.fight_mode is None:
            return None
        return self.next_fight(self.fight_mode)

    def max_party(self) -> int:
        """Most heroes week_party can hold."""
        return MAX_PARTY_SIZE

    # How the log puts a fight or run; a campaign with only one run a week needn't say which
    def _fight_label(self, fight: dict, mode: str) -> str:
        return f"{fight['name']} ({mode})" if len(self.modes) > 1 else fight['name']

    def _run_label(self, mode: str) -> str:
        return f"The {mode} run" if len(self.modes) > 1 else "The run"

    # -------------------------------------------------------------------------
    # Campaign setup
    # -------------------------------------------------------------------------

    def create(self, roster_archetypes: list[str], names: list[str] = None):
        """Build roster from archetype names. names: what to call them, see _resolve_display_names."""
        from heroes.hero_archetypes import hero_archetypes
        valid = {a['name'] for a in hero_archetypes}
        invalid = [a for a in roster_archetypes if a not in valid]
        if invalid:
            raise ValueError(f"Unknown hero class(es): {invalid}")
        if not roster_archetypes:
            raise ValueError("Roster must have at least one hero")

        specs = _resolve_display_names(roster_archetypes, names)
        self.roster = [
            {'hero_id': str(uuid.uuid4()), 'archetype': arch, 'display_name': disp, 'loot': []}
            for arch, disp in specs
        ]
        self.week = 1
        self.progress = {m: 0 for m in self.modes}
        self.runs_ended = {m: False for m in self.modes}
        self.best_kills = {m: {} for m in self.modes}
        self.first_kills = {}
        self.phase = 'hub'
        self.fight_mode = None
        self.week_party = []
        self.pending_loot = []
        self.current_fight = None
        self.log = ['Campaign started. Choose your party for Week 1.']

    # -------------------------------------------------------------------------
    # Hub actions
    # -------------------------------------------------------------------------

    def select_party(self, hero_ids: list[str]):
        """Select which roster heroes will fight (can be changed between fights)."""
        if self.phase != 'hub':
            raise ValueError("Not at hub")
        roster_ids = {r['hero_id'] for r in self.roster}
        invalid = [hid for hid in hero_ids if hid not in roster_ids]
        if invalid:
            raise ValueError(f"Unknown hero ids: {invalid}")
        if not hero_ids:
            raise ValueError("Must select at least one hero")
        if len(hero_ids) > MAX_PARTY_SIZE:
            raise ValueError(f"At most {MAX_PARTY_SIZE} heroes can fight")
        if len(set(hero_ids)) != len(hero_ids):
            raise ValueError("Duplicate hero ids in selection")
        self.week_party = hero_ids

    def equip_item(self, hero_id: str, item_id: str):
        """Switch a hero to an item they own; whatever was in its slot stays in their pack."""
        if self.phase != 'hub':
            raise ValueError("Items can only be swapped at the hub")
        entry = next((r for r in self.roster if r['hero_id'] == hero_id), None)
        if entry is None:
            raise ValueError(f"Unknown hero id: {hero_id}")
        loot = entry['loot']
        if item_id not in loot:
            raise ValueError(f"{entry['display_name']} doesn't have that item")
        if item_id in active_item_ids(loot):
            return
        loot.remove(item_id)
        loot.append(item_id)

    def start_fight(self, mode: str = NORMAL):
        """Start the next fight of this week's normal or heroic run with the selected party."""
        if self.phase != 'hub':
            raise ValueError("Not at hub")
        if mode not in self.modes:
            raise ValueError(f"Unknown mode: {mode}")
        if not self.week_party:
            raise ValueError("No party selected — call select_party first")
        status = self.run_status(mode)
        if status == 'wiped':
            raise ValueError(f"The {mode} run already ended this week")
        if status == 'cleared':
            raise ValueError(f"The {mode} run is already cleared this week")
        fight = self.next_fight(mode)
        if status == 'unbuilt':
            raise ValueError(f"{fight['name']} isn't implemented yet")

        party = [r for r in self.roster if r['hero_id'] in self.week_party]
        hero_specs = [(r['archetype'], r['display_name']) for r in party]

        new_fight = GameSession(allow_overtime=True)
        new_fight.start(fight['id'], hero_specs, mode=mode)
        for entry in party:
            new_fight.equip_items(entry['display_name'], active_item_ids(entry['loot']))

        self.current_fight = new_fight
        self.fight_mode = mode
        self.phase = 'fight'
        self.log.append(f"Week {self.week}: Fighting {self._fight_label(fight, mode)}.")

    def farm_rolls(self, mode: str):
        """Loot rolls farming this mode's next fight would give (the best kill so far),
        or None if it can't be farmed (never beaten, or the final fight)."""
        fight = self.next_fight(mode)
        if fight is None or fight.get('final'):
            return None
        return self.best_kills[mode].get(fight['id'])

    def farm_fight(self, mode: str = NORMAL):
        """Skip playing a boss you've beaten before: it counts as beaten again this week
        the way you did it best, with the same number of loot rolls."""
        if self.phase != 'hub':
            raise ValueError("Not at hub")
        if mode not in self.modes:
            raise ValueError(f"Unknown mode: {mode}")
        if not self.week_party:
            raise ValueError("No party selected — call select_party first")
        if self.run_status(mode) not in ('open', 'unbuilt'):
            raise ValueError(f"The {mode} run can't continue this week")
        rolls = self.farm_rolls(mode)
        if rolls is None:
            raise ValueError("Only a boss you've already beaten in this mode can be farmed")
        fight = self.next_fight(mode)
        self.fight_mode = mode
        self.log.append(f"Week {self.week}: Farmed {self._fight_label(fight, mode)}: {rolls} loot rolls.")
        self._award_loot(fight, rolls)

    def end_week(self):
        """Finish the week now (whatever runs are left unplayed) and start the next one."""
        if self.phase != 'hub':
            raise ValueError("Can only end the week at the hub")
        self.log.append(f"Week {self.week} ended.")
        self._advance_week()

    def _advance_week(self):
        crafted = roll_loot(CRAFTABLE_ITEMS, self.crafted_per_week)
        self.week += 1
        self.progress = {m: 0 for m in self.modes}
        self.runs_ended = {m: False for m in self.modes}
        self.week_party = []
        self.log.append(f"Week {self.week} begins. Choose your party.")
        if crafted:
            from items import get_item
            self._offer_loot('crafted', crafted)
            self.log.append(f"Crafted this week: {' and '.join(get_item(i).name for i in crafted)}. Choose who gets {'it' if len(crafted) == 1 else 'them'}.")

    def _end_run(self, mode: str):
        """A wipe or resign: this mode's run is over for the week. When both runs are
        over (wiped or cleared), the week ends."""
        self.runs_ended[mode] = True
        self.current_fight = None
        self.fight_mode = None
        self.phase = 'hub'
        self._maybe_end_week()

    def _maybe_end_week(self):
        if all(self.run_status(m) in ('wiped', 'cleared') for m in self.modes):
            if len(self.modes) > 1:
                self.log.append(f"Both runs are over for Week {self.week}.")
            self._advance_week()

    # -------------------------------------------------------------------------
    # Fight outcome
    # -------------------------------------------------------------------------

    def resign_fight(self):
        """Give up the current fight: a loss that ends this mode's run for the week, unless the
        boss is already beaten. Then it's the same as ending the fight, and the win counts."""
        if self.phase != 'fight':
            raise ValueError("Not in fight")
        if self.current_fight.victory:
            self.current_fight.action_end_fight()
            self.handle_fight_outcome()
            return
        mode = self.fight_mode
        fight = self.current_boss()
        self.log.append(f"Week {self.week}: Resigned against {self._fight_label(fight, mode)}. "
                        f"{self._run_label(mode)} is over this week.")
        self._end_run(mode)

    def handle_fight_outcome(self):
        """Inspect finished fight and advance campaign state."""
        if self.current_fight is None or self.current_fight.phase != 'game_over':
            raise ValueError("No finished fight to resolve")

        bosses_alive = self.current_fight.map.get_figures_by_type(FigureType.BOSS)
        victory = self.current_fight.victory or len(bosses_alive) == 0
        mode = self.fight_mode
        fight = self.current_boss()

        if victory:
            rolls = self.fight_loot_rolls()
            msg = f"Week {self.week}: {self._fight_label(fight, mode)} defeated!"
            if self.current_fight.overtime:
                msg += (f" Pushed on to {self.current_fight.boss_damage()} damage"
                        f" (milestone {self.current_fight.damage_milestone()}).")
            if fight.get('loot'):
                msg += f" {rolls} loot rolls."
            self.log.append(msg)
            if fight['id'] not in self.first_kills:
                self.first_kills[fight['id']] = {
                    'week': self.week, 'mode': mode,
                    'overtime': max(0, self.current_fight.boss_damage() - self.current_fight.boss_max_health()),
                    'replay': pack_replay(self.current_fight.game_log.entries)}
            if fight.get('final'):
                self.current_fight = None
                self.phase = 'finished'
                self.log.append(f"Campaign won in Week {self.week}!")
                return
            best = self.best_kills[mode].get(fight['id'], 0)
            self.best_kills[mode][fight['id']] = max(best, rolls)
            self._award_loot(fight, rolls)
        else:
            self.log.append(f"Week {self.week}: Defeated by {self._fight_label(fight, mode)}. "
                            f"{self._run_label(mode)} is over this week.")
            self._end_run(mode)

    def fight_loot_rolls(self) -> int:
        """Loot rolls the current fight has earned so far (0 before the kill)."""
        f = self.current_fight
        if f is None or not f.victory:
            return 0
        return self.loot_rolls(f.damage_milestone())

    def loot_rolls(self, milestone: int) -> int:
        """Loot rolls a damage milestone in the current fight is worth."""
        f = self.current_fight
        return loot_rolls_for_milestone(milestone, f.boss_max_health(), self.base_loot_rolls, f.milestone_step())

    def _award_loot(self, fight: dict, rolls: int):
        """A won (or farmed) fight: roll its loot, or move straight on if it has none."""
        self.current_fight = None
        if fight.get('loot'):
            items = roll_loot(BOSS_LOOT_TABLES.get(fight['id'], []), rolls)
        else:
            items = []
        if items:
            self._offer_loot('boss', items)
        else:
            self._advance_run()

    def _offer_loot(self, source: str, items: list[str]):
        """Start the loot phase."""
        self.pending_loot = items
        self.loot_source = source
        self.phase = 'loot'

    def assign_loot(self, assignments: list[dict]):
        """Assign pending loot items to heroes. assignments: [{item_id, hero_id}, ...]
        A hero_id of DISCARD throws that item away."""
        if self.phase != 'loot':
            raise ValueError("Not in loot phase")
        if not all(isinstance(a.get(k), str) for a in assignments for k in ('item_id', 'hero_id')):
            raise ValueError("Each assignment needs an item_id and a hero_id")
        assigned_item_ids = [a['item_id'] for a in assignments]
        if sorted(assigned_item_ids) != sorted(self.pending_loot):
            raise ValueError("Assigned item IDs don't match pending loot")
        roster_by_id = {r['hero_id']: r for r in self.roster}
        # Check every assignment before handing anything out, so a refusal changes nothing
        for a in assignments:
            if a['hero_id'] == DISCARD:
                continue
            if a['hero_id'] not in roster_by_id:
                raise ValueError(f"Unknown hero id: {a['hero_id']}")
            if self.loot_source == 'boss' and a['hero_id'] not in self.week_party:
                raise ValueError(f"{roster_by_id[a['hero_id']]['display_name']} wasn't in the party that won this loot")
        for a in assignments:
            if a['hero_id'] == DISCARD:
                from items import get_item
                self.log.append(f"Discarded {get_item(a['item_id']).name}.")
            else:
                roster_by_id[a['hero_id']]['loot'].append(a['item_id'])
        self._finish_loot()

    def _finish_loot(self):
        """All the loot has been dealt with: on with the campaign."""
        self.pending_loot = []
        source, self.loot_source = self.loot_source, None
        if source == 'crafted':
            self.phase = 'hub'
        else:
            self._advance_run()

    def _advance_run(self):
        """After a won fight (and its loot): move this mode's run on to its next fight."""
        mode = self.fight_mode
        self.progress[mode] += 1
        self.current_fight = None
        self.fight_mode = None
        self.phase = 'hub'
        next_fight = self.next_fight(mode)
        if next_fight is None:
            self.log.append(f"Week {self.week}: {_mode_label(mode) + ' dungeon' if len(self.modes) > 1 else 'Dungeon'} cleared!")
            self._maybe_end_week()
        else:
            self.log.append(f"Week {self.week} continues — next{f' on {mode}' if len(self.modes) > 1 else ''}: {next_fight['name']}.")

    # -------------------------------------------------------------------------
    # Roster management
    # -------------------------------------------------------------------------

    def add_roster_hero(self, archetype: str, name: str = None):
        """Add a new hero to the roster at the hub between weeks."""
        if self.phase != 'hub':
            raise ValueError("Can only add heroes at the hub")
        from heroes.hero_archetypes import hero_archetypes
        valid = {a['name'] for a in hero_archetypes}
        if archetype not in valid:
            raise ValueError(f"Unknown hero archetype: {archetype}")
        candidate = hero_name(name, archetype, [r['display_name'] for r in self.roster])
        self.roster.append({
            'hero_id': str(uuid.uuid4()),
            'archetype': archetype,
            'display_name': candidate,
            'loot': [],
        })
        self.log.append(f"Added {candidate} to roster.")

    def rename_hero(self, hero_id: str, name: str):
        """Call a roster hero something else; blank goes back to its class."""
        if self.phase != 'hub':
            raise ValueError("Heroes can only be renamed at the hub")
        entry = next((r for r in self.roster if r['hero_id'] == hero_id), None)
        if entry is None:
            raise ValueError(f"Unknown hero id: {hero_id}")
        before = entry['display_name']
        entry['display_name'] = hero_name(name, entry['archetype'],
                                          [r['display_name'] for r in self.roster if r is not entry])
        if entry['display_name'] != before:
            self.log.append(f"{before} is now called {entry['display_name']}.")

    # -------------------------------------------------------------------------
    # Save / Load
    # -------------------------------------------------------------------------

    def export_save(self) -> str:
        payload = {
            'campaign_id': self.campaign_id,
            'verified': self.verified,
            'week': self.week,
            'progress': self.progress,
            'runs_ended': self.runs_ended,
            'best_kills': self.best_kills,
            'first_kills': self.first_kills,
            # never save mid-fight or boss-loot state; an unassigned crafted item is kept
            'phase': 'loot' if self.loot_source == 'crafted' else 'hub',
            'pending_loot': self.pending_loot if self.loot_source == 'crafted' else [],
            'loot_source': 'crafted' if self.loot_source == 'crafted' else None,
            'roster': self.roster,
            'week_party': self.week_party,
            'log': self.log[-20:],
        }
        return base64.b64encode(json.dumps(payload).encode()).decode()

    @classmethod
    def from_save(cls, save_string: str, signed: bool = False) -> 'CampaignSession':
        """signed: this server signed the string (api/save_signing.py), so nobody has edited it."""
        try:
            payload = json.loads(base64.b64decode(save_string.encode()).decode())
        except Exception:
            raise ValueError("Invalid save string")
        try:
            cs = cls._from_payload(payload)
            cs.verified = signed and cs.verified
            if not cs.verified:  # replays of who knows what
                for kill in cs.first_kills.values():
                    kill['replay'] = None
            return cs
        except (KeyError, TypeError, AttributeError) as e:
            raise ValueError(f"Invalid save string (missing or malformed data: {e})")

    @classmethod
    def _from_payload(cls, payload: dict) -> 'CampaignSession':
        cs = cls()
        cs.week = payload['week']
        cs.campaign_id = payload.get('campaign_id', cs.campaign_id)
        cs.verified = payload.get('verified', True) is True
        if 'progress' in payload:
            cs.progress = {m: payload['progress'].get(m, 0) for m in cls.modes}
            cs.runs_ended = {m: bool(payload.get('runs_ended', {}).get(m)) for m in cls.modes}
        else:
            # Saves from before normal/heroic: their single run was the normal one
            cs.progress[NORMAL] = payload.get('boss_index', 0)
        saved_kills = payload.get('best_kills', {})
        cs.best_kills = {m: dict(saved_kills.get(m, {})) for m in cls.modes}
        cs.phase = payload.get('phase', 'hub')
        cs.roster = payload['roster']
        cs.week_party = payload.get('week_party', [])
        cs.pending_loot = payload.get('pending_loot', [])
        cs.loot_source = payload.get('loot_source')
        if cs.phase == 'loot' and cs.loot_source != 'crafted':
            cs.phase, cs.pending_loot = 'hub', []
        cs.log = payload.get('log', [])
        cs.current_fight = None
        cs.first_kills = {fight_id: {**{k: kill[k] for k in ('week', 'overtime', 'mode')}, 'replay': kill.get('replay')}
                          for fight_id, kill in payload.get('first_kills', {}).items()}
        cs._check_loaded()
        cs._fill_in_first_kills()
        if len(cs.week_party) > cs.max_party():
            cs.week_party = []  # saved before parties were limited: pick again
        return cs

    def _fill_in_first_kills(self):
        """For a campaign from before first_kills: take the weeks from its log. Where the log doesn't go
        back far enough, count the boss as beaten in the first week it does show, or this week."""
        missing = {}
        for mode in self.modes:
            for i, fight in enumerate(fights_for_mode(mode)):
                if fight['id'] in self.first_kills or not (fight['id'] in self.best_kills[mode] or i < self.progress[mode]):
                    continue
                labels = (self._fight_label(fight, mode), fight['name'])
                week = self.week
                for line in self.log:
                    start, _, text = str(line).partition(': ')
                    number = start.removeprefix('Week ')
                    if number.isdecimal() and any(text.startswith((f'{label} defeated!', f'Farmed {label}:')) for label in labels):
                        week = min(week, max(1, int(number)))
                if fight['id'] not in missing or week < missing[fight['id']]['week']:
                    missing[fight['id']] = {'week': week, 'overtime': None, 'mode': mode, 'replay': None}
        self.first_kills.update(missing)

    def _check_loaded(self):
        """Refuse a save whose contents the game couldn't have produced or can't run."""
        from heroes.hero_archetypes import hero_archetypes
        from items import ITEM_REGISTRY

        def require(ok, what):
            if not ok:
                raise ValueError(f"Invalid save string ({what})")

        def count(n):
            return type(n) is int and n >= 0

        require(count(self.week) and self.week >= 1, "bad week")
        require(self.phase in ('hub', 'loot'), "bad phase")
        for mode in self.modes:
            require(count(self.progress[mode]) and self.progress[mode] <= len(fights_for_mode(mode)), "bad progress")
            require(all(count(n) for n in self.best_kills[mode].values()), "bad kill record")
        require(isinstance(self.campaign_id, str) and 0 < len(self.campaign_id) <= 64, "bad campaign id")
        for fight_id, kill in self.first_kills.items():
            require(any(f['id'] == fight_id for f in CAMPAIGN_FIGHTS) and kill['mode'] in self.modes
                    and count(kill['week']) and 1 <= kill['week'] <= self.week
                    and (kill['overtime'] is None or count(kill['overtime']))
                    and (kill['replay'] is None or isinstance(kill['replay'], str)), "bad kill record")
        require(isinstance(self.roster, list) and self.roster, "empty roster")
        classes = {a['name'] for a in hero_archetypes}
        for r in self.roster:
            require(isinstance(r['hero_id'], str) and isinstance(r['display_name'], str), "bad hero")
            require(r['archetype'] in classes, f"unknown hero class {r['archetype']!r}")
            require(isinstance(r['loot'], list) and all(i in ITEM_REGISTRY for i in r['loot']), "unknown item")
        ids = [r['hero_id'] for r in self.roster]
        require(len(set(ids)) == len(ids), "duplicate hero")
        require(len({r['display_name'] for r in self.roster}) == len(ids), "duplicate hero name")
        require(isinstance(self.week_party, list) and len(set(self.week_party)) == len(self.week_party)
                and set(self.week_party) <= set(ids), "bad party")
        require(isinstance(self.pending_loot, list) and all(i in ITEM_REGISTRY for i in self.pending_loot),
                "unknown item")
        require(isinstance(self.log, list), "bad log")
