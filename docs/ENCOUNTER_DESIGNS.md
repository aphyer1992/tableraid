# Campaign encounter designs

The campaign is one dungeon, run in this order (`CAMPAIGN_FIGHTS` in
`api/campaign_session.py`):

| # | Fight | Modes | Status |
|---|---|---|---|
| 1 | Sa'el, Frozen Queen | Normal, Heroic | Built (`encounter_sael.py`) |
| 2 | Comorragh, Hellfire Sentinel | Normal, Heroic | Built (`encounter_como.py`) |
| 3 | Blazing Ramparts | Normal, Heroic | Built, no loot yet (`encounter_ramparts.py`) |
| 4 | Aveliss the Seducer | Normal, Heroic | Placeholder (`encounter_aveliss.py`) |
| 5 | Twin Dragons | Normal, Heroic | Design only |
| 6 | Heart of Corruption | Heroic only | Not designed yet |

Each week the party can run the dungeon on normal and on heroic, as two
separate runs. At the end of every week, win or lose, the campaign crafts one
random item from `items/crafted_items.py` (currently Health Potion and Enchanted
Armor) for the player to give to any roster hero. These are meant to be weak,
generic boosts that smooth out difficulty for a party that keeps wiping.

**Loot and farming.** A kill earns 2 loot rolls at the boss's max HP, plus 1
for every overtime milestone beyond it (50 more damage): a 100 HP boss pushed
to 150 damage gives 3 items, 200 gives 4. The campaign remembers each fight's
best kill per mode (`best_kills`). In later weeks a fight you've beaten can be
**farmed** instead of played: it counts as beaten again that week with the
same number of loot rolls as your best kill, unlocks the next fight, and can't
be fought again that week. Heart of Corruption can't be farmed. Heart of Corruption drops no loot: beating it wins the campaign.

**Two players.** A two-player campaign has one run a week, through the fights that have a
two-player mode (`DUO_MODES`). A kill gives 3 items, plus 1 for every extra 25% of the boss's
health, and 2 items are crafted a week. The players take turns to give an item to one of their
heroes or pass; what both pass on is thrown away.

To build one of the planned fights: write the encounter, register it in
`ENCOUNTER_REGISTRY` (`api/game_session.py`) under the id the campaign already
uses (`ramparts`, `aveliss`, `twin_dragons`, `heart`), give it
`MODES = (NORMAL, HEROIC)` (or `(HEROIC,)` for Heart) and its per-mode numbers
in `TUNING`, and add its items to `BOSS_LOOT_TABLES`. Until then a run that
reaches it stops there, and the hub shows it as not built yet.

**Placeholders.** An encounter class with `PLACEHOLDER = True` is registered
(so it shows up and plays in single-encounter mode) but `fight_is_built`
still treats it as not built, so campaign runs stop in front of it. Aveliss is a placeholder right now: remove the flag (and add loot) when it's
ready for the campaign. Blazing Ramparts is in the campaign with
`IN_PROGRESS = True` instead, which only marks it as still being made in the
encyclopedia.

## Normal vs heroic

`EncounterBase` takes `mode` ('normal' or 'heroic'). An encounter lists the
modes it supports in `MODES` and its per-mode numbers in `TUNING`, read back as
`self.tuning[...]`; anything that isn't a number can branch on `self.heroic`.

Current heroic tuning. Heroic is meant to be much harder: heroic Sa'el may be harder than the last normal fights.

