"""
LLM playtester: Claude plays a fight through the same harness the scripted
agents use, then writes a balance debrief.

    pip install anthropic
    ant auth login            # or set ANTHROPIC_API_KEY
    python -m playtest.llm_agent --encounter across --party Warrior,Priest,Priest,Priest,Paladin,Mage \
        --strategy "Stall: keep everyone alive with the healers and wear the boss down slowly" --seed 3

Output goes to playtest_runs/<timestamp>_<encounter>/:
    decisions.jsonl   every model call: what it saw (round), what it chose, its note
    game.json         encounter/party/seed/action list, replayable with playtest.interactive
    rounds.txt        turn-by-turn log of the fight
    debrief.md        the model's balance feedback after the fight

How it plays: each call gets the full board as text, the last couple of rounds,
its own running notes, and the numbered legal actions. It answers with a short
*sequence* of action keys (e.g. activate, move, pick a square, attack, pick a
target); the harness applies them in order while they stay legal and only asks
again when the plan runs out or stops being valid. That keeps a fight to a few
calls per round instead of one per click.

Cost: roughly 2-4 calls per round with ~5-10k input tokens each (the rules part
is prompt-cached), so a 25-round fight is on the order of 100 calls. Use
--effort low and/or a smaller --model for cheap smoke runs.
"""

import argparse
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from playtest.sim import PlaytestGame, play, DEFAULT_MAX_ROUNDS  # noqa: E402

DEFAULT_MODEL = 'claude-opus-5-5'
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

RULES = """You are playtesting Tableraid, a turn-based cooperative boss-fight board game, to help its designer balance encounters.

RULES DIGEST
- 11x11 grid, (x,y) coordinates; the heroes deploy at y=0..1. Heroes act in the hero turn, then the boss turn runs; repeat until the boss dies (victory) or all heroes die (defeat).
- ACTIVATION ECONOMY (the core tension): each hero turn you choose which heroes to activate and in what order. The 1st activation in a round costs that hero 0 energy, the 2nd costs 1, the 3rd costs 2, and so on. Energy is per hero, max 5, regenerates +1 per round, and is also what abilities cost. Unactivated heroes still get attacked and can use abilities marked usable off-turn.
- An activated hero gets one basic move and one basic attack. Some abilities consume the move and/or the attack.
- Movement: orthogonal steps cost 1; diagonal steps alternate 1,2,1,2. Moving through hazard tiles (e.g. lava) deals damage per tile crossed.
- Combat: every point of damage is a separate d6 defense roll; a roll >= the defender's defense stat (physical or elemental) blocks that point. So a LOWER defense number is BETTER for the defender. Defense 4 blocks half; defense 7 blocks nothing.
- Conditions: Burn (1 elemental dmg each end of turn), Bleed (1 physical), Poison (1 true damage, no defense roll), Regen (heal 1 at start of turn), Slowed (move capped at 1), Stunned (no actions), Shielded (absorbs damage 1-for-1).
- Enemy AI: enemies target the nearest hero (by movement needed to get in range); ties go to Taunt-ing heroes, away from Vanish-ed ones, else random.
- The boss's next card is shown during your turn: read it and plan for it.

HOW TO ANSWER
You'll get the board and a list of legal actions, each with a stable key such as `activate:Mage`, `move:Mage`, `select:4,6`, `cast:Mage:0:2`, `attack:Mage`, `end_turn`. Reply with a short sequence of keys to perform in order, e.g. ["activate:Mage", "move:Mage", "select:4,6", "cast:Mage:0:2", "select:5,5"]. Keys for cells you pick after a move/attack/ability (select:x,y) aren't listed until that action starts; you may include the ones you intend and they'll be used if legal. The sequence stops at the first key that isn't legal at that moment and you'll be asked again with the new situation. Include "end_turn" when you're done for the round.
`undo` works like the game's Undo button: it takes back your last action this round (with any squares/targets you picked for it). It does NOT re-roll dice: the same rolls come up if you redo the same thing. Use it to fix sequencing mistakes (e.g. you moved the Ranger into the square the Priest needed), not to fish for rolls.
Keep `note` to a sentence or two: your plan, and anything about the fight's balance you've noticed (it's your memory between calls and feeds your debrief)."""

