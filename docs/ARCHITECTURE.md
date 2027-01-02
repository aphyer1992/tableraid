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
  `action_restart_round`, `action_cancel`, `action_continue_fight`,
  `action_end_fight`). `phase` is one of `idle`, `placement`, `hero_turn`,
  `enemy_turn`, `victory`, `game_over`.
  **Overtime**: web sessions are built with `allow_overtime=True`, which sets
  `map.boss_overtime_enabled`. A boss reaching 0 HP then isn't removed:
  `Figure.lose_health` gives it the `overtime` effect, lets its health go
  negative and fires `BOSS_DEFEATED`; the session pauses in phase `victory`
  until the player ends the fight or keeps fighting. Each boss tracks its
  `peak_damage` effect (so undo reverts it); milestones are the boss's max HP,
  then every `OVERTIME_MILESTONE_STEP` (50) beyond it. `fight_result` in the
  serialized state carries damage/milestone. Headless callers (playtest sim)
  default to `allow_overtime=False`: the kill still ends the fight there.
  **The server enforces the rules itself**: the UI greying out a button is only a
  convenience. Every hero command goes through `_hero_ready_to_act` (hero turn, no
  pending choice, hero alive on the board) before its own checks, activation through
  `Hero.activation_blocker`, and `action_select` only accepts an offered square. All
  checks run before anything changes, so a refused command (`ValueError`, HTTP 400)
  leaves the state alone. `api/main.py` runs commands one at a time so two quick
  requests can't both pass a check. New actions should follow suit (`test_command_checks.py`).
- **`game_controller.py` — `GameController`**: implements the engine's
  duck-typed controller interface for the web. Instead of drawing anything, it stores a `pending_interaction`
  dict (`type`, `valid_choices`, `callback`, extras) describing what the
  player needs to click next. `GameSession.action_select(x, y)` resolves it
  by calling the stored callback. This is how e.g. "choose an attack target"
  or "choose a friendly target to heal" round-trips through HTTP: the first
  action call sets up `pending_interaction`, the client renders
  `valid_choices` as clickable cells, and a `select` action resolves it.
- **Undo**: every action that creates a `pending_interaction` also marks it
  `undo`, so `action_cancel()` restores the snapshot taken just before the
  action: cancelling at the first choice leaves nothing behind. Later choices
  in the same action aren't marked; cancelling one just declines it.
  Undo and Restart Round are refused while an enemy effect is waiting on a
  choice (phase `enemy_turn`).
  Undo during placement, or in round 1 before anyone has acted, takes back a hero's
  placement. That's its own action, `action_undo_placement`, which the routes pick when
  `placement_to_undo()` names a hero; `action_undo` still refuses there, as it did when
  older logs were recorded, so those replay the same.
- **Party size**: each encounter's `PARTY_SIZE` (6 by default, pets not counted) is
  the most heroes `GameSession.start` accepts. Campaign party selection uses
  `MAX_PARTY_SIZE`, which is that default.
- **Tutorial fights**: an encounter with `TUTORIAL = True` (Mr. Smite) is an ordinary
  single fight, started through `/api/start`. The page lists it under Tutorial instead
  of Single Encounter, using `party_size`, `tutorial` and `suggested_party` from
  `/api/meta`. It's kept out of `CAMPAIGN_FIGHTS`, so it never affects a campaign.
- **Experimental fights**: `EXPERIMENTAL = True` (Darkstar) is the same, but listed under
  Single Encounter in a group of its own.