- **Sa'el** (Andrew's numbers): everything has 50% more HP (Sa'el 150, Storm Shield 15, Frost Elementals 7, Frost Tomb 8); she starts with 1 Biting Cold counter, and each counter gives her attacks +1 Physical damage; two blizzards, starting at 3 and 9 o'clock.
- **Comorragh** (Andrew's numbers, not playtested): 50% more HP (Comorragh 180, Doomguards 9, Rite of Flame shield 15); Champion attacks deal 7 Physical (normal 5), Inferno attacks 3 Physical + 3 Elemental (normal 2 + 2), so an Inferno hit procs Hellfire; any Hellfire proc that leaves a hero on 6+ Burning (8 -> 11 included) makes them explode for 6 Elemental to themself and every adjacent hero (doesn't proc Hellfire); one extra meteor falls each round.

## Mr. Smite (tutorial, not in the campaign)

Played from Tutorial on the home screen. 9x9 board, 4 heroes, 60 HP, 4+/4+, Move 3.
He attacks with one weapon at a time: Twin Swords (4 Physical), Firebombs (1 Physical,
and marks a hero's square; the bomb leaves Fire there and on
every adjacent square), Colossal Hammer (10 Physical, Move 1). Every 4th round he
War Stomps instead of acting (1 Physical to all heroes, +1 each time), then switches to
the next weapon: Swords 1-3, Firebombs 5-7, Hammer 9-11, Swords 13-15, ...

Not in Andrew's notes, so assumptions for now:

1. The Firebomb marks a **random** hero, even if he couldn't reach anyone to attack.
2. It lands at the start of the next enemy turn, including a War Stomp round.
3. **Fire lasts all fight** and burns Mr. Smite too. Walking onto it and ending the turn
   on it each deal 1 Elemental. Fire from two bombs doesn't stack.
4. No heroic version and no loot.

## Darkstar (experimental, not in the campaign)

Under Single Encounter, in the Experimental group (`EXPERIMENTAL = True`). 11x11 board,
6 heroes, 150 HP, 5+/5+, Move 3, 2 Physical + 2 Elemental. His full rules and cards are in
the encyclopedia; numbers are in `TUNING` in `encounters/encounter_darkstar.py`.

Not in Andrew's notes, so assumptions for now:

1. **Supernova** is always the last card, then the deck is reshuffled. `SUPERNOVA_LAST = False`
   shuffles it in instead.
2. **Start:** Darkstar in the middle, heroes in the bottom two rows, Shooting Stars at the top
   of the second column from each side, heading down (`SHOOTING_STAR_STARTS`).
3. **Enemy turn order:** Shooting Stars fly, he moves and attacks, his card, marked squares go
   off, Black Holes deal 4, Event Horizons deal 1, a Falling Star lands. So a hero still
   standing where a Black Hole opens takes its damage right away.
4. **Event Horizons hurt at the end of both the hero turn and the enemy turn**, and overlapping
   ones each deal their damage.
5. **A star in several Event Horizons** goes to the nearest centre, Darkstar on a tie. A star
   inside one is swallowed before it can hit a hero.
6. **A hero hits a Shooting Star by stopping on its square**, not by walking through it.
   A bounce moves the star to the chosen square at once, using its Move if it has any left.
7. **A Shooting Star that reaches a corner** always leaves it diagonally.
8. **Solar Flare** also makes the hero in the middle Burning.
9. **Interstellar Pull** stops as soon as a hero is inside an Event Horizon. Heroes don't
   push through each other.
10. No heroic version and no loot.

## Blazing Ramparts

Gauntlet-style encounter resembling Across the Wall: fight your way through
various cultists while being strafed by Vari'el (Sa'el's fire-themed sister).

The full design is in `ramparts.txt` (it replaces the earlier fights.txt notes).

**Build (`encounters/encounter_ramparts.py`), from ramparts.txt and Andrew's answers.**
11x22 board, 11 rows on screen at a time, scrolling with the fire. The outer
three columns on each side follow the wall pattern (W gray wall, walkable; X
blue drop, impassable). Gates are impassable rows 11 and 17 and open at 80 and
40 HP of 120; killing Ssevatis wins. He doesn't move when a gate opens: the
party pulls him up (`TELEPORT_ON_GATE`). Each gate that opens brings 4 adds:
melee at the far edges just past the gate, ranged 4 rows further in. Fire takes
row 1 in the first enemy turn and one more row each enemy turn; fireballs leave
fire on their square; 3 Elemental to a hero in fire at the end of the enemy
turn. Adds are immune to every fight effect. Round 1: Sound the Horns. Even
rounds: a card from his shuffled 4-card deck, and Vari'el lines up (top edge
first, then alternating) over a random hero. Odd rounds from 3: Deep Breath
down her columns, every row, heroes only. He basic-attacks every round.
Crumbled squares become drops; heroes on them die, enemies move to the nearest
free square. Summoned adds appear on a random free square of the row just below
the next closed gate (Assassins: one row above the fire, far left or right) and
don't act that turn.

### Blazing Ramparts - remaining assumptions and gaps

