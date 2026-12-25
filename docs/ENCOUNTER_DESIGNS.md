# Campaign encounter designs

The campaign is one dungeon, run in this order (`CAMPAIGN_FIGHTS` in
`api/campaign_session.py`):

| # | Fight | Modes | Status |
|---|---|---|---|
| 1 | Sa'el, Frozen Queen | Normal, Heroic | Built (`encounter_sael.py`) |
| 2 | Comorragh, Hellfire Sentinel | Normal, Heroic | Built (`encounter_como.py`) |
| 3 | Blazing Ramparts | Normal, Heroic | Placeholder (`encounter_ramparts.py`) |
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

To build one of the planned fights: write the encounter, register it in
`ENCOUNTER_REGISTRY` (`api/game_session.py`) under the id the campaign already
uses (`ramparts`, `aveliss`, `twin_dragons`, `heart`), give it
`MODES = (NORMAL, HEROIC)` (or `(HEROIC,)` for Heart) and its per-mode numbers
in `TUNING`, and add its items to `BOSS_LOOT_TABLES`. Until then a run that
reaches it stops there, and the hub shows it as not built yet.

**Placeholders.** An encounter class with `PLACEHOLDER = True` is registered
(so it shows up and plays in single-encounter mode) but `fight_is_built`
still treats it as not built, so campaign runs stop in front of it. Blazing
Ramparts and Aveliss are placeholders right now: remove the flag (and add
loot) when they're ready for the campaign.

## Normal vs heroic

`EncounterBase` takes `mode` ('normal' or 'heroic'). An encounter lists the
modes it supports in `MODES` and its per-mode numbers in `TUNING`, read back as
`self.tuning[...]`; anything that isn't a number can branch on `self.heroic`.

Current heroic tuning. Heroic is meant to be much harder: heroic Sa'el may be harder than the last normal fights.

- **Sa'el** (Andrew's numbers): everything has 50% more HP (Sa'el 150, Storm Shield 15, Frost Elementals 7, Frost Tomb 8); she starts with 1 Biting Cold counter, and each counter gives her attacks +1 Physical damage; two blizzards, starting at 3 and 9 o'clock.
- **Comorragh** (Andrew's numbers, not playtested): 50% more HP (Comorragh 180, Doomguards 9, Rite of Flame shield 15); Champion attacks deal 7 Physical (normal 5), Inferno attacks 3 Physical + 3 Elemental (normal 2 + 2), so an Inferno hit procs Hellfire; any Hellfire proc that leaves a hero on 6+ Burning (8 -> 11 included) makes them explode for 6 Elemental to themself and every adjacent hero (doesn't proc Hellfire); one extra meteor falls each round.

## Blazing Ramparts

Gauntlet-style encounter resembling Across the Wall: fight your way through
various cultists while being strafed by Vari'el (Sa'el's fire-themed sister).

Andrew's notes (fights.txt): the bottom row catches fire every round (heavy
Elemental to heroes in it), so the party must keep advancing. Vari'el is
untargetable, a 2x2 figure that hangs just off the top or bottom edge and
Deep Breaths down the two columns under her (6 Elemental under her, 3 one
column over, 1 two over), then lines up on the other edge. Ssevatis, Dragon
Cult Gatekeeper (~150 HP) is the tank-and-spank target: three gates cross the
map; at 100 HP the first opens and he teleports to the second, at 50 the
second, at 0 the last opens and the party wins. One gate per 8-10 rows gives
a 24-30 round enrage and forces damage on him rather than just clearing adds.
Dragon Cult adds: low threat, at least one physical-resistant/elemental-weak
and one the reverse; ideas include an archer shooting 1 Physical at the
nearest hero and a mage aiming a next-round fireball at a random hero.

**Placeholder build (`encounters/encounter_ramparts.py`).** 11x30 board:
three 9-row sections, each closed off at the top by a row of Rampart Gate
obstacles (rows 10, 20 and 30). Fire starts after 2 rounds and rises one row
a round, dealing 4 Elemental (6 heroic) at the start of the enemy turn.
Ssevatis (150 / 225 HP, basic attack only) stands in front of the next gate;
when a hit takes him to or past the next third (overflow counts: 52 hit for 8
-> 44), that gate opens and he teleports to the next. The screen shows 11 rows
(`get_view_window`): by default the bottom row shown is the next to catch
fire, and the player can scroll. Vari'el is not a figure: the encounter tracks
her edge and columns and draws her as a 2x2 `sprite` highlight with
`edge: top|bottom`, in a band just outside the visible window. Adds: Cult Ironscale (physical-resistant), Cult Emberguard
(elemental-resistant), Cult Archer (1 Physical to the nearest hero in range 6
with a clear shot; gates block it) and Cult Pyromancer (aims a fireball, 3 on
the square + 1 adjacent next round), spawned per section as each opens.

### Blazing Ramparts - open questions

1. ~~Board size and camera~~ Decided: scrollable, following the fire (built).
2. **Fire.** Damage (placeholder 4, 6 heroic), when it hits (start of the
   enemy turn?), grace rounds before it starts (placeholder 2), and whether it
   hurts cultists too.
3. ~~Overflow damage at a gate~~ Decided: the whole hit counts (built).
4. **Ssevatis's kit.** Stats and his deck (he only basic-attacks now). Does he
   do anything when he teleports, e.g. heal or summon adds?
5. **Vari'el's Deep Breath.** Does it hit cultists? Does it use defense rolls
   (placeholder: yes)? How does she pick her next lane (placeholder: over a
   random hero)? She's drawn at the edge of the visible window, but her breath
   currently covers the whole column above the fire: should it only cover the
   rows on screen? Does she breathe on round 1? Is there a heroic twist?
6. **Adds.** Stats, numbers and spawn positions per section are all
   placeholders. Do new adds keep spawning over time (Across the Wall style) or
   only when a section opens? Does a dead pyromancer's fireball still land
   (placeholder: it fizzles)?
7. ~~**Art.**~~ Done: Vari'el (`variel.png`, a 2x2 token), Ssevatis, the four cultists, gates,
   the fireball marker and a burning-row overlay all have images (`process_images.py`).
8. **Heroic** differs only by HP and fire damage so far. Loot table is empty.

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
