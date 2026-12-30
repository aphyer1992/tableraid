# Tableraid art prompts (OpenArt)

## Settings that matter more than the prompt

The first batch came out 2848x1600 (landscape) and full-body, which is why they didn't look like tokens. Before generating:

1. **Set the aspect ratio to 1:1 (square)** in OpenArt's image settings. Pixel size can't be set from the prompt, and "64x64" in the text was being ignored. `process_images.py` shrinks whatever you give it to 56px anyway.
2. **Paste this into the Negative prompt box:**
   > full body, legs, feet, weapon extending outside the circle, anything crossing the border, cropped, text, letters, watermark, landscape, multiple characters
3. **If OpenArt offers a style or image reference, give it one of your existing tokens** (`images/sael.png` or `images/como.png`). That's the most reliable way to match the set. Those work because they're a face or emblem that fills the circle on a coloured background, not a figure standing in a ring.

Every character token below ends with the same style text (markers and tiles use "single bold emblem" in place of the portrait wording):

> circular fantasy game token, close-up head-and-shoulders portrait filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

Save each result as `images/<file>.png` using the file name given, then run `process_images.py`. Code notes for later (I haven't changed any code): `process_images.py` only processes names in its `HERO_NAMES` list, so new names need adding there; it also shrinks everything to 56px, so the two 2x2 dragon tokens will need a larger output size (about 120px); and each figure needs `icon='<file>'` (or a `HERO_ICONS` entry in `Cell.jsx` for new hero classes) before the art shows up in game.

Tip: colour cues in the prompt are what make tokens readable at 56px on the board, so keep them in even if you trim other words. Mentioning a weapon tends to make the model show the whole weapon, so the prompts below keep weapons to "over the shoulder" or leave them out.

---

## 1. Blazing Ramparts (needed now, the fight is playable with no art)

**Vari'el, fire dragon** (`variel.png`). One image for both of her forms: the strafing flyer in Ramparts and the ground boss in Twin Dragons. It's a 2x2 token, so it should be a round token like the others, just with the dragon seen from above and coiled to fit inside the ring. It needs to look like a whole dragon rather than a face, so the Deep Breath passes still read as "dragon flying over". Generate it at 1:1. The 2x2 size means it'll be displayed at about 120px rather than 56, so it can carry a bit more detail than the small tokens.
> top-down view of a crimson and gold fire dragon seen from directly above, wings half-folded and tail curled around her body so the whole dragon fits inside the ring, small flames at her jaws, dark ember-red background, circular fantasy game token, whole dragon filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

**Ssevatis, Dragon Cult Gatekeeper** (`ssevatis.png`)
> dragonkin cult warlord wearing a horned dragon-skull helm, glowing orange eyes, heavy black and crimson plate pauldrons, the flaming blade of a halberd just visible behind one shoulder, circular fantasy game token, close-up head-and-shoulders portrait filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

**Cult Ironscale** (`cult_ironscale.png`, physical-resistant melee)
> armored dragon cultist covered in overlapping iron scales, grey steel helm with a dragon crest, dark red cloth, circular fantasy game token, close-up head-and-shoulders portrait filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

**Cult Emberguard** (`cult_emberguard.png`, elemental-resistant melee)
> dragon cultist warrior wreathed in glowing embers, light leather armor with orange flame runes, burning eyes, red and orange palette, circular fantasy game token, close-up head-and-shoulders portrait filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

**Cult Archer** (`cult_archer.png`)
> hooded dragon cultist archer dark red hood shadowing the face, bowstring across the chest, arrow fletchings over the shoulder, circular fantasy game token, close-up head-and-shoulders portrait filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

**Cult Pyromancer** (`cult_pyromancer.png`)
> robed dragon cultist mage conjuring a large fireball between raised hands, crimson robes with gold trim, dragon-scale mask, circular fantasy game token, close-up head-and-shoulders portrait filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

**Rampart Gate** (`rampart_gate.png`, obstacle tile)
> heavy fortified wooden and iron portcullis gate seen from above, studded iron bands, scorched edges, circular fantasy game token, single bold emblem filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

**Incoming Fireball** (`fireball_marker.png`, marker for next round's fireball)
> glowing orange target reticle on the ground with a fireball falling into it, warning marker, circular fantasy game token, single bold emblem filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

**Burning row** (`burning.png`, optional terrain tile like `lava.png`)
> burning stone floor tile with tall orange and yellow flames, seen from directly above, circular fantasy game token, single bold emblem filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

---

## 2. Aveliss the Seducer (needed now)

Her theme colour is a murky, sickly green (not the healing green), so the prompts lean on that.

**Aveliss the Seducer** (`aveliss.png`)
> sinister elegant sorceress queen in a black and deep purple gown, spider-silk veil, long dark hair, sickly murky green magic swirling around her hands, circular fantasy game token, close-up head-and-shoulders portrait filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

**Doomed Consort** (`consort.png`)
> pale enthralled male cultist servant in tattered dark robes, chains on wrists, hollow glowing green eyes,  circular fantasy game token, close-up head-and-shoulders portrait filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

**Death Bolt marker** (`death_bolt.png`, optional, for the aimed bolt)
> crackling bolt of murky dark green necrotic energy shaped like a skull-tipped arrow, circular fantasy game token, single bold emblem filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

---

## Mr. Smite (tutorial boss, done)

**Mr. Smite** (`smite.png`)
> fierce minotaur pirate brute, front-facing bull head with dark brown fur, broad snout with a heavy brass nose ring, large curved ivory horns, glowing amber eyes, scarred brow, red bandana, studded leather collar, deep teal-blue background, circular fantasy game token, close-up head portrait filling a round medallion, thick dark metal ring border, everything contained inside the circle, nothing crossing the border, bold flat icon style, plain white outside the circle, centered, square

---

## Darkstar (experimental boss)

The tokens in the game now are simple drawings that go straight into `frontend/public/images`. These replace them.

**Darkstar** (`darkstar.png`)
> a menacing black hole with two glowing narrow eyes in its dark centre, blazing red and gold accretion disk tilted around it, dark crimson space background, circular fantasy game token, single bold emblem filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

**Black Hole** (`black_hole.png`)
> a black hole with a glowing violet and blue accretion disk tilted around it, no face, deep indigo starry background, circular fantasy game token, single bold emblem filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

**Shooting Star** (`shooting_star.png`)
> a golden shooting star streaking diagonally with a long fiery tail, dark blue night sky background, circular fantasy game token, single bold emblem filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

**Falling Star** (`falling_star.png`)
> an icy pale blue star falling straight down with a beam of light above it, deep purple background, circular fantasy game token, single bold emblem filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

**Incoming Solar Flare** (`solar_flare.png`)
> a blazing sun with flares bursting out all around it, dark burnt orange background, circular fantasy game token, single bold emblem filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

---

## 3. New hero classes (from new_characters.txt)

The existing classes aren't people: each is a class symbol on a coloured disc (Warrior is crossed swords over a shield, Paladin a glowing hammer, Rogue a hooded face over a dagger, Ranger a bow and arrow, Mage a fire staff, Priest a golden sun). These follow that pattern, with each one given a different background colour so they're easy to tell apart on the board. Use the negative prompt from the top, plus "person, face, character, hands".

**Shaman** (`shaman.png`)
> a carved wooden totem pole topped with a stone eagle head, crackling blue lightning arcing around it, deep teal background, circular fantasy game token, single bold emblem filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

**Warlock** (`warlock.png`)
> a horned demonic skull wreathed in sickly green and purple flame, dark violet background, circular fantasy game token, single bold emblem filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

**Voidwalker** (`voidwalker.png`, the Warlock's pet; a minion, so it can be a face like Doomguard)
> face of a dark blue void demon made of swirling shadow, glowing violet eyes, heavy iron bracer framing it, black background, circular fantasy game token, single bold emblem filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

**Arcanist** (`arcanist.png`)
> a glowing magenta arcane orb ringed by three floating golden runes, open spellbook beneath it, deep purple background, circular fantasy game token, single bold emblem filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

**Druid** (`druid.png`, base form)
> a stag antler crown woven with green leaves and a single glowing seed, forest green background, circular fantasy game token, single bold emblem filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

Optional Druid forms, if you want the token to change per form (same green ring, different symbol):
- `druid_warden.png`: > a sprouting oak sapling with a soft green healing glow, forest green background, circular fantasy game token, single bold emblem filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square
- `druid_predator.png`: > three slashing feline claw marks over a cat's paw print, forest green background, circular fantasy game token, single bold emblem filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square
- `druid_challenger.png`: > a roaring bear head carved in bark and stone, forest green background, circular fantasy game token, single bold emblem filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

**Huntress** (`huntress.png`)
> a silver three-bladed moon glaive crossed with a feathered hunting arrow, pale crescent moon behind, midnight blue background, circular fantasy game token, single bold emblem filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

---

## 4. Existing fights still missing art

**Comorragh: Incoming Meteor** (`meteor_marker.png`)
> flaming meteor plunging toward a glowing yellow impact circle, warning marker, circular fantasy game token, single bold emblem filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

**Sa'el: Frost Tomb** (`frost_tomb.png`, shows as a plain blue square now)
> jagged block of blue ice with a frozen figure trapped inside, frost crystals around the edges, circular fantasy game token, single bold emblem filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

**Sa'el: Incoming Ice** (`ice_marker.png`)
> large icicle falling toward a pale blue impact circle on the ground, warning marker, circular fantasy game token, single bold emblem filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

**Across the Wall** (not in the campaign yet, so lower priority). Six beast-warrior minions and a boss, all with no art. I've described them as horned feline beastmen rather than by the "Charr" name, which OpenArt won't know reliably.
- `bonfazz.png`, Bonfazz Burntfur: > hulking horned feline beastman warlord with scorched fur, spiked iron armor,  ember-orange eyes, circular fantasy game token, close-up head-and-shoulders portrait filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square
- `beast_bladestorm.png`, Blade Storm: > horned feline beastman warrior  red war paint, circular fantasy game token, close-up head-and-shoulders portrait filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square
- `beast_axefiend.png`, Axe Fiend: > horned feline beastman brute  iron pauldrons, circular fantasy game token, close-up head-and-shoulders portrait filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square
- `beast_ashwalker.png`, Ash Walker: > horned feline beastman shaman cloaked in grey ash,  circular fantasy game token, close-up head-and-shoulders portrait filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square
- `beast_flamecaller.png`, Flamecaller: > horned feline beastman fire caster holding a swirling ball of flame overhead, circular fantasy game token, close-up head-and-shoulders portrait filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square
- `beast_stalker.png`, Stalker: > horned feline beastman sniper in a dark leather hood with a crossbow strap across the chest, circular fantasy game token, close-up head-and-shoulders portrait filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square
- `beast_scout.png`, Scout: > lean horned feline beastman scout with a signal horn on a cord, light leather gear, circular fantasy game token, close-up head-and-shoulders portrait filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square
- `firestorm_marker.png`, Firestorm: > swirling column of fire on the ground, warning marker, circular fantasy game token, single bold emblem filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

---

## 5. Coming later (Twin Dragons)

Twin Dragons has Sa'el and Vari'el both in dragon form, each using one 2x2 token for both ground and air phases. Vari'el's is in section 1.

**Sa'el, frost dragon** (`sael_dragon.png`, 2x2 token matching Vari'el; generate both in the same session so they look like a pair)
> top-down view of an icy blue and white frost dragon seen from directly above, wings half-folded and tail curled around her body so the whole dragon fits inside the ring, frost mist at her jaws, deep ice-blue background, circular fantasy game token, whole dragon filling a round medallion, thick dark metal ring border, solid colored background inside the ring, everything contained inside the circle, nothing crossing the border, flat icon style, transparent outside the circle, centered, square

Heart of Corruption isn't designed yet, so nothing to prompt for there. Items don't use images anywhere in the UI today, so I've left them out; say the word if you want item icons too.
