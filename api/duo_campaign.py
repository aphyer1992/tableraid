"""
A campaign for two players: one dungeon run and one roster split between them, played in a room
like a two-player fight's (api/duo.py), which is also how its fights are played.

DuoCampaign is the campaign. What differs from playing alone (CampaignSession):
  - Every roster hero belongs to a player ('seat'). Each fight takes the same number from both
    (the encounter's DUO_PARTY_SIZE).
  - One run a week, in the encounters' two-player mode. An encounter joins by getting DUO_MODES;
    the run stops at the first fight without it.
  - A kill drops BASE_LOOT_ROLLS items, +1 per overtime milestone, and those come at every quarter
    of the boss's health (GameSession.milestone_step).
  - The players take turns with the loot: give one of the items to one of your heroes, or pass.
    Two passes in a row throw away what's left. Who goes first is random the first time, then
    alternates, counted separately for boss loot and crafted items.
  - CRAFTED_PER_WEEK items are crafted at the end of each week, shared out the same way.

CampaignRoom is the room. Starting a fight, farming, ending the week and resigning take both players
(BALLOTS and the 'resign' vote); a player's own heroes are theirs to change at any time at the hub.
The room is saved as a 'duo' save, so its invite link is also the way back to the campaign.
"""

import random

from api.campaign_serializer import serialize_campaign
from api.campaign_session import CampaignSession
from api.duo import _SAVED, DuoRoom, dump_room, load_room
from api.game_session import ENCOUNTER_REGISTRY, hero_name
from encounters.encounter_base import DUO, EncounterBase

BASE_LOOT_ROLLS = 3
CRAFTED_PER_WEEK = 2
MAX_STARTING_ROSTER = 12

# What both players have to choose at the hub for it to happen
BALLOTS = {
    'fight': lambda campaign: campaign.start_fight(DUO),
    'farm': lambda campaign: campaign.farm_fight(DUO),
    'end_week': lambda campaign: campaign.end_week(),
}