- **Pausing the enemy turn**: an effect that asks the player something halfway through the
  enemy turn (Darkstar's Shooting Stars) keeps the rest of the turn as a list of steps and
  sets `encounter.turn_paused`. `Map.execute_boss_turn` then stops before the end-of-turn
  events, and the encounter calls `Map.finish_boss_turn()` once the steps are done. An effect
  that asks at the very end of the turn (Visage of Terror) doesn't need this.
- **`campaign_session.py` — `CampaignSession`**: the persistent layer above a
  single fight. Holds `roster` (list of hero dicts with `hero_id`,
  `archetype`, `display_name`, `loot`), `week`, and `phase` (`hub` / `fight` /
  `loot` / `finished`). The dungeon is `CAMPAIGN_FIGHTS`; each week has a
  normal run and a heroic run through it (`progress[mode]` = next fight,
  `runs_ended[mode]` = wiped this week). `start_fight(mode)` builds a fresh
  `GameSession` in that mode for the selected party and equips each hero's
  items (`GameSession.equip_items`). `loot` is everything a hero owns, oldest
  first; they use one item per slot, the latest (`items.active_item_ids`), and
  `equip_item()` swaps by moving an item to the end. `equip_items` itself
  doesn't filter, so fights logged before that rule still replay. Losing or resigning (before the boss is beaten; after, it claims the win) ends that mode's run
  for the week; the week advances when both runs are wiped or cleared, or on
  `end_week()`. Winning moves to `loot` phase with `pending_loot` (2 rolls on
  that boss's table, +1 per overtime milestone; same table on both modes)
  awaiting `assign_loot`. `best_kills[mode][fight_id]` keeps the most rolls
  earned per fight; `farm_fight(mode)` skips a beaten fight with that many
  rolls. Each week's end also crafts one random item (`items/crafted_items.py`,
  `loot_source = 'crafted'`) for any roster hero. The heroic-only final fight (Heart of Corruption) drops no
  loot and sets `phase = 'finished'`. A fight not yet in `ENCOUNTER_REGISTRY`
  stops its run (status `unbuilt`). See ENCOUNTER_DESIGNS.md.
- **Modes**: `GameSession.start(..., mode=)` passes 'normal'/'heroic' to the
  encounter (`EncounterBase.MODES` / `TUNING`). The mode goes into the game
  log's `fight_start` so replays rebuild the same version. Single-encounter
  mode (`/api/start`) takes `mode` and an optional item list per hero.
- **Save/load**: `CampaignSession.export_save()` / `from_save()` round-trip
  the roster/week/progress/runs_ended/log through base64-encoded JSON (older
  saves with a single `boss_index` load as normal-run progress). This is the
  player's own copy, separate from the server's saves below. Never saves mid-fight state
  (`phase` is forced to `'hub'` on export).
- **`leaderboard.py`**: campaign scores. `CampaignSession.first_kills` records the week, overtime
  damage and difficulty of each boss's first kill; `rank_key` orders campaigns by it (rules in the
  file's docstring). A player submits from the campaign screen, and `campaign_id` (also in the
  export string) makes later submissions update the same row. Kept in `leaderboard.json` in the save
  folder. `first_kills` also holds each fight's packed replay, which anyone can watch from the board;
  like any replay, it stops matching if that fight's rules or numbers change later.
- **`save_signing.py`**: signs export strings. Importing one without a valid signature sets
  `CampaignSession.verified` to False for good, and the leaderboard refuses that campaign.
- **`serializers.py`**: converts engine objects to JSON. Notably strips
  non-serializable callables (`pending_interaction['callback']`, boss display
  card `function` entries) and builds the per-figure `effects_display` list
  from `effects_display.py`'s icon/color config, only including
  conditions/effects with a truthy nonzero value.
- Sessions are in memory, keyed by a client-generated `session_id` UUID
  (`sessions: dict[str, GameSession]` in `api/main.py`) — no database.
- **Players**: campaign routes take their key from the `campaign_id` dependency: `player:<id>`
  if the main site's sign-in cookie checks out (`player.py`), else the tab's id. The page calls
  `/api/campaign/open` when it loads, which says who is playing and moves a guest campaign to a
  player who has just signed in. These campaigns are long-lived, so **don't rename or remove a
  hero archetype or item id**: a campaign that uses it would no longer load.
- **`session_store.py`**: saves each session to a JSON file after every command and
  loads it when a request asks for a tab that isn't in memory (after a restart, or
  an idle hour). A fight is saved as its seed, party, items and actions and rebuilt by
  re-running them, so **anything random must come from `random` inside a `GameSession`
  action**; other randomness would make the re-run differ. If the result doesn't match
  the saved fingerprint (the rules changed), the fight restarts from placement.
  Settings and hosting: [HOSTING.md](HOSTING.md).
- **Hero names**: players can name their heroes (`hero_name` in `game_session.py` tidies and
  numbers them), so never tell figures apart by `name` alone: use `Figure.is_called`, which is
  never true of a hero, and `hero.archetype['name']` for a hero's class.
