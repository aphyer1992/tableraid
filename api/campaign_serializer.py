"""Serializer for CampaignSession → dict for frontend."""

from api.campaign_session import CAMPAIGN_FIGHTS, fights_for_mode, fight_is_built
from api.serializers import serialize_session
from items import active_item_positions, get_item


def _serialize_roster_entry(r):
    active = active_item_positions(r['loot'])
    return {
        'hero_id': r['hero_id'],
        'seat': r.get('seat', 0),  # whose hero it is, in a two-player campaign
        'archetype': r['archetype'],
        'display_name': r['display_name'],
        'loot': [{**get_item(iid).to_dict(), 'active': i in active} for i, iid in enumerate(r['loot'])],
    }


def _serialize_run(cs, mode):
    """One mode's run this week: its fights in order, each 'done' / 'next' / 'upcoming'."""
    index = cs.progress[mode]
    return {
        'mode': mode,
        'status': cs.run_status(mode),  # open | wiped | cleared | unbuilt
        'next_index': index,
        'farm_rolls': cs.farm_rolls(mode),  # None = next fight can't be farmed
        'fights': [
            {
                'id': f['id'],
                'name': f['name'],
                'built': fight_is_built(f, mode),
                'loot': f.get('loot', False),
                'final': f.get('final', False),
                'state': 'done' if i < index else 'next' if i == index else 'upcoming',
                'best_rolls': cs.best_kills[mode].get(f['id']),  # best kill so far, None if never beaten
            }
            for i, f in enumerate(fights_for_mode(mode))
        ],
    }


def _serialize_fight_loot(cs):
    """Loot the fight in progress has earned so far, and what the next damage milestone adds."""
    f = cs.current_fight
    boss = cs.current_boss()
    if f is None or boss is None or not boss.get('loot'):
        return None
    next_milestone = f.next_damage_milestone()
    return {
        'rolls': cs.fight_loot_rolls(),
        'next_milestone': next_milestone,
        'next_rolls': cs.loot_rolls(next_milestone),
    }


def serialize_campaign(cs):
    boss = cs.current_boss()
    return {
        'week': cs.week,
        'runs': [_serialize_run(cs, m) for m in cs.modes],
        'fight_mode': cs.fight_mode,
        # The campaign's score, in dungeon order (api/leaderboard.py)
        'first_kills': [{'id': f['id'], 'name': f['name'], 'replay': cs.first_kills[f['id']]['replay'] is not None,
                         **{k: cs.first_kills[f['id']][k] for k in ('week', 'overtime', 'mode')}}
                        for f in CAMPAIGN_FIGHTS if f['id'] in cs.first_kills],
        'verified': cs.verified,  # may go on the leaderboard
        'fight_loot': _serialize_fight_loot(cs),
        'current_boss': {'id': boss['id'], 'name': boss['name'], 'mode': cs.fight_mode} if boss else None,
        'phase': cs.phase,
        'roster': [_serialize_roster_entry(r) for r in cs.roster],
        'week_party': cs.week_party,
        'max_party_size': cs.max_party(),
        'pending_loot': [get_item(iid).to_dict() for iid in cs.pending_loot],
        'loot_source': cs.loot_source,
        'log': cs.log[-20:],
    }


def serialize_campaign_response(cs):
    """Standard envelope returned by all campaign endpoints."""
    return {
        'campaign': serialize_campaign(cs),
        'fight': serialize_session(cs.current_fight) if cs.current_fight is not None else None,
    }
