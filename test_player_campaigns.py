#!/usr/bin/env python3
"""
A signed-in player's campaign is kept under the player, not the browser tab: it's there on
their next visit and on other devices, a guest campaign follows them when they sign in, and
nobody else can reach it. Signs its own cookies in place of the main site (see player.py).

Run with:  python test_player_campaigns.py
"""

import json
import os
import sys
import tempfile
import time
from types import SimpleNamespace
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

SAVES = tempfile.mkdtemp(prefix='tableraid_test_saves_')
os.environ['TABLERAID_SAVE_DIR'] = SAVES  # both before api.main, which reads them
os.environ['TABLERAID_LOG_DIR'] = 'off'

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import HTTPException

import api.main as server
import player as player_module

KEY = ec.generate_private_key(ec.SECP256R1())
player_module._keys = {'test': jwt.PyJWK({**json.loads(jwt.algorithms.ECAlgorithm.to_jwk(KEY.public_key())),
                                          'kid': 'test', 'alg': 'ES256'})}
player_module._last_fetch = time.monotonic()  # never ask the real site


def cookie(player_id, name='Ann', key=KEY, expires_in=3600):
    return jwt.encode({'sub': player_id, 'name': name, 'iss': player_module.SITE, 'exp': time.time() + expires_in},
                      key, algorithm='ES256', headers={'kid': 'test'})


def who(tab, token=None):
    """What FastAPI works out before a campaign route runs: (campaign id, tab id, player)."""
    request = SimpleNamespace(cookies={player_module.COOKIE_NAME: token} if token else {})
    tab = server.tab_id(tab)
    player = server.current_player(request)
    return server.campaign_id(tab, player), tab, player


def open_page(tab, token=None, use_tab_campaign=False):
    return server.campaign_open(server.CampaignOpenRequest(use_tab_campaign=use_tab_campaign), *who(tab, token))


def create(tab, token=None, roster=('Warrior',)):
    server.campaign_create(server.CampaignCreateRequest(roster=list(roster)), who(tab, token)[0])


def roster(opened):
    return [r['archetype'] for r in opened['campaign']['roster']] if opened['campaign'] else None


def restart_server():
    server.sessions.clear()
    server.campaign_sessions.clear()


def test_campaign_follows_player():
    create('laptop', cookie('ann'), ['Mage', 'Priest'])
    server.campaign_week_end(who('laptop', cookie('ann'))[0])
    restart_server()
    seen = open_page('phone', cookie('ann', name='Ann with a new name'))
    assert roster(seen) == ['Mage', 'Priest'] and seen['campaign']['week'] == 2
    assert seen['player'] == {'name': 'Ann with a new name'}
    assert roster(open_page('phone', cookie('bob'))) is None
    assert open_page('laptop') == {'player': None, 'tab_campaign_week': None, 'campaign': None, 'fight': None}
    print("✓ test_campaign_follows_player")


def test_guest_campaign_kept_on_sign_in():
    create('g1', roster=['Rogue'])
    assert roster(open_page('g1')) == ['Rogue']
    assert roster(open_page('g1', cookie('carl'))) == ['Rogue']
    restart_server()
    assert roster(open_page('elsewhere', cookie('carl'))) == ['Rogue']
    assert roster(open_page('g1')) is None  # moved, not copied
    print("✓ test_guest_campaign_kept_on_sign_in")


def test_two_campaigns_player_chooses():
    create('d1', cookie('dee'), ['Paladin'])
    create('d2', roster=['Ranger'])
    seen = open_page('d2', cookie('dee'))
    assert roster(seen) == ['Paladin'] and seen['tab_campaign_week'] == 1
    assert roster(open_page('d2')) == ['Ranger']  # still there when signed out
    seen = open_page('d2', cookie('dee'), use_tab_campaign=True)
    assert roster(seen) == ['Ranger'] and seen['tab_campaign_week'] is None
    restart_server()
    assert roster(open_page('d3', cookie('dee'))) == ['Ranger']
    print("✓ test_two_campaigns_player_chooses")


def test_failed_save_keeps_guest_campaign():
    create('f1', roster=['Rogue'])
    save, server.store.save = server.store.save, lambda *args: False
    try:
        open_page('f1', cookie('fay'))
        assert False, "should have failed"
    except HTTPException as e:
        assert e.status_code == 500
    finally:
        server.store.save = save
    restart_server()
    assert roster(open_page('f1')) == ['Rogue']
    print("✓ test_failed_save_keeps_guest_campaign")


def test_only_a_valid_cookie_counts():
    create('e1', cookie('eve'))
    stranger = ec.generate_private_key(ec.SECP256R1())
    for token in ('junk', cookie('eve', key=stranger), cookie('eve', expires_in=-3600)):
        assert open_page('e2', token)['player'] is None and roster(open_page('e2', token)) is None
    try:
        who('player:eve')
        assert False, "a page must not be able to name a player as its tab"
    except HTTPException as e:
        assert e.status_code == 400
    print("✓ test_only_a_valid_cookie_counts")


def test_player_campaigns_never_expire():
    create('p1', cookie('pat'))
    create('p2')
    for entry in os.scandir(SAVES):
        os.utime(entry.path, (0, 0))
    server.store.purge()
    restart_server()
    assert roster(open_page('p1', cookie('pat'))) and not roster(open_page('p2'))
    print("✓ test_player_campaigns_never_expire")


if __name__ == "__main__":
    test_campaign_follows_player()
    test_guest_campaign_kept_on_sign_in()
    test_two_campaigns_player_chooses()
    test_failed_save_keeps_guest_campaign()
    test_only_a_valid_cookie_counts()
    test_player_campaigns_never_expire()
    print("\n🎉 All player campaign tests passed!")