DECISION_SCHEMA = {
    "type": "object",
    "properties": {
        "actions": {"type": "array", "items": {"type": "string"}},
        "note": {"type": "string"},
    },
    "required": ["actions", "note"],
    "additionalProperties": False,
}


# Fight-agnostic advice for balance runs.  The designer's full notes (with per-boss
# sections) are tactical_advice.txt at the repo root; pass --guide to use them.
DEFAULT_GUIDE = os.path.join(ROOT, 'playtest', 'general_advice.txt')


def load_guide(path=None):
    """Tactical advice for the model (playtest/general_advice.txt by
    default), passed to the model as strategy guidance. Missing file = no guide."""
    path = path or DEFAULT_GUIDE
    if path and os.path.exists(path):
        with open(path, encoding='utf-8') as fh:
            return fh.read().strip()
    return None


def encounter_reference(game):
    """Every card/form text the encounter module defines, plus each hero's kit."""
    import importlib
    enc = game.map.encounter
    module = importlib.import_module(type(enc).__module__)
    seen, lines = set(), []
    for value in vars(module).values():
        cards = value if isinstance(value, list) else (list(value.values()) if isinstance(value, dict) else [])
        for card in cards:
            if isinstance(card, dict) and 'name' in card and 'text' in card and card['name'] not in seen:
                seen.add(card['name'])
                lines.append(f"- {card['name']}: {card['text']}")
    out = [f"ENCOUNTER: {enc.name}. Cards and mechanics it can use:"] + (lines or ["(no card list found)"])
    out.append("\nYOUR HEROES' ABILITIES:")
    for h in game.heroes:
        a = h.archetype
        out.append(f"{h.name}: HP {a['max_health']}, def P{a['physical_def']}/E{a['elemental_def']}, move {a['move']}, "
                   f"attack range {a['attack_range']}, basic dmg {a['physical_dmg']}P+{a['elemental_dmg']}E")
        for ab in h.abilities:
            tags = [t for t, on in (('passive', ab.passive), ('X = energy spent', ab.variable_cost),
                                     ('uses move', ab.move_cost), ('uses attack', ab.attack_cost),
                                     ('usable without activating', ab.usable_off_turn)) if on]
            out.append(f"   - {ab.name} (cost {ab.base_cost()}{'; ' + ', '.join(tags) if tags else ''}): {ab.description}")
    return "\n".join(out)