class DuoCampaign(CampaignSession):
    modes = (DUO,)
    base_loot_rolls = BASE_LOOT_ROLLS
    crafted_per_week = CRAFTED_PER_WEEK
    SAVED_FIELDS = CampaignSession.SAVED_FIELDS + ('loot_turn', 'loot_passed', 'next_first_pick')

    def __init__(self):
        super().__init__()
        self.log = ['Campaign started. Choose your parties for Week 1.']
        self.loot_turn = None     # the seat whose turn it is to pick loot
        self.loot_passed = False  # the other player just passed: another pass ends it
        first = random.randrange(2)
        # Opposite, so that whoever goes second on the first kill goes first on the first crafted items
        self.next_first_pick = {'boss': first, 'crafted': 1 - first}

    # ------------------------------------------------------------------ rosters and parties

    def party_size(self) -> int:
        """How many heroes each player brings to the next fight."""
        fight = self.next_fight(DUO)
        return getattr(ENCOUNTER_REGISTRY.get(fight['id'] if fight else None), 'DUO_PARTY_SIZE',
                       EncounterBase.DUO_PARTY_SIZE)

    def max_party(self) -> int:
        return 2 * self.party_size()

    def heroes_of(self, seat: int) -> list:
        return [r for r in self.roster if r['seat'] == seat]

    def party_of(self, seat: int) -> list:
        return [r['hero_id'] for r in self.heroes_of(seat) if r['hero_id'] in self.week_party]

    def _own(self, seat: int, hero_id: str) -> dict:
        entry = next((r for r in self.roster if r['hero_id'] == hero_id), None)
        if entry is None:
            raise ValueError(f"Unknown hero id: {hero_id}")
        if entry['seat'] != seat:
            raise ValueError(f"{entry['display_name']} is the other player's hero")
        return entry

    def _sort_roster(self):
        """The first player's heroes first: GameSession.start tells the teams apart by order."""
        self.roster.sort(key=lambda r: r['seat'])

    def add_player(self, seat: int, archetypes: list, names: list = None):
        """A player's starting roster."""
        if self.heroes_of(seat):
            raise ValueError("You already have a roster")
        names = names or [''] * len(archetypes)
        if not 1 <= len(archetypes) <= MAX_STARTING_ROSTER or len(names) != len(archetypes):
            raise ValueError(f"Pick 1 to {MAX_STARTING_ROSTER} heroes")
        before = list(self.roster)
        try:
            for archetype, name in zip(archetypes, names):
                self.recruit(seat, archetype, name)
        except ValueError:
            self.roster = before
            raise

    def recruit(self, seat: int, archetype: str, name: str = None):
        self.add_roster_hero(archetype, name)
        self.roster[-1]['seat'] = seat
        self._sort_roster()

    def rename(self, seat: int, hero_id: str, name: str):
        self._own(seat, hero_id)
        self.rename_hero(hero_id, name)

    def equip(self, seat: int, hero_id: str, item_id: str):
        self._own(seat, hero_id)
        self.equip_item(hero_id, item_id)

    def choose_party(self, seat: int, hero_ids: list):
        if self.phase != 'hub':
            raise ValueError("Not at hub")
        for hero_id in hero_ids:
            self._own(seat, hero_id)
        if len(hero_ids) != self.party_size() or len(set(hero_ids)) != len(hero_ids):
            raise ValueError(f"Pick {self.party_size()} heroes")
        others = set(self.party_of(1 - seat))
        self.week_party = [r['hero_id'] for r in self.roster if r['hero_id'] in others | set(hero_ids)]

    def check_party(self, seat: int):
        if len(self.party_of(seat)) != self.party_size():
            raise ValueError(f"Pick {self.party_size()} heroes and confirm your party first")

    # ------------------------------------------------------------------ loot

    def _offer_loot(self, source, items):
        super()._offer_loot(source, items)
        self.loot_turn = self.next_first_pick[source]
        self.next_first_pick[source] = 1 - self.loot_turn
        self.loot_passed = False

    def _finish_loot(self):
        self.loot_turn, self.loot_passed = None, False
        super()._finish_loot()

    def _check_loot_turn(self, seat: int):
        if self.phase != 'loot':
            raise ValueError("Not in loot phase")
        if seat != self.loot_turn:
            raise ValueError("It's the other player's turn to pick")

    def take_loot(self, seat: int, item_id: str, hero_id: str):
        """Give one of the items to one of your heroes, who starts using it."""
        from items import get_item
        self._check_loot_turn(seat)
        if item_id not in self.pending_loot:
            raise ValueError("That item isn't there to take")
        entry = self._own(seat, hero_id)
        if self.loot_source == 'boss' and hero_id not in self.week_party:
            raise ValueError(f"{entry['display_name']} wasn't in the party that won this loot")
        entry['loot'].append(item_id)
        self.pending_loot.remove(item_id)
        self.log.append(f"{entry['display_name']} gets {get_item(item_id).name}.")
        self.loot_turn, self.loot_passed = 1 - seat, False
        if not self.pending_loot:
            self._finish_loot()

    def pass_loot(self, seat: int):
        from items import get_item
        self._check_loot_turn(seat)
        if not self.loot_passed:
            self.loot_turn, self.loot_passed = 1 - seat, True
            return
        self.log.append(f"Nobody wanted {', '.join(get_item(i).name for i in self.pending_loot)}.")
        self._finish_loot()

    def assign_loot(self, assignments):
        raise ValueError("In a two-player campaign the players take turns with the loot")

    # ------------------------------------------------------------------ loading

    def _check_loaded(self):
        super()._check_loaded()
        if any(r.get('seat') not in (0, 1) for r in self.roster):
            raise ValueError("Invalid save (a hero without a player)")


