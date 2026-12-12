"""
Per-round summary of a game log (logs/*.jsonl from game_log.py), so a human
game and a playtest game can be compared on the same numbers.

    python -m playtest.log_stats logs/20261211-142446-204_sael.jsonl [more logs...]

For each round (as it stood when the hero turn ended): boss HP and damage dealt
that round, heroes activated, total party HP, and the boss card. Then totals:
result, rounds, mean boss damage per round, mean activations, undo/restart use.
Playtest games write the same log when PlaytestGame(log_dir=...) is set.
"""

import json
import sys


def summarize(path):
    entries = [json.loads(line) for line in open(path, encoding='utf-8') if line.strip()]
    last_state, rows, prev_boss = None, [], None
    for e in entries:
        if e['kind'] == 'action_result' and 'state' in e:
            last_state = e['state']
        if e['kind'] == 'boss_turn_start' and last_state:
            figs = last_state['figures']
            boss_hp = sum(f['hp'] for f in figs if f['type'] == 'boss')
            heroes = [f for f in figs if f['type'] == 'hero']
            activated = [h['name'] for h in last_state['heroes'] if h.get('activated') and h.get('alive')]
            cards = e.get('cards') or last_state.get('boss_cards') or []
            card = cards[0]['name'] if cards and isinstance(cards[0], dict) else str(cards)[:30]
            rows.append({'round': e['round'], 'boss_hp': boss_hp,
                         'boss_dmg': (prev_boss - boss_hp) if prev_boss is not None else None,
                         'activated': len(activated), 'who': ','.join(a[:2] for a in activated),
                         'party_hp': sum(h['hp'] for h in heroes), 'alive': len(heroes), 'card': card})
            prev_boss = boss_hp
    actions = [e.get('type') for e in entries if e['kind'] == 'action']
    end = next((e for e in reversed(entries) if e['kind'] == 'fight_end'), None)
    print(f"# {path}")
    print(f"{'rnd':>3} {'boss':>4} {'dmg':>4} {'act':>3} {'who':<14} {'partyHP':>7} {'alive':>5}  card (played at end of round)")
    for r in rows:
        dmg = '' if r['boss_dmg'] is None else r['boss_dmg']
        print(f"{r['round']:>3} {r['boss_hp']:>4} {dmg:>4} {r['activated']:>3} {r['who']:<14} {r['party_hp']:>7} {r['alive']:>5}  {r['card']}")
    if rows:
        start = 100 if rows[0]['boss_dmg'] is None else rows[0]['boss_hp']
        dealt = [r['boss_dmg'] for r in rows if r['boss_dmg'] is not None]
        print(f"result: {(end or {}).get('result', '?')}  rounds: {len(rows)}  "
              f"mean boss dmg/round: {sum(dealt) / max(1, len(dealt)):.1f}  "
              f"mean activations: {sum(r['activated'] for r in rows) / len(rows):.1f}  "
              f"undo: {actions.count('undo')}  restart_round: {actions.count('restart_round')}")
    print()


if __name__ == '__main__':
    for p in sys.argv[1:]:
        summarize(p)