- **Two-player fights (`duo.py`, `DuoRoom`)**: one `GameSession` with two teams of heroes
  (`hero.team`), each with its own activation count (`Map.team_activations`). Encounters opt in
  with `DUO_MODES`; Sa'el and Comorragh do. Either player picks the boss in the lobby (`set_encounter`).
  - Both players act at once, and commands run one at a time in the order they arrive. A command
    carries all its choices (`picks`). If one is missing, the server runs the command on a copy of
    the fight (`GameSession.rehearsal`), answers with the next choice and changes nothing. So a
    half-made choice never blocks the other player, and a square that has just been taken is
    simply no longer offered.
  - A choice in the enemy turn (Visage of Terror) is the one that does hold up the fight: only the player
    whose hero it's about is shown it, and answers with `select`.
  - End Turn, Restart, Keep fighting and End fight take both players' votes. Undo only works on
    the latest action, by the player who made it.
  - `/api/duo/events` only says that something changed; the page then fetches `/api/duo/state`.
- **Two-player campaign (`duo_campaign.py`)**: `DuoCampaign` is a `CampaignSession` with one run a
  week (mode `duo`) and a `seat` on every roster entry; `CampaignRoom` is a `DuoRoom` whose
  `session` is that campaign's fight, so fights work as above. It's saved as a `duo` save.
  - An encounter joins by getting `DUO_MODES`, if it's in `CAMPAIGN_FIGHTS`; nothing else to change.
    The party is `DUO_PARTY_SIZE` heroes from each player.
  - Fighting, farming and ending the week happen once both players choose it (`BALLOTS`).
  - Loot is `BASE_LOOT_ROLLS` (3) items, +1 per milestone, which come at every quarter of the boss's
    health in any two-player fight (`GameSession.milestone_step`). `CRAFTED_PER_WEEK` is 2.
  - Players alternate `take_loot` / `pass_loot`; two passes in a row discard what's left.
    `next_first_pick` says who starts, alternating separately for boss loot and crafted items.
- **Figures bigger than a square** (`Figure.size`): `position` is the bottom-left square, and the
  figure is in every square it covers. Measure with `Map.distance_to_figure`, not `position`.

## Frontend (`frontend/src/`, React + Vite)

- **`App.jsx`** (~590 lines) — top-level state machine: polls/holds session
  state from the API, renders `HomeScreen` → `SetupScreen`/`CampaignSetupScreen`
  → the fight itself (`GameBoard` + `HeroPanel` + `BossPanel`) →
  `CampaignScreen` for the hub/loot screens between fights.
- **`api.js`** — thin fetch wrapper around the FastAPI routes in
  `api/main.py`.
- **`components/GameBoard.jsx`** + **`Cell.jsx`** — grid rendering, including
  special tiles (lava/blizzard-path coloring) and highlighting
  `pending_interaction.valid_choices` as clickable. An encounter can set a
  figure's `show_health_bar=False` to hide its placeholder health without
  changing how the figure behaves.
- **`HeroPanel.jsx`** / **`BossPanel.jsx`** — hero ability bars / energy /
  conditions, and the boss's current+upcoming card display.
- **`CampaignScreen.jsx`** / **`CampaignSetupScreen.jsx`** — hub (party
  select, roster management), loot assignment, save/load.
- The frontend has no game logic of its own beyond input plumbing — every
  action posts to `/api/action` or `/api/campaign/fight/action` and
  re-renders from the full state snapshot the server returns
  (`serialize_session`/`serialize_campaign_response`). This makes the server
  the single source of truth and the client a fairly dumb view layer.
