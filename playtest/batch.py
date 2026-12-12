"""
Batch balance runs: play many seeded games and print a comparison table.

Examples (run from the repo root):

  # calibration: the two balanced fights with a standard party
  python -m playtest.batch --encounter sael como --party Warrior,Paladin,Rogue,Ranger,Mage,Priest -n 200

  # does swapping DPS for healers trivialise a fight?
  python -m playtest.batch --encounter across \
      --party Warrior,Paladin,Rogue,Ranger,Mage,Priest \
      --party Warrior,Paladin,Priest,Priest,Priest,Mage \
      --agent balanced turtle -n 200 --max-rounds 80

  # save every game (seed, result, rounds...) for a spreadsheet
  python -m playtest.batch --encounter sael -n 500 --csv sael_runs.csv

Each row of the table is one (encounter, party, agent) cell. Columns:
  win%        victories
  timeout%    fights still going at --max-rounds (a stall strategy shows up here)
  rnds(win)   median rounds to win
  boss_hp%    mean boss HP left, as a fraction (lower = closer to winning)
  alive       mean heroes alive at the end
  1st_death   median round the first hero died (games where one did)
  errors      games stopped by an engine exception (see --show-errors)
"""

import argparse
import collections
import csv
import os
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from playtest.sim import PlaytestGame, play, DEFAULT_MAX_ROUNDS  # noqa: E402
from playtest.agents import AGENTS  # noqa: E402

DEFAULT_PARTY = 'Warrior,Paladin,Rogue,Ranger,Mage,Priest'


def run_one(job):
    encounter, party, agent_name, seed, max_rounds = job
    game = PlaytestGame(encounter, party, seed=seed, max_rounds=max_rounds)
    play(game, AGENTS[agent_name](seed))
    out = game.summary()
    out['agent'] = agent_name
    out['full_error'] = game.error
    return out


def run_batch(encounters, parties, agents, n, seed0=0, max_rounds=DEFAULT_MAX_ROUNDS, workers=None):
    jobs = [(enc, party, agent, seed0 + i, max_rounds)
            for enc in encounters for party in parties for agent in agents for i in range(n)]
    if workers == 1:
        return [run_one(j) for j in jobs]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(run_one, jobs, chunksize=4))


def _median(xs):
    return statistics.median(xs) if xs else None


def table(results):
    groups = collections.OrderedDict()
    for r in results:
        groups.setdefault((r['encounter'], r['party'], r['agent']), []).append(r)
    header = f"{'encounter':<9} {'party':<46} {'agent':<11} {'n':>4} {'win%':>5} {'timeout%':>8} " \
             f"{'rnds(win)':>9} {'boss_hp%':>8} {'alive':>5} {'1st_death':>9} {'errors':>6}"
    lines = [header, '-' * len(header)]
    for (enc, party, agent), rs in groups.items():
        n = len(rs)
        ok = [r for r in rs if r['result'] != 'error']
        wins = [r for r in ok if r['result'] == 'victory']
        timeouts = [r for r in ok if r['result'] == 'timeout']
        deaths = [r['first_hero_death_round'] for r in ok if r['first_hero_death_round']]
        denom = len(ok) or 1
        lines.append(
            f"{enc:<9} {party[:46]:<46} {agent:<11} {n:>4} "
            f"{100 * len(wins) / denom:>5.0f} {100 * len(timeouts) / denom:>8.0f} "
            f"{_fmt(_median([r['rounds'] for r in wins])):>9} "
            f"{_fmt(100 * statistics.mean(r['boss_hp_frac'] for r in ok) if ok else None):>8} "
            f"{_fmt(statistics.mean(r['heroes_alive'] for r in ok) if ok else None, 1):>5} "
            f"{_fmt(_median(deaths)):>9} {n - len(ok):>6}")
    return "\n".join(lines)


def _fmt(x, digits=0):
    if x is None:
        return '-'
    return f"{x:.{digits}f}"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--encounter', nargs='+', default=['sael', 'como'])
    ap.add_argument('--party', action='append',
                    help=f"comma-separated archetypes; repeat for several parties (default {DEFAULT_PARTY})")
    ap.add_argument('--agent', nargs='+', default=['balanced'], choices=sorted(AGENTS))
    ap.add_argument('-n', type=int, default=100, help='games per cell')
    ap.add_argument('--seed', type=int, default=0, help='first seed (games use seed, seed+1, ...)')
    ap.add_argument('--max-rounds', type=int, default=DEFAULT_MAX_ROUNDS)
    ap.add_argument('--workers', type=int, default=None, help='processes (default: all cores; 1 = no pool)')
    ap.add_argument('--csv', help='write one row per game here')
    ap.add_argument('--show-errors', action='store_true', help='print one traceback per distinct engine error')
    args = ap.parse_args(argv)

    parties = [p.split(',') for p in (args.party or [DEFAULT_PARTY])]
    t0 = time.time()
    results = run_batch(args.encounter, parties, args.agent, args.n, args.seed, args.max_rounds, args.workers)
    print(table(results))
    print(f"\n{len(results)} games in {time.time() - t0:.0f}s")

    errors = collections.Counter(r['error'] for r in results if r['error'])
    if errors:
        print("\nEngine errors (games stopped early):")
        for msg, count in errors.most_common():
            seeds = [r['seed'] for r in results if r['error'] == msg][:5]
            print(f"  {count:>4} x {msg}   e.g. seeds {seeds}")
        if args.show_errors:
            shown = set()
            for r in results:
                if r['error'] and r['error'] not in shown:
                    shown.add(r['error'])
                    print(f"\n--- {r['encounter']} {r['party']} {r['agent']} seed {r['seed']} ---\n{r['full_error']}")

    if args.csv:
        fields = [k for k in results[0] if k != 'full_error']
        with open(args.csv, 'w', newline='') as fh:
            w = csv.DictWriter(fh, fieldnames=fields, extrasaction='ignore')
            w.writeheader()
            w.writerows(results)
        print(f"wrote {args.csv}")


if __name__ == '__main__':
    main()
