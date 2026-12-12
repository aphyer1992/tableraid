"""
Step-by-step play from the command line, one command per move, with the game
kept in a small JSON file. Made for Claude Code (or you) to playtest a fight
without an API key: each command replays the saved action list from the seed,
applies the new actions, saves, and prints the board plus the legal actions.

    python -m playtest.interactive new runs/t1.json --encounter across \
        --party Warrior,Priest,Priest,Priest,Paladin,Mage --seed 3
    python -m playtest.interactive show runs/t1.json
    python -m playtest.interactive act runs/t1.json activate:Mage move:Mage select:4,6
    python -m playtest.interactive undo runs/t1.json 3       # drop the last 3 actions
    python -m playtest.interactive log runs/t1.json          # every round so far
    python -m playtest.interactive rules runs/t1.json        # rules digest + card list + hero kits

`act` applies keys in order and stops at the first one that isn't legal at
that moment (it says which). Keys come from the LEGAL ACTIONS list.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from playtest.sim import PlaytestGame, DEFAULT_MAX_ROUNDS  # noqa: E402


def load(path):
    with open(path, encoding='utf-8') as fh:
        return load_from(json.load(fh))


def save(path, game, spec):
    spec['history'] = game.history
    spec['summary'] = game.summary()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(spec, fh, indent=1)


def show(game, rounds=1):
    print(game.describe())
    recent = game.round_log_text(last_n=rounds + 1)
    if recent:
        print("\nRECENT ROUNDS:\n" + recent)
    if game.over:
        print(f"\nGAME OVER: {game.result}")
        print(game.summary())
        if game.error:
            print("\nENGINE ERROR:\n" + game.error)
        return
    print("\nLEGAL ACTIONS (key | description):")
    for a in game.legal_actions():
        print(f"  {a.key}  |  {a.label}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('new')
    p.add_argument('file')
    p.add_argument('--encounter', required=True)
    p.add_argument('--party', default='Warrior,Paladin,Rogue,Ranger,Mage,Priest')
    p.add_argument('--seed', type=int, default=None)
    p.add_argument('--max-rounds', type=int, default=DEFAULT_MAX_ROUNDS)
    p.add_argument('--items', help='JSON {"Hero name": ["item_id", ...]}')
    p.add_argument('--bonus-energy', type=int, default=0,
                   help='playtest handicap: N times per round, give a hero +1 energy (bonus:<Hero>)')
    for name in ('show', 'log'):
        sub.add_parser(name).add_argument('file')
    p = sub.add_parser('rules')
    p.add_argument('file')
    p.add_argument('--guide', help='advice file to print (default: playtest/general_advice.txt; "none" to skip)')
    p = sub.add_parser('act')
    p.add_argument('file')
    p.add_argument('keys', nargs='+')
    p = sub.add_parser('undo')
    p.add_argument('file')
    p.add_argument('n', type=int, nargs='?', default=1)
    args = ap.parse_args(argv)

    if args.cmd == 'new':
        items = json.loads(args.items) if args.items else None
        game = PlaytestGame(args.encounter, args.party.split(','), seed=args.seed, items=items,
                            max_rounds=args.max_rounds, bonus_energy=args.bonus_energy)
        spec = {'encounter': game.encounter_id, 'party': game.party, 'seed': game.seed, 'items': game.items,
                'max_rounds': game.max_rounds, 'history': []}
        if game.bonus_energy:
            spec['bonus_energy'] = game.bonus_energy
        save(args.file, game, spec)
        show(game)
        return

    game, spec = load(args.file)
    if args.cmd == 'show':
        show(game)
    elif args.cmd == 'log':
        print(game.round_log_text())
    elif args.cmd == 'rules':
        from playtest.llm_agent import RULES, encounter_reference, load_guide
        print(RULES.split('HOW TO ANSWER')[0])
        print(encounter_reference(game))
        guide = load_guide(args.guide)
        if guide:
            print("\nTACTICAL ADVICE:\n" + guide)
    elif args.cmd == 'act':
        for key in args.keys:
            if game.over:
                break
            legal = {a.key for a in game.legal_actions()}
            if key not in legal:
                print(f"STOPPED: '{key}' is not legal right now (nothing after it was applied).\n")
                break
            out = game.apply(key)
            if key == 'end_turn' and out:
                print("Boss turn:\n" + "\n".join(f"  | {ln}" for ln in out[:25]) + "\n")
        save(args.file, game, spec)
        show(game)
    elif args.cmd == 'undo':
        history = game.history[:max(0, len(game.history) - args.n)]
        spec['history'] = history
        game, spec = load_from(spec)
        save(args.file, game, spec)
        show(game)


def load_from(spec):
    game = PlaytestGame(spec['encounter'], spec['party'], seed=spec['seed'], items=spec.get('items'),
                        max_rounds=spec.get('max_rounds', DEFAULT_MAX_ROUNDS),
                        bonus_energy=spec.get('bonus_energy', 0))
    for key in spec['history']:
        game.apply(key)
    return game, spec


if __name__ == '__main__':
    main()