- **The end of a fight** stays on screen (last turn's animation, then a Defeat or Fight over banner)
  until the player leaves. A campaign closes the fight at once, so that a loss counts even if the page
  is closed; `/api/campaign/fight/action` returns the fight as it ended in `ended`, and `App.jsx` shows
  that. In a two-player fight one player may leave first: `duo.js` keeps it on the other's page (`held`).

## Explaining the game to players

- **`components/SidePanel.jsx`** — wraps the hero and boss panels (fight and replay): drag to resize, width
  kept in localStorage. Sets `--right-panel-width`, which the combat meter's default corner uses.
- **`components/Tooltip.jsx`** — `{...tip(content)}` on any element shows an explanation when the player
  points at it; one `<TipLayer />` in `main.jsx` draws it. **`Info.jsx`** has the contents (figure, square,
  hero, ability, item). Disabled buttons get no mouse events, so the tip goes on a wrapper.
- **`components/Guide.jsx`** — the How to Play window. `openGuide(tab)` opens it over any screen; while it's
  open it swallows keys so the fight behind it doesn't react.
- The text and numbers come from the server. Per figure: `stats` (live defenses, move, attack). Per response:
  `figure_notes`, from the encounter's `get_figure_notes()`; squares get theirs from a highlight's `tip`
  (`get_cell_highlights()`). Per ability: `cast_blocker`, why it can't be used. Conditions:
  `effects_display.py`. `/api/meta` adds hero classes, conditions, rules numbers and the campaign's fights
  (`api/reference.py`), and `bosses`: each boss's cards per mode (`get_card_reference()`) and loot, shown by
  **`components/Encyclopedia.jsx`**, a page of the guide window. The guide's prose is hand-written: update it when a rule itself changes.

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

## Action animation (`combat_trace.py` → `frontend/src/playback.jsx`)

The engine calls `combat_trace.record(kind, **data)` at visible moments:
`attack` (in `Map.deal_damage`, when the source is a hero/boss/minion),
`defense` (dice in `Figure.take_damage`), `hp` (`Figure.lose_health`, before
any death removal), `heal`, `move` (`Map.move_figure`, with the path), `spawn`
(boss/minion `add_figure`) and `banner` (enemy turn start, boss card plays in
each encounter). Outside a `combat_trace.recording(...)` block these are
no-ops, so tests and snapshots are unaffected.

`api/main.py`'s `_dispatch_game_action` wraps every action in a
`TraceStepRecorder` (`api/serializers.py`), which turns each record into a
step carrying the board and hero panel as of that moment (consecutive
single-square moves of one figure are merged into one path). The action
response gets a `steps` list next to the final state. `usePlayback` in
`frontend/src/playback.jsx` shows each step's board in turn with an overlay
(sliding token, attack streak, defense dice, -N / +N, banner), blocks input
while playing, and Space / Enter / Esc / a click on the board skips to the
end. `PACE` at the top of `playback.jsx` scales all timings. New content
gets animation for free as long as it goes through these engine calls; add a
`combat_trace.record('banner', text=...)` for any new boss card loop.

Simultaneous effects: wrap a loop in `with combat_trace.simultaneous():` (AOE
helpers in `combat_helpers.py`, the start/end-of-turn condition ticks in
`map.py`, and the multi-target card loops already are). The recorder turns it
into one `group` step, and the frontend plays every attack at once, then every
set of dice, then every HP change, then any knockback.

## Replays (`api/replay.py`, `frontend/src/components/ReplayScreen.jsx`)

`GameSession.start` seeds the RNG per fight and the seed goes into the game
log's `fight_start`. A replay starts a fresh session with the same encounter,
party, items and seed and re-runs the logged actions one at a time, traced like
live actions, so they animate the same way. Each replayed board is checked
against the logged one, and the first mismatch is reported (`diverged_at`).
Playtester runs (`playtest_runs/*.json`) are rebuilt through
`playtest.sim.PlaytestGame` into a temporary log first. Routes:
`/api/replay/logs|load|step|seek|export|import`. Home screen → Watch Replay. Logs written
before the seed was recorded can't be replayed. `api/player_logs.py` decides
which folder a fight is logged to: one shared folder normally, one per browser
(trimmed to the newest few) when `TABLERAID_LOGS_PER_PLAYER` is set, as in the
Dockerfile.

**Sharing**: Save File exports a log cut down to the seed, party, items, actions and
board hashes (about 35 KB); Open Replay File plays one without keeping it. The file is
re-run by whatever version of the game opens it, so a balance change after the fight can
make it diverge, with the usual warning. An imported file is untrusted: `_checked_entries`
rebuilds it from known fields, and only `GameSession.action_*` methods can be called.
A new action parameter that isn't `hero_name` or a whole number needs adding there.

Animation colours live with their sources: a Figure's `attack_color` (hero
archetypes' 'attack_color'), an Ability's `color`, a boss card's 'color' key;
abilities/cards apply theirs via `combat_trace.color(...)` (the controller carries
it into target-selection callbacks). `attack_colors.py` holds the palette and
fallbacks (grey physical, purple elemental, green heals). Area attacks record an `aoe` step (origin + radius,
None = whole board) inside their simultaneous block. The frontend draws an
expanding ring for these and drops that attacker's per-target streaks. This is
done in `combat_helpers.aoe_attack*` and for Sa'el's blizzards, Ice Collapse
and Eye of the Storm, and Comorragh's meteors; add a `combat_trace.record('aoe', ...)`
to any new card loop that should show a ring.

Jumping effects (Shaman's Arcs, Aveliss's Chain of Demise): use
`combat_helpers.chain_effect(...)`, which picks each next target and draws each
jump from the target before it. It does that with
`combat_trace.jumping_from(figure, origin)`, which makes that figure's attacks and
heals start at `origin`; use that directly only for an effect `chain_effect` doesn't fit.
