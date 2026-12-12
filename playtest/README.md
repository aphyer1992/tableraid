# Automated playtesting

Tools for testing fights without playing them yourself. Everything here drives
`api/game_session.GameSession` headlessly through the same `action_*` methods the
web UI uses, so a playtest runs exactly the code a real game runs (bugs included).
Nothing under `playtest/` changes game files.

| File | What it's for |
|---|---|
| `sim.py` | The harness: `PlaytestGame(encounter, party, seed)`, `legal_actions()`, `apply()`, text board view, per-round log, summary stats, deterministic replay. |
| `agents.py` | Scripted players: `random`, and a generic greedy bot in three styles: `balanced`, `aggressive`, `turtle` (heal first, DPS only act when cheap, ranged hang back). |
| `batch.py` | Plays hundreds of seeded games and prints a comparison table (win %, timeouts, rounds, boss HP left, first death). |
| `llm_agent.py` | Claude plays a fight via the Anthropic API, then writes a balance debrief. Can be told to test a specific plan. |
| `interactive.py` | One-command-per-move CLI with the game saved as JSON: lets Claude Code (or you) play a fight turn by turn, no API key needed. |
| `test_playtest.py` | Checks for the harness itself. |

Run everything from the repo root.

## 1. Quick batch comparisons (free, minutes)

```bash
python -m playtest.batch --encounter sael como --agent balanced aggressive turtle -n 200
python -m playtest.batch --encounter across \
    --party Warrior,Paladin,Rogue,Ranger,Mage,Priest \
    --party Warrior,Paladin,Priest,Priest,Priest,Mage \
    --agent balanced turtle -n 200 --max-rounds 80 --csv across.csv
```

Read new encounters **relative to Sa'el and Comorragh under the same bot and
party**, not as absolute win rates. The bot has no encounter-specific
knowledge (it reads danger zones, incoming-impact markers and hazards off the
board, but doesn't plan around the boss's next card), so it loses fights a
human wins. What it's good for: "Across with 3 Priests loses its boss 40% of
its HP by round 20, vs 15% for Sa'el", "turtle runs time out instead of dying",
and finding crashes (it plays thousands of turns). `boss_hp%` is the most
useful column while win rates are near zero.

## 2. LLM playtests (API cost, best signal)

```bash
pip install anthropic
ant auth login          # or set ANTHROPIC_API_KEY
python -m playtest.llm_agent --encounter across --party Warrior,Paladin,Priest,Priest,Priest,Mage \
    --strategy "Stall: keep everyone alive with the healers and wear the boss down slowly" \
    --seed 3 --games 3
```

Claude gets the rules digest, every card text in the encounter, each hero's
kit, the board as text, and the legal moves; it answers with a few moves at a
time and keeps notes, then writes `debrief.md` (threats, whether the
activation economy bit, dominant strategies, tuning suggestions). Each run is
saved under `playtest_runs/` with a replayable `game.json`.

Defaults: `claude-opus-5-5`, effort `medium`, with server-side refusal fallbacks
turned on (`fallbacks: "default"`; harmless otherwise). Use `--effort low` or
`--model claude-sonnet-5-5` for cheaper runs. Expect roughly 2-4 model calls
per round. If Claude Code warns that its own `/login` is expiring, run `/login`
before `ant auth login`, or Claude Code can switch to that sign-in and bill
the Console organization.

## 3. Let Claude Code play (no API key)

Ask Claude Code something like *"Playtest Across the Wall with
Warrior,Paladin,Priest,Priest,Priest,Mage using playtest/interactive.py, try to
stall the boss down, and tell me whether it's too easy."* It can drive:

```bash
python -m playtest.interactive new runs/t1.json --encounter across --party Warrior,Paladin,Priest,Priest,Priest,Mage --seed 3
python -m playtest.interactive rules runs/t1.json      # rules digest, card list, hero kits
python -m playtest.interactive act runs/t1.json activate:Priest cast:Priest:0:1 select:4,1 end_turn
python -m playtest.interactive undo runs/t1.json 2
python -m playtest.interactive log runs/t1.json
```

## Reproducing a game

Games are deterministic given encounter, party, items, seed and the action
list. `playtest.sim.replay(...)` or `interactive.py show` on a saved
`game.json` rebuilds any game exactly. Pass `log_dir=` to `PlaytestGame` to
also write the full `game_log.py` JSON-lines log for `review_log.py`.

## Things the harness works around (game bugs, not rules)

- **Across the Wall declares victory as soon as anything dies in the gauntlet**:
  `GameSession` wins when no BOSS is on the map, which is true until Bonfazz
  spawns. The harness keeps playing in that case (`_undo_false_gauntlet_victory`).
- **Comorragh's Visage of Terror crashes the web game**: it still drives the old
  tkinter UI (`ui.draw_map()`, `ui.select_cmd`). The harness stubs the redraws and
  offers the flee squares as `flee:x,y` actions (`_install_legacy_ui_shim`).
- `Map.distance_between` runs a full BFS per call; simulations patch in a closed
  form (checked equal on every square pair by `test_playtest.py`), which makes
  games about 20x faster. Only in the playtest process; the files are untouched.

Any other engine exception stops that game with `result='error'` and the
traceback; `batch.py --show-errors` prints one per distinct error.

## Balance-run protocol (LLM player)

- Advice: give the LLM `playtest/general_advice.txt` (fight-agnostic) plus the encounter's rules, and nothing fight-specific.  Anything it learns about a fight should come from its own failed runs, written down per fight between runs (e.g. `playtest/notes/<encounter>.txt`).  `interactive rules` and `llm_agent` now print `general_advice.txt` by default (`--guide tactical_advice.txt` for the designer's full notes).  `playtest/notes/sael.txt` holds Claude's Sa'el lessons from this thread: keep it away from a fresh calibration session.
- Handicap: start runs with `--bonus-energy 1`.  Once per round, during the hero turn, the player may use `bonus:<Hero>` to give one living hero +1 energy (capped at their max).  This is a playtest-only handicap, not a game rule; it is stored in the run file (`bonus_energy`) so replays and the replay viewer reproduce it.

    python -m playtest.interactive new runs/x.json --encounter sael --seed 1 --bonus-energy 1