class LLMAgent:
    def __init__(self, model=DEFAULT_MODEL, effort='medium', strategy=None, log_path=None, fallbacks=True,
                 client=None, guide=None):
        import anthropic
        self.client = client or anthropic.Anthropic()
        self.model = model
        self.effort = effort
        self.strategy = strategy
        self.fallbacks = fallbacks and model in ('claude-opus-5-5', 'claude-fable-5-2', 'claude-sonnet-5-5')
        self.log_path = log_path
        self.plan = []           # queued action keys from the last call
        self.notes = []          # (round, note)
        self.calls = 0
        self.usage = {'input': 0, 'output': 0, 'cache_read': 0, 'cache_write': 0}
        self._system = None
        self.guide = guide if guide is not None else load_guide()

    # ------------------------------------------------------------------
    def choose(self, game, actions):
        legal = {a.key: a for a in actions}
        if len(actions) == 1:
            return actions[0]
        while self.plan:
            key = self.plan.pop(0)
            if key in legal:
                return legal[key]
            self.plan = []       # plan no longer valid; ask again
        keys = self._ask(game, actions)
        for i, key in enumerate(keys):
            if key in legal:
                self.plan = keys[i + 1:]
                return legal[key]
        # Model answered with nothing legal: take the safest option and move on.
        return legal.get('end_turn') or legal.get('cancel') or actions[0]

    def _system_blocks(self, game):
        if self._system is None:
            text = RULES + "\n\n" + encounter_reference(game)
            if self.guide:
                text += "\n\nTHE DESIGNER'S TACTICAL ADVICE (written by an experienced player; follow it):\n" + self.guide
            if self.strategy:
                text += f"\n\nTHE DESIGNER ASKED YOU TO TEST THIS PLAN: {self.strategy}\nPlay it in good faith, then judge whether it works."
            self._system = [{"type": "text", "text": text, "cache_control": {"type": "ephemeral"}}]
        return self._system

    def _ask(self, game, actions, retry=True):
        notes = "\n".join(f"(round {r}) {n}" for r, n in self.notes[-8:]) or "(none yet)"
        listing = "\n".join(f"{a.key}  |  {a.label}" for a in actions)
        user = (f"{game.describe()}\n\nRECENT ROUNDS:\n{game.round_log_text(last_n=2) or '(fight just started)'}"
                f"\n\nYOUR NOTES:\n{notes}\n\nLEGAL ACTIONS NOW (key | description):\n{listing}\n\n"
                "Reply with the sequence of action keys to take next, and a short note.")
        response = self._create(game, user)
        self.calls += 1
        u = response.usage
        self.usage['input'] += u.input_tokens or 0
        self.usage['output'] += u.output_tokens or 0
        self.usage['cache_read'] += getattr(u, 'cache_read_input_tokens', 0) or 0
        self.usage['cache_write'] += getattr(u, 'cache_creation_input_tokens', 0) or 0

        if response.stop_reason == 'refusal':
            data = {"actions": [], "note": "(model declined this request)"}
        else:
            text = next((b.text for b in response.content if b.type == 'text'), '{}')
            try:
                data = json.loads(text)
            except json.JSONDecodeError:
                data = {"actions": [], "note": f"(unparseable reply: {text[:200]})"}
        keys = [k.strip() for k in data.get('actions', []) if isinstance(k, str)]
        if data.get('note'):
            self.notes.append((game.round, data['note']))
        self._log({'round': game.round, 'phase': game.phase, 'n_legal': len(actions), 'actions': keys,
                   'note': data.get('note'), 'stop_reason': response.stop_reason,
                   'usage': {'in': u.input_tokens, 'out': u.output_tokens}})
        if retry and not any(k in {a.key for a in actions} for k in keys):
            return self._ask(game, actions, retry=False)
        return keys

    def _create(self, game, user):
        kwargs = dict(
            model=self.model,
            max_tokens=16000,
            system=self._system_blocks(game),
            messages=[{"role": "user", "content": user}],
            output_config={"effort": self.effort,
                           "format": {"type": "json_schema", "schema": DECISION_SCHEMA}},
        )
        if self.fallbacks:
            return self.client.beta.messages.create(
                betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs)
        return self.client.messages.create(**kwargs)

    def _log(self, record):
        if self.log_path:
            with open(self.log_path, 'a', encoding='utf-8') as fh:
                fh.write(json.dumps(record) + "\n")

    # ------------------------------------------------------------------
    def debrief(self, game):
        summary = game.summary()
        prompt = (
            "The fight is over. Write a balance debrief for the designer (markdown, under ~600 words):\n"
            "1. Outcome and how the fight actually went (turning points, rounds).\n"
            "2. Which boss cards/mechanics were the real threats, and which were trivial.\n"
            "3. Whether the activation economy bit: rounds where you had to activate most heroes, energy starvation.\n"
            "4. Degenerate or dominant strategies you found or suspect (e.g. healer stacking, kiting, stalling), "
            "and whether the strategy you were asked to test works.\n"
            "5. Concrete tuning suggestions, each with the reason.\n"
            "Be candid; say where you're unsure because of dice or your own misplays.\n\n"
            f"RESULT: {json.dumps(summary)}\n\nYOUR NOTES DURING THE FIGHT:\n"
            + "\n".join(f"(round {r}) {n}" for r, n in self.notes)
            + f"\n\nFULL ROUND LOG:\n{game.round_log_text()}"
        )
        kwargs = dict(model=self.model, max_tokens=16000, system=self._system_blocks(game),
                      messages=[{"role": "user", "content": prompt}], output_config={"effort": self.effort})
        if self.fallbacks:
            r = self.client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs)
        else:
            r = self.client.messages.create(**kwargs)
        if r.stop_reason == 'refusal':
            return "(The model declined to write a debrief.)"
        return "\n".join(b.text for b in r.content if b.type == 'text')


