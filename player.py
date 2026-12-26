"""Tells a game's Python server who is playing.

Copy this file into the game's repo and add `pyjwt[crypto]` to its requirements. In a route:

    player = player_from_cookie(request.cookies.get(COOKIE_NAME))
    if player is None: ...            # a guest
    else: player.id, player.name      # signed in

Save things under `player.id`, which never changes. `player.name` is for showing on screen; the
player can change it. Anything that goes wrong here means "guest", so a game never stops working
because of accounts.
"""

import json
import logging
import os
import threading
import time
import urllib.request
from dataclasses import dataclass

import jwt

COOKIE_NAME = 'player'
SITE = os.environ.get('PLAYER_SITE', 'https://aphyerlight.com')
KEYS_URL = SITE + '/.well-known/player-keys.json'
RETRY_SECONDS = 60

_keys = {}
_last_fetch = None
_lock = threading.Lock()


@dataclass(frozen=True)
class Player:
    id: str
    name: str


def player_from_cookie(token):
    """The signed-in Player, or None for a guest."""
    if not token:
        return None
    try:
        key = _public_key(jwt.get_unverified_header(token).get('kid'))
        if key is None:
            return None
        claims = jwt.decode(token, key, algorithms=['ES256'], issuer=SITE, leeway=30,
                            options={'require': ['exp', 'iss', 'sub']})
        return Player(id=claims['sub'], name=claims['name'])
    except (jwt.PyJWTError, KeyError):
        return None


def _public_key(kid):
    """The site's public key, fetched when first needed and then remembered."""
    global _keys, _last_fetch
    with _lock:
        due = _last_fetch is None or time.monotonic() - _last_fetch > RETRY_SECONDS
        if kid not in _keys and due:
            _last_fetch = time.monotonic()
            try:
                # Cloudflare can refuse Python's default User-Agent, so send another.
                request = urllib.request.Request(KEYS_URL, headers={'User-Agent': 'game-server'})
                with urllib.request.urlopen(request, timeout=5) as response:
                    keys = json.load(response)['keys']
                _keys = {key['kid']: jwt.PyJWK(key) for key in keys}
            except Exception:  # pylint: disable=broad-except
                logging.getLogger(__name__).exception('Could not fetch player keys; treating players as guests')
        return _keys.get(kid)
