"""
Where fight logs go, and whose they are. Watch Replay (api/replay.py) plays these logs back.

By default every fight is logged to one folder and Watch Replay lists all of it, which suits
a copy running on your own computer. When hosted for other people, TABLERAID_LOGS_PER_PLAYER
gives each browser its own subfolder, so players see only their own fights. Old logs are
deleted, and logs hold only what a replay needs (game_log.REPLAY_ONLY_FILES). A browser is known by a random id it keeps and sends as X-Player-Id (frontend/src/
api.js); the folder is named after a hash of it, because it comes from the client.

Settings (environment variables):
  TABLERAID_LOG_DIR           folder for the logs; 'off' writes none. Default: logs/ in the repo.
  TABLERAID_LOGS_PER_PLAYER   keep this many fights per browser, listed only there.
                              Unset or 0: one shared folder, nothing deleted.
"""

import contextlib
import contextvars
import hashlib
import os
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_TOTAL_BYTES = 500_000_000  # all players' logs together, so they can't fill the saves' disk

# The X-Player-Id of the request being handled (set in api/main.py)
player_id = contextvars.ContextVar('player_id', default=None)


class PlayerLogs:
    def __init__(self, root, per_player: int = 0, keep_days: float = 30):
        self.root = root  # None: no logs
        self.per_player = per_player
        self.keep_days = keep_days

    @classmethod
    def from_env(cls):
        root = os.environ.get('TABLERAID_LOG_DIR') or os.path.join(ROOT, 'logs')
        return cls(None if root.lower() == 'off' else root,
                   per_player=int(os.environ.get('TABLERAID_LOGS_PER_PLAYER') or 0),
                   keep_days=float(os.environ.get('TABLERAID_SAVE_DAYS') or 30))

    def current_dir(self):
        """The log folder for whoever sent this request, or None if their fights aren't logged."""
        if self.root is None or not self.per_player:
            return self.root
        player = player_id.get()
        return os.path.join(self.root, hashlib.sha256(player.encode()).hexdigest()) if player else None

    def purge(self):
        """With per-player logs: delete all but each player's newest, and any past keep_days
        or MAX_TOTAL_BYTES (oldest first)."""
        if self.root is None or not self.per_player or not os.path.isdir(self.root):
            return
        logs = []
        for folder in os.scandir(self.root):
            if folder.is_dir():
                logs += [(e.stat().st_mtime, e.stat().st_size, folder.path, e.path)
                         for e in os.scandir(folder.path) if e.name.endswith('.jsonl')]
        cutoff = time.time() - self.keep_days * 86400
        kept, total = {}, 0
        for modified, size, folder, path in sorted(logs, reverse=True):
            kept[folder] = kept.get(folder, 0) + 1
            total += size
            if modified < cutoff or kept[folder] > self.per_player or total > MAX_TOTAL_BYTES:
                with contextlib.suppress(OSError):
                    os.remove(path)
        for folder in {log[2] for log in logs}:
            with contextlib.suppress(OSError):  # still has logs in it
                os.rmdir(folder)
