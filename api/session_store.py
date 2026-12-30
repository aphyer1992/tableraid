"""
Keeps players' games on disk, so a server restart (a deploy, a crash, --reload) doesn't
end them.

One small JSON file per game, rewritten after every command:
  <id>.fight.json     a single-encounter fight
  <id>.campaign.json  a campaign, including the fight in progress and unassigned loot
  <id>.duo.json       a two-player fight and who is playing it (api/duo.py)
<id> is a hash of the browser tab's session id: that id is all a player needs to control
their game, and it comes from the client, so it's never used as a file name directly.
A signed-in player's campaign is player-<hash of the player's id>.campaign.json instead,
and is kept for good.

A fight is a web of live objects and closures, so it isn't saved as such. The save holds
what a game log holds: the seed, party, items and every player action. Loading re-runs
them (like api/replay.py), which rebuilds everything, undo history included. The save also
has a fingerprint of the board and dice it should end up with. If the re-run doesn't match,
the game's rules or numbers changed in between; the fight is then started over from hero
placement, with a message, rather than resumed in a state the player never saw.

Settings (environment variables):
  TABLERAID_SAVE_DIR   folder for the saves; 'off' keeps games in memory only.
                       Default: saves/ in the repo.
  TABLERAID_SAVE_DAYS  days a guest's untouched save is kept (default 30).
"""

import contextlib
import hashlib
import io
import json
import os
import time

from api.campaign_session import CampaignSession
from api.duo import dump_room, load_room
from api.game_session import GameSession
from game_log import snapshot_state

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAVE_VERSION = 1

# Starts the id of a game that belongs to a signed-in player rather than a browser tab
PLAYER_PREFIX = 'player:'

# Keys of a game log 'action' entry that aren't the action's own arguments
_LOG_ENTRY_KEYS = ('seq', 'kind', 'round', 'phase', 'action', 'type')

RESTARTED_NOTE = ("The game was updated since your last move and this fight couldn't be carried over, "
                  "so it has been restarted from hero placement.")
FIGHT_LOST_NOTE = "The game was updated and the fight in progress couldn't be carried over. It doesn't count as a loss."


# ---------------------------------------------------------------------------
# Fights
# ---------------------------------------------------------------------------

def _fingerprint(session) -> str:
    """Hash of what must match for a re-run fight to be the same fight: figures, heroes'
    resources, what the player is being asked, and the state of the dice."""
    state = snapshot_state(session)
    pending = session.controller.pending_interaction
    figures = [[f[k] for k in ('id', 'name', 'pos', 'hp', 'max_hp', 'conditions')] for f in state['figures']]
    parts = {
        'phase': session.phase,
        'round': state['round'],
        'figures': sorted(figures, key=lambda f: f[0]),
        'heroes': state['heroes'],
        'choices': sorted([c['x'], c['y']] for c in pending['valid_choices']) if pending else None,
        'dice': repr(session.rng_state),
    }
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


def dump_fight(session: GameSession) -> dict:
    entries = session.game_log.entries
    start = entries[0]
    path = session.game_log.path
    return {
        'encounter': start['encounter'],
        'mode': start['mode'],
        'seed': start['seed'],
        'allow_overtime': session.allow_overtime,
        'party': [[p['archetype'], p['name']] for p in start['party']],
        'items': [[e['hero'], e['item_ids']] for e in entries if e['kind'] == 'items'],
        # Refused actions too: they change nothing, but keep the log's action numbers in step
        'actions': [[e['type'], {k: v for k, v in e.items() if k not in _LOG_ENTRY_KEYS}]
                    for e in entries if e['kind'] == 'action'],
        'fingerprint': _fingerprint(session),
        'log_file': os.path.abspath(path) if path else None,
    }


def _new_fight(data: dict, seed=None, write_log=False) -> GameSession:
    session = GameSession(allow_overtime=data['allow_overtime'])
    if not write_log:
        session.log_dir = 'off'
    session.start(data['encounter'], [tuple(p) for p in data['party']], seed=seed, mode=data['mode'])
    for hero_name, item_ids in data['items']:
        session.equip_items(hero_name, item_ids)
    return session


def load_fight(data: dict) -> tuple[GameSession, bool]:
    """Rebuild a fight from dump_fight's dict. Returns (session, resumed); resumed is False if
    it had to be started over. Raises if this version of the game can't even set it up."""
    try:
        with contextlib.redirect_stdout(io.StringIO()):  # the engine prints as it plays
            session = _new_fight(data, seed=data['seed'])
            for kind, params in data['actions']:
                try:
                    getattr(session, 'action_' + kind)(**params)
                except Exception:  # refused (or failed) the first time too; the fingerprint decides
                    pass
            same = _fingerprint(session) == data['fingerprint']
    except Exception as e:
        print(f"[session_store] fight could not be re-run: {e!r}")
        same = False
    if same:
        if data.get('log_file') and os.path.isfile(data['log_file']):
            session.game_log.continue_file(data['log_file'])
        return session, True
    session = _new_fight(data, write_log=True)
    session.log_messages.append(RESTARTED_NOTE)
    return session, False


