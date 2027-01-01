# Content Status

Snapshot as of 2026-07-25. This is status/roadmap info that isn't derivable
just by reading the code, so it's likely to go stale — treat commit history
and actual encounter code as the source of truth if this disagrees.

## Encounters (`encounters/`)

| Encounter | File | Status |
|---|---|---|
| Mr. Smite | `encounter_smite.py` | **Built to Andrew's design, not playtested.** Tutorial fight for 4 heroes, outside the campaign. Normal only, no loot. The Hammer's 10 damage is meant to be kited, not tanked. |
| Sa'el, Frozen Queen | `encounter_sael.py` | **Balanced, complete.** Reference implementation for what a finished fight looks like. |
| Comorragh, Hellfire Sentinel | `encounter_como.py` | **Balanced, complete.** |
| Blazing Ramparts | `encounter_ramparts.py` | **Built to ramparts.txt, not playtested.** In the campaign; heroic is +50% HP only and it has no loot table yet (`IN_PROGRESS = True`). |
| Aveliss the Seducer | `encounter_aveliss.py` | **Built to aveliss.txt, not playtested.** One player and two; heroic is +50% HP only. Not in campaign runs yet and no loot (`PLACEHOLDER = True`). |
| Darkstar | `encounter_darkstar.py` | **Experimental, built to Andrew's design, not playtested.** Black hole boss outside the campaign, in the Experimental group under Single Encounter. Normal only, no loot. Tokens are simple drawings, not OpenArt art. |
| Across the Wall | `encounter_across.py` | **In design, not balanced/complete.** A two-phase gauntlet-then-boss fight (12-card gauntlet of Charr minions, then Bonfazz Burntfur spawns). More content/tuning expected here. |

Sa'el and Comorragh also have a heroic mode (first-pass tuning, not balanced).
Sa'el and Comorragh also have a two-player mode, 5 heroes each (Andrew's numbers, not playtested). The two-player campaign (`api/duo_campaign.py`) plays every campaign fight that has one, in order.
The campaign order and the designs for the four unbuilt fights (Blazing
Ramparts, Aveliss the Seducer, Twin Dragons, Heart of Corruption) are in
[ENCOUNTER_DESIGNS.md](ENCOUNTER_DESIGNS.md). Across the Wall is playable from
single-encounter mode but isn't part of the campaign.

## UI

- The original tkinter UI (`ui.py`, plus its `main.py` entry point and the
  tkinter encounter-select screen in the top-level `campaign.py`) has been
  removed now that the web frontend is functional. `frontend/` + `api/` is
  the only UI; implement new abilities/encounters against `GameController`'s
  interface (see [ARCHITECTURE.md](ARCHITECTURE.md)).
- The web UI itself is still young (`first shot at web UI` /
  `latest web ui` / `some attempts at UI` are the most recent commits) —
  expect rough edges in `frontend/src/App.jsx` and friends.

## Active WIP at time of writing

- `encounters/encounter_como.py` has an uncommitted change adding
  `get_boss_display_info()` override to show Comorragh's current
  Form (Champion/Inferno) in the boss panel — in progress, not yet
  committed.
- `test_hazard_enemy.py` (new, untracked) is a diagnostic script for a
  specific pathfinding edge case: reaching a destination square where every
  route within movement range must cross a hazardous (lava) tile because an
  enemy figure blocks the non-hazardous path. It manually replays
  `move_figure`'s hazard-damage accumulation against the path stored by
  `bfs_with_hazards` to check they agree. This suggests an active
  investigation into whether hazard damage is computed/applied correctly
  when the *cheapest* path and the *stored* path could diverge — worth
  checking this resolved to a fix (or a passing assertion) before treating
  `bfs_with_hazards`/`move_figure` hazard math as trustworthy in new code.

## Loot / item system

- Items are currently boss-specific: only `items/sael_items.py` exists,
  with a loot table wired up only for `'sael'` in
  `api/campaign_session.py`'s `BOSS_LOOT_TABLES`. Comorragh and Across the
  Wall have no items yet.
- Each boss kill awards ~2 items (`random.sample(loot_table, min(2, ...))`).
  The intended UX is that the player assigns each dropped item to a specific
  roster hero by `hero_id` (`CampaignSession.assign_loot`) — there is no
  "auto-equip"/auto-assign logic; loot sits in `pending_loot` until the
  player explicitly assigns it via `/api/campaign/loot/assign`.
