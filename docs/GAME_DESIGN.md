# Game Design Reference

This describes the *rules and design intent* of Tableraid, as opposed to
[ARCHITECTURE.md](ARCHITECTURE.md) (how the code implements them) and
[CONTENT_STATUS.md](CONTENT_STATUS.md) (what's built vs. still in design).

## Core loop

A **campaign** is a series of weekly boss **encounters** ("fights"). Each fight
is played on a grid (usually 11x11), alternating **hero turn** and **boss turn** until
either all bosses/minions or all heroes are dead.

## The central tension: hero activation economy

This is the mechanic the whole game is built around, so it's worth stating
explicitly since it isn't obvious just from reading the code:

- During a hero turn, heroes do **not** all act automatically — you choose
  which heroes to *activate*, and in what order.
- The **first** hero activated each round costs 0 energy. The **second**
  costs 1, the **third** costs 2, etc. (`hero.activate()` charges
  `map.heroes_activated` energy, then increments that counter — see
  `heroes/hero.py`.)
- Energy is also the resource abilities cost, and it only regenerates 1/turn
  (`hero.reset_turn()`), capped at `max_energy` (5 by default).
- **Design intent:** players should generally activate only the heroes who
  need to act, leaving others passive to save energy for abilities. The
  danger state is being forced to activate *most or all* heroes in a single
  round (e.g. because a boss mechanic threatens everyone and each hero needs
  to move/react) — that spends a lot of energy on activation alone, leaving
  little for abilities, and threatens a downward spiral next round.
- Boss/encounter design should be evaluated against this: mechanics that
  force "everyone must act now" are the sharpest tool for putting real
  pressure on the party, and should be used deliberately, not accidentally.
- A hero who doesn't activate can still be attacked, still generates/loses
  stacking effects passively (e.g. Rogue combo points decay), and can use
  `usable_off_turn` abilities (e.g. Ranger's Quick Step) without activating.

## Movement

- Cardinal (N/S/E/W) moves cost 1.
- Diagonal moves **alternate** cost 1, 2, 1, 2... per the D&D rule (tracked
  via the `next_diag_expensive` toggle in `map.bfs_with_hazards`).
- A diagonal move is blocked only if **both** orthogonally-adjacent squares
  contain impassible figures; otherwise you can "cut the corner" through one
  blocked square, but if that corner square is hazardous you take the lesser
  of the two possible hazard values.
- Hazard damage (e.g. lava) accumulates for every square stepped through
  along the chosen path (not just the destination), applied once as
  elemental damage with normal defense rolls when the move completes.
- Pathfinding is Pareto-optimal over (move cost, hazard damage) — see
  `bfs_with_hazards` — so a hero is offered the true cheapest-safe route, not
  just the shortest one.

## Combat resolution

- Each point of physical/elemental damage is an independent **defense
  roll**: d6 vs. the target's physical/elemental defense stat. Roll >=
  defense stat = damage point is prevented. Damage that gets through reduces
  health 1-for-1.
- Defense bonuses stack, but a defense is never better than 2+: a roll of 1
  always fails. The stored stat can go lower (so bonuses come off cleanly);
  read `Figure.effective_physical_def` / `effective_elemental_def` for the
  defense that counts.
- There's no "to-hit" separate from this — defenses double as both.
- Trade-off: raising a defense stat is a flat, roll-independent reduction in
  expected damage taken, per damage type.
- The combat meter's damage dice and expected damage count damaging defense
  rolls, including conditions and hazards. Expected damage uses the defense
  thresholds at the start of each event, before shields, overkill, and effects
  that alter rolls; it is not expected HP loss. Attacks taken counts each such
  event once, and physical/elemental dice taken show its size. Non-damaging
  defense rolls (such as Eye of the Storm's knockback) are excluded. Direct HP
  loss without defense rolls appears only in damage done/taken.
- The damage done/taken views also show the percentage difference from expected
  damage: `(actual - expected) / expected`. A dash means expected damage is
  zero. This is not purely luck when shields, overkill, direct HP loss, or
  roll-changing effects make actual damage differ from the defense-only baseline.

## Conditions (status effects)

Defined in `game_conditions.py`, ticked by listeners in `conditions.py`:

| Condition | Effect | Ticks |
|---|---|---|
| Burn | 1 elemental dmg | end of turn |
| Bleed | 1 physical dmg | end of turn |
| Poison | 1 true dmg (no defense roll) | end of turn |
| Regen | heal 1 | start of turn |
| Slowed | move capped at 1 | end of turn |
| Stunned | no move/attack/abilities | end of turn |
| Shielded | absorbs incoming damage 1-for-1 (physical first, then elemental) | consumed by damage; a hero's also drops by 1 at the start of each hero turn |

Note heroes and bosses/minions tick `Regen`/`Shielded` at slightly different
points (`tick_down_at_start_hero` vs `tick_down_at_start` in
`conditions.py`) — this was a deliberate distinction for how boss shields
read on the boss's own turn vs. a hero's.

## Targeting

Encounter AI (`encounters/enemy_ai.py`) picks the *nearest* target hero (by
movement cost to get into attack range, not raw distance), then breaks ties
by `TARGETING_PRIORITY` (Warrior Taunt = +1 makes yourself preferred; Rogue
Vanish = -1 makes yourself deprioritized). True ties are broken randomly.
`ENEMY_TARGETABLE` / `AOE_ABILITY_HITTABLE` flags let mechanics make a hero
untargetable (e.g. Sa'el's Frost Tomb) without removing them from the map.

## Heroes

Six archetypes (`heroes/hero_archetypes.py`), each with 3 abilities. Pattern:
tanky melee (Warrior/Paladin) with 0 elemental damage, a physical skirmisher
(Rogue), two ranged casters (Ranger physical, Mage elemental), and a healer
(Priest). Warrior/Rogue can't deal elemental damage, and Mage/Priest
can't deal physical — this split matters against enemies whose two defense
stats differ.

## Items / loot

Gear is boss-specific (each boss has its own loot table + item set, e.g.
`items/sael_items.py`) and slot-based (`ItemSlot` in `items/item_base.py`:
`head`, `armor`, `gloves`, `boots`, `main_hand`, `off_hand`, `both_hands`,
`amulet`, `ring`, `cloak`, `potion` — `both_hands` occupies Main Hand and
Off Hand at once). A hero uses one item per slot: a new item replaces the one
in its slot, which stays in their pack and can be swapped back between fights.
Potions are a slot like any other. An `Item.apply(hero, fight_map)` hook runs
once at fight start per equipped item, typically registering an event
listener or adjusting a stat — the same event system abilities use. See
[CONTENT_STATUS.md](CONTENT_STATUS.md) for how loot assignment currently
works (auto-assign is a placeholder; the real UX assigns each drop to a
specific roster hero by choice).