class CampaignRoom(DuoRoom):
    def __init__(self, code: str = None):
        self.campaign = DuoCampaign()
        super().__init__(code)
        self.votes['resign'] = set()
        self.ballots = [None, None]  # what each player has chosen to do next at the hub (BALLOTS)

    # The fight is the campaign's
    @property
    def session(self):
        return self.campaign.current_fight

    @session.setter
    def session(self, fight):
        self.campaign.current_fight = fight

    # Parties and bosses are the campaign's business too
    def set_party(self, *args, **kwargs):
        raise ValueError("Parties are picked on the campaign screen")

    def set_encounter(self, *args, **kwargs):
        raise ValueError("The campaign decides which boss is next")

    def free_other_seat(self, seat, online):
        super().free_other_seat(seat, online)
        self.ballots[1 - seat] = None

    def leave_fight(self):
        """Back to the campaign, which takes in how the fight went."""
        if self.session is None or self.session.phase != 'game_over':
            raise ValueError("The fight isn't over")
        self._after_fight(self.campaign.handle_fight_outcome)

    def _after_fight(self, outcome):
        log = self.session.game_log
        outcome()
        log.close()
        self._clear_votes()
        self._updates.clear()
        self.version += 1

    def command(self, seat, kind, *args, **kwargs):
        if kind != 'resign':
            return super().command(seat, kind, *args, **kwargs)
        if self.session is None or self.session.phase == 'game_over':
            raise ValueError("There is no fight to resign")
        if self.session.victory:
            raise ValueError("You've already won. End the fight instead")
        self.votes['resign'] ^= {seat}  # asks for it, or takes that back
        self.version += 1
        if len(self.votes['resign']) == 2:
            self._after_fight(self.campaign.resign_fight)
        return None

    def campaign_command(self, seat: int, action: str, hero_id=None, item_id=None, hero_ids=(), archetypes=(),
                         names=None, name=None, ballot=None):
        """What a player does outside the fights. Raises ValueError if it isn't allowed."""
        campaign = self.campaign
        if action == 'roster':
            campaign.add_player(seat, archetypes, names)
        elif action == 'recruit':
            campaign.recruit(seat, archetypes[0] if archetypes else None, name)
        elif action == 'rename':
            campaign.rename(seat, hero_id, name)
        elif action == 'equip':
            campaign.equip(seat, hero_id, item_id)
        elif action == 'party':
            campaign.choose_party(seat, hero_ids)
            self.ballots[seat] = None
        elif action == 'take':
            campaign.take_loot(seat, item_id, hero_id)
        elif action == 'pass':
            campaign.pass_loot(seat)
        elif action == 'ballot':
            self._cast(seat, ballot)
        else:
            raise ValueError(f"Unknown campaign action: {action}")
        self.version += 1

    def _cast(self, seat: int, ballot):
        """Choose what to do next, or None to take that back. It happens once both chose the same."""
        campaign = self.campaign
        if campaign.phase != 'hub':
            raise ValueError("Not at hub")
        if ballot is not None:
            if ballot not in BALLOTS:
                raise ValueError(f"Unknown choice: {ballot}")
            if not (campaign.heroes_of(0) and campaign.heroes_of(1)):
                raise ValueError("The other player hasn't picked their heroes yet")
            if ballot != 'end_week':
                campaign.check_party(seat)
                status = campaign.run_status(DUO)
                if status != 'open' and not (ballot == 'farm' and status == 'unbuilt'):
                    raise ValueError("The run can't continue this week")
            if ballot == 'farm' and campaign.farm_rolls(DUO) is None:
                raise ValueError("Only a boss you've already beaten can be farmed")
        if ballot is not None and self.ballots[1 - seat] == ballot:
            BALLOTS[ballot](campaign)  # if it's refused, this ballot isn't cast
            self.ballots = [None, None]
        else:
            self.ballots[seat] = ballot

    def view(self, seat, online, since=None):
        campaign = self.campaign
        return {
            **super().view(seat, online, since),
            'campaign': {
                **serialize_campaign(campaign),
                'party_size': campaign.party_size(),  # each player's
                'ballots': self.ballots,
                'loot_turn': campaign.loot_turn,
                'loot_passed': campaign.loot_passed,
            },
        }


# ---------------------------------------------------------------------------
# Saving (see session_store.py). Both kinds of room are 'duo' saves, under their code.
# ---------------------------------------------------------------------------

def dump_any_room(room: DuoRoom) -> dict:
    if not isinstance(room, CampaignRoom):
        return dump_room(room)
    from api.session_store import dump_campaign
    return {**{f: getattr(room, f) for f in _SAVED}, 'campaign': dump_campaign(room.campaign)}


def load_any_room(data: dict) -> tuple[DuoRoom, bool]:
    if 'campaign' not in data:
        return load_room(data)
    from api.session_store import load_campaign
    room = CampaignRoom(data['code'])
    for field in _SAVED:
        setattr(room, field, data[field])
    if data['campaign']['roster']:
        room.campaign, resumed = load_campaign(data['campaign'], DuoCampaign)
    else:
        resumed = True  # nobody has picked heroes yet: as good as new
    for field in ('loot_turn', 'loot_passed', 'next_first_pick'):
        setattr(room.campaign, field, data['campaign'][field])
    # If the fight couldn't even be started over, the campaign's log says so
    room.restarted = not resumed and room.session is not None
    return room, resumed
