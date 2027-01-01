# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Tableraid is a turn-based tabletop-style boss-battle simulation: heroes fight bosses/minions on a grid (11x11 unless the encounter says otherwise) with D&D-style movement rules. The core engine (`map.py`, `figure.py`, `heroes/`, `encounters/`, `items/`, `events.py`, `conditions.py`, `combat_helpers.py`) is pure Python with no UI dependency, driven by **`frontend/` + `api/`** — a React/Vite web frontend talking to a FastAPI backend.

An earlier tkinter UI (`ui.py`) has been removed; the `GameController` interface (`hero_move`, `hero_attack`, `choose_friendly_target`, `execute_attack`, ...) it used to share with the web controller is still duck-typed rather than a formal base class, which is why effect code never imports FastAPI directly — it just calls these methods on whatever controller is passed in.

**For deeper detail, read these before working in the relevant area** (kept separate from this file so they don't go stale together):
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — the API/session/campaign layer and web frontend, in depth.
- [docs/HOSTING.md](docs/HOSTING.md) — deploying it (Dockerfile, settings, disk) and what a website linking to it needs to know.
- [docs/GAME_DESIGN.md](docs/GAME_DESIGN.md) — rules and design intent (hero activation economy, movement, combat resolution, conditions, targeting).
- [docs/ENCOUNTER_DESIGNS.md](docs/ENCOUNTER_DESIGNS.md) — campaign order, normal/heroic tuning, and design notes for the unbuilt fights.
- [docs/CONTENT_STATUS.md](docs/CONTENT_STATUS.md) — which encounters/systems are finished vs. in-progress; treat as a snapshot, not gospel — check git history/code if it looks stale.

## Commands

```bash
# Run the web backend (from repo root)
python -m uvicorn api.main:app --reload

# Run the web frontend (from frontend/)
npm run dev        # dev server
npm run build       # production build

# Tests — plain scripts, not pytest/unittest; each just asserts and prints, run the whole file
python test_movement.py     # pathfinding/movement (diagonal cost, hazards, flee, vanish)
python test_api.py          # API/GameSession action flow
python test_command_checks.py # server refuses illegal commands without relying on the UI, and refusals change nothing
python test_events.py       # event system
python test_combat_meter.py # Recount-style damage/healing meter (combat_meter.py)
python test_restart.py      # undo / restart round restores the whole fight (dead minions, listeners)
python test_duo.py          # two-player fights: both acting at once, votes, saves, the 2x2 boss (api/duo.py)
python test_duo_campaign.py  # the two-player campaign: rosters, votes, sharing out loot, saves (api/duo_campaign.py)
python test_duo_como.py     # the two-player Comorragh, choices in the enemy turn, picking the boss in the lobby
python test_session_store.py # fights and campaigns survive a server restart (api/session_store.py)
python test_player_campaigns.py # signed-in players' campaigns (player.py cookie, /api/campaign/open)
python test_leaderboard.py  # campaign scores: ranking, submitting, surviving a restart (api/leaderboard.py)
python test_replay_sharing.py # replays saved as files and opened by someone else (api/replay.py)
python test_player_logs.py # hosted: Watch Replay lists only that browser's fights, old logs are deleted (api/player_logs.py)
python test_player_info.py  # hover explanations + How to Play data (stats, notes, why an ability can't be used)
python test_como_items.py   # Comorragh loot items (Pain and Suffering set, Hellchargers, ...)
python test_sael_items.py   # Sa'el loot items (Icicle Shards)
python test_item_slots.py   # one item per slot, swapping, old saves
python test_campaign_modes.py # normal/heroic encounters, single-fight items, campaign runs + final fight
python test_placeholder_fights.py # line of sight + Blazing Ramparts
python test_aveliss.py      # Aveliss: Consorts, Spirits, Deathbolts, her cards, Poison, two players
python test_smite.py        # Mr. Smite, the tutorial fight + per-encounter party size
python test_darkstar.py     # Darkstar, the experimental black hole fight + pausing the enemy turn for a choice
python test_hazard_enemy.py # diagnostic script for a specific hazard-pathfinding edge case

# Game logs — every web-app fight is logged to logs/<time>_<encounter>.jsonl (format: game_log.py docstring)
python review_log.py        # readable turn-by-turn report of the newest log (--states, --round N)

# Lint (see .pylintrc for disabled checks — mostly style rules are off, design/correctness checks stay on)
pylint *.py heroes/*.py encounters/*.py items/*.py api/*.py
```

There's no single "run all tests" entrypoint — run the test files individually. Each test file's `if __name__ == "__main__":` block lists its own test functions in order.

## Architecture

### Core engine

- **`map.py`** — central game state: grid of cells containing `Figure`s, pathfinding (`bfs`, `bfs_with_hazards`, Pareto-optimal over move cost vs. hazard damage), `deal_damage()` defense rolls, turn management (`begin_hero_turn`, `execute_boss_turn`).
- **`figure.py`** — base entity: types `HERO`/`BOSS`/`MINION`/`OBSTACLE`/`MARKER`, stats (health, defenses, damage, movement), `conditions` dict, `active_effects` for temporary modifiers, `targeting_parameters` for visibility/priority.
- **`heroes/hero.py`** — wraps `Figure` with the energy system: activating a hero costs `map.heroes_activated` energy (0 for the first activated this round, 1 for the second, etc.), regenerating 1/turn up to `max_energy`. See GAME_DESIGN.md for why this is the central strategic tension.
- **`heroes/ability.py`** / **`ability_effects.py`** — ability costs (`energy_cost`, `move_cost`, `attack_cost`, `variable_cost`) and their effects.
- **`events.py`** (`EventManager`, observer pattern) + **`game_events.py`** (`GameEvent` enum) — `map.events.register(GameEvent.X, callback)` / `.trigger(GameEvent.X, **kwargs)`. This is the backbone most cross-cutting behavior (conditions, items, ability effects) hooks into.
- **`game_conditions.py`** (the `Condition` enum) + **`conditions.py`** (listeners that tick/apply them) — status effects like Burn, Bleed, Poison, Regen, Slowed, Stunned, Shielded.
- **`event_helpers.py`** — reusable primitives for effect code: `modify_stat_temporarily` (delta a stat, auto-revert on an event) and `register_temporary_listener`/`schedule_callback` (auto-deregistering listeners). Prefer these over hand-rolled revert logic.
- **`line_of_sight.py`** — `squares_on_line`, `first_figure_on_line`, `has_line_of_sight`: which squares a centre-to-centre line crosses and what's first in the way (Aveliss's Death Bolt, Ramparts archers).
- **`combat_helpers.py`** — `aoe_attack`/`aoe_attack_adjacent`/`aoe_attack_all_heroes`, which duck-type on being passed a UI (has `execute_attack`) or a raw `map`, so the same function serves hero abilities and enemy/card effects. `chain_effect` is for any attack or heal that jumps from target to target (Shaman's Arcs, Chain of Demise): it picks each next target and animates the jump from the previous one.
- **`encounters/`** — one file per boss (`encounter_sael.py`, `encounter_como.py`, `encounter_across.py`) subclassing `EncounterBase` (`setup_map()`, `perform_boss_turn()`, `get_boss_display_info()`), plus a `card_effects_*.py` per boss and shared `enemy_ai.py` for targeting.
- **`items/`** — boss-specific gear (`sael_items.py`, `como_items.py`), registered in `items/__init__.py` and dropped via `BOSS_LOOT_TABLES` in `api/campaign_session.py`; `Item.apply(hero, map)` runs once at fight start, usually registering an event listener. A hero uses one item per slot, the latest they got or swapped to (`active_item_ids`).
- **`game_state_snapshot.py`** — copies the whole fight graph (map, encounter, figures, heroes, controller, event-listener closures, RNG state) for Undo and "Restart Round"; restore swaps a fresh copy in rather than patching state. Objects outside the fight that a listener closes over (e.g. `GameSession`) must be passed as `pinned`. See ARCHITECTURE.md.

### API / web layer (`api/`)

`GameSession` (one `Map` + heroes for a single fight) exposes `action_*` methods that the FastAPI routes in `api/main.py` call. `GameController` implements the engine's duck-typed controller interface: instead of drawing anything, it stores a `pending_interaction` dict describing what the player needs to click next, which `action_select` resolves. `CampaignSession` sits above single fights: roster, week, boss order, loot. Sessions live in memory (`sessions: dict[str, GameSession]`), keyed by client-generated UUID, and `session_store.py` saves each one to `saves/` after every command so it survives a server restart — no database. A signed-in player's campaign is keyed by player instead (`campaign_id` in `api/main.py`); accounts belong to the main site, and `player.py` is its file, copied unchanged. Routes that change a game use `@command`, ones that only read use `@one_at_a_time`; a test that imports `api.main` should set `TABLERAID_SAVE_DIR=off` first. Full details in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

### Frontend (`frontend/src/`)

React + Vite, no game logic of its own — every action posts to `/api/action` or `/api/campaign/fight/action` and re-renders from the full state snapshot the server returns. `App.jsx` is the top-level state machine (`HomeScreen` → `SetupScreen`/`CampaignSetupScreen` → the fight itself → `CampaignScreen`); `api.js` is the fetch wrapper.

## Adding new content

- **New hero**: add an archetype dict to `heroes/hero_archetypes.py`; add abilities in `ability.py` with effects in `ability_effects.py`.
- **New encounter**: subclass `EncounterBase`, implement `setup_map()` and `perform_boss_turn()`, add a `card_effects_*.py` file, and target the `GameController` interface. Accept `mode` in `__init__`, list `MODES`, and put normal/heroic numbers in `TUNING`. Set `PARTY_SIZE` if it doesn't take 6 heroes, and `TUTORIAL = True` for a tutorial fight (listed under Tutorial on the home screen, never in the campaign), or `EXPERIMENTAL = True` for one that is just being tried out (its own group under Single Encounter, never in the campaign). For a campaign fight, register it under its id in `CAMPAIGN_FIGHTS` (see docs/ENCOUNTER_DESIGNS.md). Explain its figures to players in `get_figure_notes()` (and `get_figure_attack()` if an attack isn't just the figure's stats), with numbers from `TUNING` or the constants the effect uses. Its cards go in the encyclopedia through `get_card_reference()`, which by default lists `self.card_list`.
- **New item**: add it to its boss's `items/<boss>_items.py` `ALL_ITEMS`, rate it per hero in `items/item_ratings.py`, then run `python item_coverage.py` to regenerate [docs/ITEM_COVERAGE.md](docs/ITEM_COVERAGE.md) (`--check` fails on unrated items).
- **New condition**: add to the `Condition` enum in `game_conditions.py`, add a listener in `conditions.py`, add display config (icon plus the name and explanation players read) in `effects_display.py`.
- Effect/card code should call the controller's duck-typed methods (`hero_attack`, `execute_attack`, etc.) rather than assuming a concrete controller — this is what keeps the engine UI-agnostic.