1. **Wall pattern orientation.** Read inner -> outer, so the outermost column
   is always a drop and the crenellations alternate in the next one
   (`EDGE_PATTERN`). If X should be on the inside, reverse each string.
2. **Fireballs** still land if their Pyromancer dies first, and Flame stacks
   add to both the direct hit and the splash.
3. **Crushing Smash** only happens if he reaches his target (otherwise no cone,
   no crumbling, but he still summons the Sniper). The target's own square
   crumbles too. Gate and drop squares never crumble.
4. **Mortal Cleave** hits every hero adjacent to him after he moves, even if he
   didn't reach his target.
5. **From the Shadows** picks among free squares only; if none is free he stays.
6. **Heroic** is still just +50% HP (180, gates at 120 / 60). It's in the
   campaign but drops nothing until it has a loot table. The Assassin and
   Legionnaire reuse the old Emberguard / Ironscale art.

## Aveliss the Seducer

Resembles Grand Widow Faerlina. She has adds she draws power from: kill them
at the right time to break her enrage. The other core mechanic is likely that
she damages the adds herself. A well-organized party gets extra damage out of
this and absorbs some of her abilities; done badly, she kills them early and
then wipes the party with an enrage.

Andrew's notes (fights.txt): two Doomed Consorts (~25 HP, 1-2 Physical
attacks) take true damage (no defense rolls) from anything Aveliss does. Each
round she basic-attacks and aims a Death Bolt at a random hero; next round it
deals 3 Elemental to the first figure on the way, so heroes can hide behind
Consorts. Enrage sits at the bottom of her deck: 2 extra basic actions a
round, and each hero she damages loses 1 threat for the turn; killing a
Consort ends it (so only two Enrages can be broken). Chain of Demise (maybe 2
copies): 1 Elemental to a random hero, then chains to a not-yet-hit hero or
Consort within 2, dealing 2, then 3, and so on. Her elemental damage is an
ugly murky green, not the heal green.

**Placeholder build (`encounters/encounter_aveliss.py`).** 11x11 board.
Aveliss 100 / 150 HP; Consorts 25 / 37 HP, 2 Physical melee. Turn order:
Death Bolt lands, Consorts act, her card, basic attack (+2 if Enraged), aim
the next bolt. The bolt's line is shown on the board during the hero turn and
uses `line_of_sight.py`. Deck: 2x Chain of Demise + 3 "TBD" filler cards
shuffled, Enrage at the bottom. Breaking an Enrage reshuffles with Enrage at
the bottom again. Colour: `attack_colors.BLIGHT`.

### Aveliss - open questions

1. **Line of sight rule.** A line from centre to centre; a square counts if
   the line passes through its interior, so a shot exactly along a diagonal
   slips between two diagonal neighbours (decided: corners don't block, for
   now). Open: what blocks the bolt: any hero, Consort or obstacle
   (placeholder), or only some of these?
2. **Death Bolt aim.** Decided: it flies at the target's position when it
   lands, so it can't be dodged, only intercepted by a figure in the way.
   Open: if Aveliss moves before it lands, does it start from her new square
   (placeholder: yes)?
3. **Turn order** of bolt, Consorts, card and basic attacks (above is a guess).
4. **Chain of Demise.** Which target when several are in range (placeholder:
   nearest, ties random)? Range by movement distance or straight line? Does it
   need line of sight?
5. **Enrage.** Does it start the round it's drawn (placeholder: yes)? Does the
   threat drop also come from Death Bolt and Chain damage (placeholder: any
   damage she deals)? After it's broken, does the deck restart with Enrage at
   the bottom (placeholder) or continue where it was?
6. **The rest of her deck** (3 filler cards now), her stats and the Consorts'.
7. **Heroic** only has more HP so far. Loot table is empty. No art yet.

## Twin Dragons

Sa'el and Vari'el in dragon form at the same time. At a high level it resembles
Valiona and Theralion: at any given time one is on the ground hitting the party
and the other is in the air using abilities.

- **Sa'el's air phase** resembles Sapphiron's: some Frost Tombs that must not
  be broken right away, then a massive nova that does huge damage to everyone
  not in or hiding behind a Tomb.
- **Vari'el's air phase** resembles Onyxia's: Deep Breaths across the room and
  random fireballs.

## Heart of Corruption

Heroic only, final fight. Design not decided yet.
