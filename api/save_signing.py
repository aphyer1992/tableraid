"""
Signs the save strings players export, so that an imported one can be told from one somebody edited
or made up. An unsigned string still loads, but its campaign can't go on the leaderboard
(CampaignSession.verified).

The signature is one more field of the string's JSON, an HMAC of the rest. The key is made the first
time it's needed and kept as signing.key in the save folder: without it (a new disk, or saving off and
a restart) earlier exports count as unsigned.
"""

import base64
import hashlib
import hmac
import json
import os
import secrets


class SaveSigner:
    def __init__(self, save_dir=None):
        self.key = secrets.token_bytes(32)
        if save_dir:
            path = os.path.join(save_dir, 'signing.key')
            try:
                with open(path, 'x', encoding='ascii') as f:
                    f.write(self.key.hex())
            except FileExistsError:
                with open(path, encoding='ascii') as f:
                    self.key = bytes.fromhex(f.read().strip())
                if len(self.key) < 32:
                    raise ValueError(f"{path} is damaged. Delete it to have a new one made.")

    def _signature(self, payload: dict) -> str:
        return hmac.new(self.key, json.dumps(payload, sort_keys=True).encode(), hashlib.sha256).hexdigest()

    def sign(self, save_string: str) -> str:
        payload = json.loads(base64.b64decode(save_string))
        payload['signature'] = self._signature(payload)
        return base64.b64encode(json.dumps(payload).encode()).decode()

    def is_signed(self, save_string: str) -> bool:
        try:
            payload = json.loads(base64.b64decode(save_string))
            return hmac.compare_digest(payload.pop('signature'), self._signature(payload))
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            return False