# ---------------------------------------------------------------------------
# Campaigns
# ---------------------------------------------------------------------------

_CAMPAIGN_FIELDS = ('week', 'progress', 'runs_ended', 'best_kills', 'phase', 'fight_mode', 'roster',
                    'week_party', 'pending_loot', 'loot_source', 'log')


def dump_campaign(cs: CampaignSession) -> dict:
    data = {f: getattr(cs, f) for f in _CAMPAIGN_FIELDS}
    data['fight'] = dump_fight(cs.current_fight) if cs.current_fight is not None else None
    return data


def load_campaign(data: dict) -> tuple[CampaignSession, bool]:
    """Rebuild a campaign from dump_campaign's dict. Returns (campaign, resumed); resumed is
    False if its fight had to be started over or dropped."""
    # Player save strings never hold a fight or boss loot, so load it as one at the hub
    # (which checks the roster etc.), then put those back.
    cs = CampaignSession._from_payload({**data, 'phase': 'hub', 'pending_loot': [], 'loot_source': None})
    if data['phase'] == 'fight':
        try:
            cs.current_fight, resumed = load_fight(data['fight'])
        except Exception as e:
            print(f"[session_store] campaign fight dropped: {e!r}")
            cs.log.append(FIGHT_LOST_NOTE)
            return cs, False
        cs.phase, cs.fight_mode = 'fight', data['fight_mode']
        return cs, resumed
    cs.pending_loot = data['pending_loot']
    cs.loot_source = data['loot_source']
    cs.phase = 'loot' if data['phase'] == 'loot' else 'hub'
    cs._check_loaded()  # the loot too
    cs.phase, cs.fight_mode = data['phase'], data['fight_mode']
    return cs, True


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------

_KINDS = {'fight': (dump_fight, load_fight), 'campaign': (dump_campaign, load_campaign),
          'duo': (dump_room, load_room)}


class SessionStore:
    """Saved games in one folder. With save_dir None nothing is saved and nothing is found."""

    def __init__(self, save_dir, keep_days: float = 30):
        self.save_dir = save_dir
        self.keep_days = keep_days
        if save_dir:
            os.makedirs(save_dir, exist_ok=True)

    @classmethod
    def from_env(cls):
        save_dir = os.environ.get('TABLERAID_SAVE_DIR') or os.path.join(ROOT, 'saves')
        return cls(None if save_dir.lower() == 'off' else save_dir,
                   keep_days=float(os.environ.get('TABLERAID_SAVE_DAYS') or 30))

    @property
    def enabled(self) -> bool:
        return self.save_dir is not None

    def _path(self, kind: str, session_id: str) -> str:
        name = hashlib.sha256(session_id.encode()).hexdigest()
        if session_id.startswith(PLAYER_PREFIX):
            name = 'player-' + name
        return os.path.join(self.save_dir, f'{name}.{kind}.json')

    def save(self, kind: str, session_id: str, game) -> bool:
        """Write a game's save. A failure (e.g. a full disk) is reported in the server's
        output but doesn't stop the player."""
        if not self.enabled:
            return False
        path = self._path(kind, session_id)
        try:
            data = {'version': SAVE_VERSION, **_KINDS[kind][0](game)}
            with open(path + '.tmp', 'w', encoding='utf-8') as f:
                json.dump(data, f)
            os.replace(path + '.tmp', path)  # so a crash mid-write can't leave half a save
            return True
        except Exception as e:
            print(f"[session_store] could not save {kind}: {e!r}")
            return False

    def load(self, kind: str, session_id: str):
        """(game, resumed) from the save, or None if there isn't a usable one. A save that
        can't be read is set aside as <name>.bad instead of being overwritten."""
        if not self.enabled:
            return None
        path = self._path(kind, session_id)
        try:
            with open(path, encoding='utf-8') as f:
                data = json.load(f)
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as e:
            data, error = None, e
        if data is not None:
            try:
                return _KINDS[kind][1](data)
            except Exception as e:
                error = e
        print(f"[session_store] unusable {kind} save {os.path.basename(path)}: {error!r}")
        with contextlib.suppress(OSError):
            os.replace(path, path + '.bad')
        return None

    def delete(self, kind: str, session_id: str):
        if self.enabled:
            with contextlib.suppress(OSError):
                os.remove(self._path(kind, session_id))

    def purge(self):
        """Delete guests' saves nobody has touched for keep_days."""
        if not self.enabled:
            return
        cutoff = time.time() - self.keep_days * 86400
        for entry in os.scandir(self.save_dir):
            if entry.name.startswith('player-'):
                continue
            if entry.name.endswith(('.fight.json', '.campaign.json', '.duo.json', '.bad', '.tmp')):
                with contextlib.suppress(OSError):
                    if entry.stat().st_mtime < cutoff:
                        os.remove(entry.path)
