"""Craftable items: small, generic boosts any hero can use. The campaign hands out
one at random each week, win or lose (CampaignSession._advance_week), so a party
that keeps wiping still gets a little stronger. Keep these weak."""
from items.item_base import Item, ItemSlot
from heroes.ability import Ability


# ---------------------------------------------------------------------------
# Health Potion — Potion
# ---------------------------------------------------------------------------

class HealthPotion(Item):
    def __init__(self):
        super().__init__(
            id='health_potion',
            name='Health Potion',
            slot=ItemSlot.POTION,
            description="Use once per fight: regain 2 HP.",
        )

    def apply(self, hero, fight_map):
        def effect_fn(figure, energy_spent, ui=None):
            potion_ability.per_fight_used = True
            figure.heal(2, source=figure)
            print(f"{hero.name}: Health Potion — regained 2 HP.")

        potion_ability = Ability(
            name='Health Potion',
            description="Once per fight: regain 2 HP.",
            effect_fn=effect_fn,
            energy_cost=0,
            hotkey=None,
        )
        potion_ability.hero = hero
        hero.abilities.append(potion_ability)


# ---------------------------------------------------------------------------
# Enchanted Armor — Armor
# ---------------------------------------------------------------------------

class EnchantedArmor(Item):
    def __init__(self):
        super().__init__(
            id='enchanted_armor',
            name='Enchanted Armor',
            slot=ItemSlot.ARMOR,
            description="+1 Max HP.",
        )

    def apply(self, hero, fight_map):
        hero.figure.max_health += 1
        hero.figure.current_health += 1


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

ALL_ITEMS = [
    HealthPotion(),
    EnchantedArmor(),
]