def run(encounter, party, seed=None, model=DEFAULT_MODEL, effort='medium', strategy=None,
        max_rounds=DEFAULT_MAX_ROUNDS, out_dir=None, debrief=True, items=None, guide=None):
    stamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    out_dir = out_dir or os.path.join(ROOT, 'playtest_runs', f"{stamp}_{encounter}")
    os.makedirs(out_dir, exist_ok=True)
    game = PlaytestGame(encounter, party, seed=seed, max_rounds=max_rounds, items=items)
    agent = LLMAgent(model=model, effort=effort, strategy=strategy, guide=guide,
                     log_path=os.path.join(out_dir, 'decisions.jsonl'))
    try:
        play(game, agent)
    finally:
        _save(game, agent, out_dir, strategy)
    report = None
    if debrief:
        report = agent.debrief(game)
        with open(os.path.join(out_dir, 'debrief.md'), 'w', encoding='utf-8') as fh:
            fh.write(f"# {game.map.encounter.name}: {'+'.join(party)} (seed {game.seed})\n\n")
            if strategy:
                fh.write(f"Strategy tested: {strategy}\n\n")
            fh.write(f"Result: {json.dumps(game.summary())}\n\n{report}\n")
    return game, agent, out_dir, report


def _save(game, agent, out_dir, strategy):
    with open(os.path.join(out_dir, 'game.json'), 'w', encoding='utf-8') as fh:
        json.dump({'encounter': game.encounter_id, 'party': game.party, 'seed': game.seed,
                   'items': game.items, 'max_rounds': game.max_rounds, 'history': game.history,
                   'strategy': strategy, 'summary': game.summary(),
                   'llm': {'model': agent.model, 'effort': agent.effort, 'calls': agent.calls,
                           'usage': agent.usage}}, fh, indent=1)
    with open(os.path.join(out_dir, 'rounds.txt'), 'w', encoding='utf-8') as fh:
        fh.write(game.round_log_text())
        if game.error:
            fh.write(f"\n\nENGINE ERROR:\n{game.error}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--encounter', required=True)
    ap.add_argument('--party', default='Warrior,Paladin,Rogue,Ranger,Mage,Priest')
    ap.add_argument('--seed', type=int)
    ap.add_argument('--games', type=int, default=1, help='play several seeds in a row (seed, seed+1, ...)')
    ap.add_argument('--model', default=DEFAULT_MODEL)
    ap.add_argument('--effort', default='medium', choices=['low', 'medium', 'high', 'xhigh', 'max'])
    ap.add_argument('--strategy', help='a plan for the model to test, in plain words')
    ap.add_argument('--max-rounds', type=int, default=DEFAULT_MAX_ROUNDS)
    ap.add_argument('--no-debrief', action='store_true')
    ap.add_argument('--guide', help='tactical advice file to give the model (default: playtest/general_advice.txt; "none" to skip)')
    args = ap.parse_args(argv)

    party = args.party.split(',')
    for i in range(args.games):
        seed = None if args.seed is None else args.seed + i
        game, agent, out_dir, report = run(args.encounter, party, seed=seed, model=args.model, effort=args.effort,
                                           strategy=args.strategy, max_rounds=args.max_rounds,
                                           debrief=not args.no_debrief,
                                           guide='' if args.guide == 'none' else load_guide(args.guide))
        print(f"\n== {game.summary()}")
        print(f"   {agent.calls} model calls, tokens: {agent.usage}")
        print(f"   saved to {out_dir}")
        if report:
            print("\n" + report)


if __name__ == '__main__':
    main()
