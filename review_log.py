#!/usr/bin/env python3
"""
Print a game log (logs/*.jsonl, written by game_log.py) as a readable turn-by-turn report.

    python review_log.py                    # newest log in logs/
    python review_log.py logs/<file>.jsonl  # a specific log
    python review_log.py --states           # also print the board after every action
    python review_log.py --round 3          # only round 3
"""

import argparse
import glob
import json
import os
import sys


def fmt_pos(p):
    return f"({p[0]},{p[1]})" if p else "(off map)"


def fmt_state(state, indent='      '):
    lines = []
    for f in state.get('figures', []):
        if f['type'] in ('marker',):
            continue
        conds = ', '.join(f"{k} {v}" for k, v in (f.get('conditions') or {}).items() if v)
        effs = ', '.join(f"{k}={v}" for k, v in (f.get('effects') or {}).items() if v not in (0, False, None, [], {}))
        extra = '; '.join(x for x in (conds, effs) if x)
        lines.append(f"{indent}{f['name']:<22} {fmt_pos(f['pos']):<8} HP {f['hp']}/{f['max_hp']}"
                     + (f"  [{extra}]" if extra else ''))
    for h in state.get('heroes', []):
        if not h['alive']:
            lines.append(f"{indent}{h['name']:<22} DEAD")
            continue
        flags = []
        if h['activated']:
            flags.append('activated')
            if h['move_available']:
                flags.append('move left')
            if h['attack_available']:
                flags.append('attack left')
        if h['abilities_used']:
            flags.append('used: ' + ', '.join(h['abilities_used']))
        lines.append(f"{indent}{h['name']:<22} energy {h['energy']}/{h['max_energy']}  {' | '.join(flags)}")
    for c in state.get('boss_cards', []):
        lines.append(f"{indent}Boss card: {c.get('name')}" + (f" — {c.get('text')}" if c.get('text') else ''))
    return '\n'.join(lines)


def fmt_action(e):
    args = {k: v for k, v in e.items() if k not in ('seq', 'kind', 'round', 'phase', 'action', 'type')}
    return f"{e['type']}" + (f" {args}" if args else '')


def describe(e, show_states):
    k = e['kind']
    if k == 'fight_start':
        party = ', '.join(p['name'] for p in e['party'])
        return f"FIGHT: {e['encounter_name']} with {party} (started {e['started_at']})"
    if k == 'items':
        return f"   {e['hero']} carries: {', '.join(e['items']) or '(nothing)'}"
    if k == 'loadout':
        out = ['Party loadout:']
        for h in e['heroes']:
            abil = ', '.join(f"{a['name']}" + (f" [{a['hotkey']}]" if a.get('hotkey') else '') for a in h['abilities'])
            out.append(f"   {h['name']}: HP {h['hp']}, def {h['phys_def']}/{h['elem_def']}, move {h['move']} — {abil}")
        return '\n'.join(out)
    if k == 'round_start':
        return f"\n=== ROUND {e['round']} ===\n" + fmt_state(e['state'])
    if k == 'action':
        return f"  > {fmt_action(e)}"
    if k == 'action_rejected':
        return f"    (rejected: {e['error']})"
    if k == 'action_result':
        if e['type'] in ('undo', 'undo_placement', 'restart_round'):
            return f"    [{e['type']}: rolled back; board is now]\n" + fmt_state(e['state'])
        out = []
        if e.get('pending_choice'):
            pc = e['pending_choice']
            out.append(f"    ...waiting on {pc['hero']} to choose ({pc['type']}, {len(pc['valid_choices'])} options)")
        if show_states:
            out.append(fmt_state(e['state']))
        return '\n'.join(out) if out else None
    if k == 'damage':
        rolls = ' '.join(f"{r['type'][0]}{r['roll']}{'✓' if r['blocked'] else '✗'}" for r in e['rolls'])
        total = e['physical'] + e['elemental']
        return (f"    {e['target']} hit by {e['source']}: rolls [{rolls}] (need ≥ def) → "
                f"{total} dmg ({e['physical']}P/{e['elemental']}E), HP {e['hp_before']}→{max(0, e['hp_before'] - total)}")
    if k == 'heal':
        return f"    {e['target']} healed {e['amount']} by {e['source']} → HP {e['hp_after']}"
    if k == 'move':
        return f"    {e['figure']} moves {fmt_pos(e['from'])} → {fmt_pos(e['to'])}"
    if k == 'condition_added':
        return f"    {e['figure']} gains {e['condition']} {e['amount']} (now {e['now']})"
    if k == 'condition_removed':
        return f"    {e['figure']} loses {e['condition']}"
    if k == 'figure_added':
        return f"    + {e['figure']} appears at {fmt_pos(e['pos'])}"
    if k == 'figure_removed':
        return None  # 'death' covers the interesting case
    if k == 'death':
        return f"    ✝ {e['figure']} dies"
    if k == 'hero_activated':
        return f"    {e['hero']} activates (energy now {e['energy_after']})"
    if k == 'boss_turn_start':
        cards = '; '.join(c.get('name', '?') for c in e['boss_cards'])
        return f"  --- Boss turn (card on display: {cards}) ---"
    if k == 'boss_turn_end':
        return "  --- End boss turn ---"
    if k == 'print':
        return f"    · {e['text']}"
    if k == 'fight_end':
        return f"\n*** {e['result'].upper()} in round {e['round']} ***\n" + fmt_state(e['state'])
    return f"    {k}: {e}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('path', nargs='?')
    ap.add_argument('--states', action='store_true', help='print the board after every action')
    ap.add_argument('--round', type=int)
    args = ap.parse_args()

    path = args.path
    if path is None:
        logs = sorted(glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'logs', '*.jsonl')),
                      key=os.path.getmtime)
        if not logs:
            sys.exit('No logs found in logs/')
        path = logs[-1]
    print(f"# {path}")
    with open(path, encoding='utf-8') as f:
        for line in f:
            if not line.strip():
                continue
            e = json.loads(line)
            if args.round is not None and e.get('round') != args.round and e['kind'] not in ('fight_start', 'loadout'):
                continue
            text = describe(e, args.states)
            if text:
                print(text)


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main()
