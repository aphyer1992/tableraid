# Architecture Reference

Complements the top-level `CLAUDE.md` (which covers the core engine at a
glance). This goes deeper on the layers CLAUDE.md doesn't cover in detail:
the API/session/campaign layer and the web frontend. See also
[GAME_DESIGN.md](GAME_DESIGN.md) for rules/intent and
[CONTENT_STATUS.md](CONTENT_STATUS.md) for what's finished vs. in progress.

## Layer overview

```
frontend/ (React, Vite)  --HTTP-->  api/main.py (FastAPI)
                                         |
                              api/game_session.py (GameSession)
                              api/campaign_session.py (CampaignSession)
                                         |
                              api/game_controller.py (GameController)
                                         |
                    map.py / figure.py / heroes/ / encounters/ / items/
                              (pure-Python game engine, no UI deps)
```

The engine (`map.py`, `figure.py`, `heroes/`, `encounters/`, `items/`,
`events.py`, `conditions.py`, `combat_helpers.py`) has **no UI dependency**.
`api/game_controller.py`'s `GameController` implements a duck-typed
interface that ability effects and card effects call: `hero_move`,
`hero_attack`, `choose_friendly_target`, `execute_attack`. This is why
`ability_effects.py` and `encounters/card_effects_*.py` never import
FastAPI directly — they just call `ui.hero_attack(...)` etc. on whatever
controller is passed in. (An earlier tkinter UI, `ui.py`, implemented the
same interface before it was removed — the interface stayed duck-typed
rather than becoming a formal base class.)

## API / session layer (`api/`)

- **`game_session.py` — `GameSession`**: owns one `Map` + one list of
  `Hero`s for a single fight. Exposes `action_*` methods (`action_place_hero`,
  `action_activate_hero`, `action_basic_move`, `action_basic_attack`,
  `action_cast_ability`, `action_select`, `action_end_turn`,
  `action_restart_round`, `action_cancel`). `phase` is one of `idle`,
  `placement`, `hero_turn`, `game_over`.
- **`game_controller.py` — `GameController`**: implements the engine's
  duck-typed controller interface for the web. Instead of drawing anything, it stores a `pending_interaction`
  dict (`type`, `valid_choices`, `callback`, extras) describing what the
  player needs to click next. `GameSession.action_select(x, y)` resolves it
  by calling the stored callback. This is how e.g. "choose an attack target"
  or "choose a friendly target to heal" round-trips through HTTP: the first
  action call sets up `pending_interaction`, the client renders
  `valid_choices` as clickable cells, and a `select` action resolves it.
- **Undo**: every action that creates a `pending_interaction` also stashes an
  `undo` dict on it (energy/ability/move/attack to restore) so
  `action_cancel()` can cleanly back out of an in-progress move/attack/ability
  before it's resolved.
- **`campaign_session.py` — `CampaignSession`**: the persistent layer above a
  single fight. Holds `roster` (list of hero dicts with `hero_id`,
  `archetype`, `display_name`, `loot`), `week`, `boss_index` into
  `CAMPAIGN_BOSS_ORDER`, and `phase` (`hub` / `fight` / `loot` / `finished`).
  `start_fight()` builds a fresh `GameSession` for the selected party and
  archetype, then calls `item.apply(hero, map)` for every item in each
  hero's `loot` list. Losing or resigning a fight advances the week without
  awarding loot; winning moves to `loot` phase with `pending_loot` (2 random
  items from that boss's table) awaiting `assign_loot`.
- **Save/load**: `CampaignSession.export_save()` / `from_save()` round-trip
  the roster/week/boss_index/log through base64-encoded JSON — no server-side
  persistence, the save string is the save file. Never saves mid-fight state
  (`phase` is forced to `'hub'` on export).
- **`serializers.py`**: converts engine objects to JSON. Notably strips
  non-serializable callables (`pending_interaction['callback']`, boss display
  card `function` entries) and builds the per-figure `effects_display` list
  from `effects_display.py`'s icon/color config, only including
  conditions/effects with a truthy nonzero value.
- Sessions are in-memory, keyed by a client-generated `session_id` UUID
  (`sessions: dict[str, GameSession]` in `api/main.py`) — no auth, no
  database; restarting the server drops all state.

## Frontend (`frontend/src/`, React + Vite)

- **`App.jsx`** (~590 lines) — top-level state machine: polls/holds session
  state from the API, renders `HomeScreen` → `SetupScreen`/`CampaignSetupScreen`
  → the fight itself (`GameBoard` + `HeroPanel` + `BossPanel`) →
  `CampaignScreen` for the hub/loot screens between fights.
- **`api.js`** — thin fetch wrapper around the FastAPI routes in
  `api/main.py`.
- **`components/GameBoard.jsx`** + **`Cell.jsx`** — grid rendering, including
  special tiles (lava/blizzard-path coloring) and highlighting
  `pending_interaction.valid_choices` as clickable.
- **`HeroPanel.jsx`** / **`BossPanel.jsx`** — hero ability bars / energy /
  conditions, and the boss's current+upcoming card display.
- **`CampaignScreen.jsx`** / **`CampaignSetupScreen.jsx`** — hub (party
  select, roster management), loot assignment, save/load.
- The frontend has no game logic of its own beyond input plumbing — every
  action posts to `/api/action` or `/api/campaign/fight/action` and
  re-renders from the full state snapshot the server returns
  (`serialize_session`/`serialize_campaign_response`). This makes the server
  the single source of truth and the client a fairly dumb view layer.

## Restart Round (`game_state_snapshot.py`)

`GameStateSnapshot` copies the *whole* fight graph — `{map, heroes,
controller}` and everything reachable from them: figures, encounter, the
`EventManager` and every registered listener closure — plus the RNG state.
`GameSession._take_snapshot()` is called at the start of each hero turn
(the undo baseline, `undo_stack[0]`) and before each undoable action.
Restoring (`_restore_snapshot`) builds a fresh copy and *swaps* it in for
`session.map`/`heroes`/`controller`; nothing is patched in place. So figures
killed since the snapshot come back, listeners registered or deregistered
since are reverted, and a snapshot can be restored repeatedly.

The copy is an in-memory pickle with two hooks (see the module docstring):
closures are rebuilt with their cells copied through the same memo (stock
`copy.deepcopy` treats functions as atomic, which would leave restored
listeners pointing at the old figures), and code objects, module globals,
plain module-level functions and *pinned* objects are shared by reference.
`GameSession` is pinned because its win/loss listener closes over `self`.
Rule for new code: anything outside the fight that a listener closes over
must be pinned, and nothing outside the fight should hold long-lived
references to figures/heroes (always go through `session.map`/`session.heroes`,
since restore replaces them). `test_restart.py` covers this.

## Event/effect wiring patterns worth knowing before writing new content

- `event_helpers.py` has two reusable primitives used throughout ability and
  card effects: `modify_stat_temporarily` (delta a stat, auto-revert on a
  given event — default `HERO_TURN_START`) and `register_temporary_listener`
  / `schedule_callback` (auto-deregistering listeners) — prefer these over
  hand-rolling revert logic. (Undo/restart no longer depend on this — they
  copy listener closures too — but it keeps effects correct within a round.)
- `combat_helpers.py`'s `aoe_attack`/`aoe_attack_adjacent`/
  `aoe_attack_all_heroes` duck-type on whether they're given a UI (has
  `execute_attack`) or a raw `map` — same function serves hero abilities and
  enemy/card effects.
