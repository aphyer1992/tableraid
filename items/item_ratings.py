"""Design ratings: how useful each item is on each hero.

This is a design-tracking aid, not game logic. Nothing in the engine reads it.
`python item_coverage.py` turns it into docs/ITEM_COVERAGE.md and fails if an
item in ITEM_REGISTRY has no rating here, so add a row whenever you add an item.

Ratings:
  G = Great          (an item you'd build around / fight over on this hero)
  O = Okay           (a real but unexciting upgrade)
  N = Nearly useless (works in principle, rarely matters)
  U = Useless        (does nothing, or the hero can't trigger it)

Column order is HEROES below. Keep `why` short: it is the reasoning for
whoever next re-rates the item after a hero or item changes.
"""

HEROES = ['Warrior', 'Paladin', 'Rogue', 'Ranger', 'Mage', 'Priest']

# item_id: (Warrior, Paladin, Rogue, Ranger, Mage, Priest, why)
ITEM_RATINGS = {
    # --- Sa'el ---------------------------------------------------------------
    'frozen_crown': ('N', 'O', 'U', 'U', 'G', 'O',
        "Needs 4+ ability energy in one turn. Mage hits it with Fireball + Nova; Paladin/Priest "
        "with all three 1-costs or a big X; Warrior only via a big Shield Bash; Rogue (max 2) "
        "and Ranger (max 2) never can."),
    'storms_eye': ('O', 'G', 'O', 'N', 'O', 'N',
        "Costs your Move. Paladin stands still in melee and has no Move-cost abilities, and it stacks with Holy Shield. Warrior/Rogue trade Bastion/Dual Wield for AoE, worth it vs minions. Mage gets Combustion value but range 2 is risky. Ranger (Power Shot costs Move) and Priest want to stay back."),
    'icicle_shards': ('N', 'O', 'G', 'G', 'U', 'U',
        "Needs 2+ ones on one physical hit, so big physical hits: Power Shot 5, Eviscerate, "
        "basic 3s. Warrior's basic is 2. Mage/Priest deal no physical damage. Takes both hands."),
    'glacial_bulwark': ('G', 'G', 'O', 'O', 'N', 'U',
        "Re-roll on a failed physical defence, refreshed each activation. Best on low phys-def heroes who get hit (Warrior 3, Paladin 4); Rogue/Ranger (5) block a re-roll 1/3 of the time. Priest's re-roll is 1/6; Mage's phys def 7 can never block, so it does nothing."),
    'robes_of_true_ice': ('O', 'G', 'O', 'O', 'G', 'G',
        "+1 max energy matters to everyone, most to heroes with X-costs and several paid abilities. Elemental defence improves by 1, physical worsens by 1: a pure gain on Mage (phys def 7 already never blocks), a real cost on Warrior/Paladin who tank physical hits."),
    'mana_storm_potion': ('N', 'G', 'N', 'O', 'G', 'G',
        "Saves 1 per paid ability cast that round. Paladin/Priest have three, Mage two (incl. "
        "Fireball 2 -> 1), Ranger two, Warrior/Rogue one."),
    # --- Comorragh -----------------------------------------------------------
    'crown_of_agony': ('O', 'O', 'O', 'O', 'O', 'O',
        "1 HP per new negative condition on you. Bosses put Burn/Bleed/Slow/Stun on everyone, so it fires on any hero; it fires most on tanks but not enough to call Great. Set piece with Choker of Torment."),
    'doomfists': ('O', 'O', 'G', 'N', 'N', 'N',
        "One re-roll of an enemy 6 per turn, only when adjacent. Rogue attacks adjacent most "
        "(basic, Dual Wield, Eviscerate). Casters only trigger it by accident (Fire Nova adjacent)."),
    'hellchargers': ('G', 'G', 'O', 'N', 'N', 'N',
        "Gap-closer + basic melee, +1 elemental on a 3+ charge (Warrior's only elemental damage). "
        "Rogue usually wants its Move for Dual Wield. Ranged heroes lose their range to use it."),
    'choker_of_torment': ('O', 'O', 'O', 'O', 'O', 'O',
        "Cheaper activation below half HP. Every hero spends turns below half HP in a hard fight; low-HP back-liners (5 max HP) get there fast. Set piece with Crown of Agony."),
    'ring_of_regeneration': ('G', 'G', 'O', 'O', 'O', 'O',
        "Regen 5 at fight start is up to 5 HP if you take early hits; tanks always do, everyone else usually does. Extends Priest Renew / other Regen on you by 1."),
    'ritualists_cape': ('N', 'U', 'U', 'U', 'G', 'O',
        "Only conditions you apply at 3+: Mage Burning 5 -> 6 (and more Combustion turns), Priest "
        "Renew 5 -> 6, Warrior Shield Bash X>=3. Rogue/Ranger only via Icicle Shards' Bleed 5."),
    # --- Crafted -------------------------------------------------------------
    'health_potion': ('O', 'O', 'O', 'O', 'O', 'O',
        "Once per fight, 2 HP. Generic by design (crafted items are meant to be weak)."),
    'enchanted_armor': ('O', 'O', 'O', 'O', 'O', 'O',
        "+1 max HP. Generic by design."),
}
