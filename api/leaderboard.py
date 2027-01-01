"""
The leaderboard of campaign scores. After beating a boss, a player can submit their campaign;
submitting again later updates its row. One-player and two-player campaigns are ranked
separately, because their fights and loot differ.

Ranking (rank_key), each rule only settling ties in the ones before:
  1. The furthest boss beaten.
  2. The week that boss was first beaten: earlier is better.
  3. The week the boss before it was first beaten, then the one before that, and so on.
  4. HP done in overtime on the furthest boss, then the one before it, and so on: more is better.
A boss counts as beaten on any difficulty. Its week and overtime are from the first kill
(CampaignSession.first_kills), so beating it again later changes nothing.

Only a campaign played on this server throughout can be submitted (CampaignSession.verified): one
imported from a save string counts if this server signed the string (api/save_signing.py).
Everyone can watch the fights behind a row, the first kill of each boss. They're kept apart from
the rows, in leaderboard_replays/<row>-<fight>.txt.

Kept in leaderboard.json in the save folder, so it survives a restart or a deploy
(SessionStore.purge leaves it alone); with saving off it's only in memory.
"""

import hashlib
import json
import os
import time

from api.campaign_session import CAMPAIGN_FIGHTS, CampaignSession
from api.replay import Replay, open_packed_replay

SOLO, DUO_BOARD = 'solo', 'duo'
BOARDS = (SOLO, DUO_BOARD)
MAX_NAME = 40
SHOWN = 100  # rows of each board a page gets, plus its own campaign's


def tidy_name(name) -> str:
    return ' '.join(word for word in (name or '').split() if word.isprintable())[:MAX_NAME].strip()


def row_id(campaign_id: str) -> str:
    """What a page calls a row. Campaign ids themselves are never sent to other players."""
    return hashlib.sha256(campaign_id.encode()).hexdigest()[:16]


def rank_key(kills: dict) -> tuple:
    """Sorts campaigns best first. kills: CampaignSession.first_kills."""
    beaten = [i for i, f in enumerate(CAMPAIGN_FIGHTS) if f['id'] in kills]
    latest = max(beaten, default=-1)
    # From the furthest boss back. None is a boss without a kill, e.g. one added to the dungeon since
    records = [kills.get(CAMPAIGN_FIGHTS[i]['id']) for i in range(latest, -1, -1)]
    return (-latest,
            [r['week'] if r else float('inf') for r in records],
            [-(r['overtime'] or 0) if r else 0 for r in records])


class Leaderboard:
    def __init__(self, save_dir=None):
        self.path = os.path.join(save_dir, 'leaderboard.json') if save_dir else None
        self.replay_dir = os.path.join(save_dir, 'leaderboard_replays') if save_dir else None
        self.replays = {}  # {(row id, fight id): packed replay}, only used without a save_dir
        # {campaign_id: {name, kills, heroes, submitted}}. A kill's 'replay' says whether there is one
        self.boards = {b: {} for b in BOARDS}
        if self.path and os.path.exists(self.path):
            try:
                with open(self.path, encoding='utf-8') as f:
                    saved = json.load(f)
                self.boards = {b: dict(saved[b]) for b in BOARDS}
            except (OSError, ValueError, KeyError, TypeError) as e:
                aside = f'{self.path}.unreadable-{int(time.time())}'
                print(f"[leaderboard] could not be read, set aside as {os.path.basename(aside)}: {e!r}")
                os.replace(self.path, aside)

    def _write(self, boards):
        """Raises OSError if it can't be saved."""
        if self.path:
            with open(self.path + '.tmp', 'w', encoding='utf-8') as f:
                json.dump(boards, f)
            os.replace(self.path + '.tmp', self.path)  # so a crash mid-write can't leave half a file

    def _replay_path(self, row: str, fight_id: str) -> str:
        return os.path.join(self.replay_dir, f'{row}-{fight_id}.txt')

    def _keep_replay(self, row: str, fight_id: str, packed: str):
        if not self.replay_dir:
            self.replays[row, fight_id] = packed
            return
        os.makedirs(self.replay_dir, exist_ok=True)
        path = self._replay_path(row, fight_id)
        with open(path + '.tmp', 'w', encoding='utf-8') as f:
            f.write(packed)
        os.replace(path + '.tmp', path)

    def open_replay(self, row: str, fight_id: str) -> Replay:
        """The fight behind a row's kill. Raises FileNotFoundError if there is none."""
        # Only rows and fights that are on a board, so what the page sends is never used as a path
        kills = next((e['kills'] for entries in self.boards.values() for i, e in entries.items() if row_id(i) == row), {})
        if not kills.get(fight_id, {}).get('replay'):
            raise FileNotFoundError(fight_id)
        if not self.replay_dir:
            return open_packed_replay(self.replays[row, fight_id])
        with open(self._replay_path(row, fight_id), encoding='utf-8') as f:
            return open_packed_replay(f.read())

    def submit(self, board: str, campaign: CampaignSession, name: str):
        """Add a campaign, or update its row."""
        if not campaign.first_kills:
            raise ValueError("Beat a boss first, then you can submit your campaign")
        if not campaign.verified:
            raise ValueError("This campaign was imported from a save that wasn't exported by this site, or was edited, "
                             "so it can't go on the leaderboard")
        kills = {fight_id: {**kill, 'replay': kill['replay'] is not None} for fight_id, kill in campaign.first_kills.items()}
        before = self.boards[board].get(campaign.campaign_id)
        if before and rank_key(before['kills']) < rank_key(kills):
            raise ValueError("This campaign is already on the leaderboard with a better score")
        row = {'name': tidy_name(name) or 'Guest', 'kills': kills,
               'heroes': [r['archetype'] for r in campaign.roster], 'submitted': time.time()}
        for fight_id, kill in campaign.first_kills.items():
            if kill['replay'] is not None:
                self._keep_replay(row_id(campaign.campaign_id), fight_id, kill['replay'])
        boards = {**self.boards, board: {**self.boards[board], campaign.campaign_id: row}}
        self._write(boards)  # first, so that what players see is always what's saved
        self.boards = boards

    def view(self, own_ids=()) -> dict:
        """Both boards as the page shows them, best first. Campaigns that tie on everything share a rank.
        own_ids: the campaign ids of whoever is looking."""
        names = {f['id']: f['name'] for f in CAMPAIGN_FIGHTS}
        result = {}
        for board, entries in self.boards.items():
            rows, rank, last_key = [], 0, None
            ranked = sorted(entries.items(), key=lambda e: (rank_key(e[1]['kills']), e[1]['submitted']))
            for place, (campaign_id, e) in enumerate(ranked, 1):
                key = rank_key(e['kills'])
                if key != last_key:
                    rank, last_key = place, key
                yours = campaign_id in own_ids
                if place <= SHOWN or yours:
                    rows.append({
                        'id': row_id(campaign_id), 'rank': rank, 'name': e['name'], 'yours': yours, 'heroes': e['heroes'],
                        'kills': [{'id': i, 'name': names[i], **e['kills'][i]} for i in names if i in e['kills']],
                    })
            result[board] = rows
        return result
