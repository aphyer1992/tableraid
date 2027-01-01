from heroes.ability_effects import (
    warrior_taunt,
    warrior_bastion,
    warrior_shield_bash,
    paladin_smite,
    paladin_holy_shield,
    paladin_healing_light,
    rogue_dual_wield,
    rogue_eviscerate,
    rogue_eviscerate_setup,
    rogue_vanish,
    ranger_power_shot,
    ranger_spirit_link,
    ranger_quick_step,
    mage_fireball,
    mage_fire_nova,
    mage_combustion_setup,
    priest_word_of_healing,
    priest_circle_of_healing,
    priest_renew,
    shaman_arc_of_lightning,
    shaman_arc_of_healing,
    shaman_stoneskin,
    warlock_drain_life,
    warlock_life_tap,
    warlock_life_tap_castable,
    warlock_summon_voidwalker,
    warlock_summon_castable,
    arcanist_evocation,
    arcanist_arcane_link,
    arcanist_arcane_blast,
    arcanist_arcane_blast_cost,
    arcanist_arcane_blast_setup,
)
from attack_colors import FIRE, HOLY, HEAL, LIGHTNING, SHADOW, ARCANE

class Ability:
    def __init__(self, name, description, effect_fn, energy_cost=0, variable_cost=False, move_cost=False, attack_cost=False, passive=False, usable_off_turn=False, setup_routine=None, hotkey=None, color=None, can_cast_fn=None, cost_fn=None, cant_cast_text=None):
        self.name = name
        self.description = description
        self.energy_cost = energy_cost
        self.variable_cost = variable_cost
        if self.variable_cost:
            assert(energy_cost == 1) # for now we expect this
        self.move_cost = move_cost
        self.attack_cost = attack_cost
        self.effect_fn = effect_fn
        self.passive = passive
        self.usable_off_turn = usable_off_turn
        self.setup_routine = setup_routine
        self.hotkey = hotkey
        self.color = color  # animation colour for everything this ability does (attack_colors.py)
        self.can_cast_fn = can_cast_fn  # optional extra castability check: fn(hero) -> bool
        self.cant_cast_text = cant_cast_text  # what to tell the player when can_cast_fn says no
        self.cost_fn = cost_fn  # optional: fn(hero) -> base energy cost, for costs that change (Arcane Blast)
        self.used = False
        self.per_fight_used = False  # Set True for once-per-fight abilities; NOT reset by reset_turn()
        self.hero = None  # This will be set when the ability is assigned to a hero

    def base_cost(self):
        """Energy cost before modifiers."""
        if self.cost_fn is not None and self.hero is not None:
            return self.cost_fn(self.hero)
        return self.energy_cost

    def effective_cost(self):
        """Energy cost after modifiers (e.g. Mana Storm Potion reduces all costs by 1)."""
        return max(0, self.base_cost() + (self.hero.ability_cost_modifier if self.hero else 0))

    # X-cost abilities: the player picks X (the effect size); the energy paid is
    # X adjusted by cost modifiers, so Mana Storm makes X=2 cost 1 energy.
    def min_x(self):
        return self.energy_cost

    def cost_for_x(self, x):
        return max(0, x + (self.hero.ability_cost_modifier if self.hero else 0))

    def max_x(self):
        """Largest X the hero can currently afford."""
        if not self.hero:
            return self.energy_cost
        x = self.min_x()
        while self.cost_for_x(x + 1) <= self.hero.current_energy:
            x += 1
        return x

    def cast_blocker(self):
        """Why this ability can't be used right now (a message for the player), or None if it can."""
        if self.passive:
            return "Passive: always on, nothing to press"
        if self.per_fight_used:
            return "Already used this fight"
        if self.used:
            return "Already used this turn"
        if not self.hero.activated and not self.usable_off_turn:
            if self.hero.is_pet:
                return f"{self.hero.name} acts when {self.hero.owner.name} activates"
            return f"{self.hero.name} has to activate first"
        if self.hero.current_energy < self.effective_cost():
            return f"Needs {self.effective_cost()} energy; {self.hero.name} has {self.hero.current_energy}"
        if self.move_cost and not self.hero.move_available:
            return f"{self.hero.name} has already used their Move"
        if self.attack_cost and not self.hero.attack_available:
            return f"{self.hero.name} has already used their Attack"
        if self.can_cast_fn is not None and not self.can_cast_fn(self.hero):
            return self.cant_cast_text or "Can't be used right now"
        return None

    def is_castable(self):
        return self.cast_blocker() is None

taunt_ability = Ability(
    name="Taunt",
    description="Until next turn, enemies will prioritize you over equidistant heroes.",
    energy_cost=0,
    variable_cost=False,
    move_cost=False,
    attack_cost=False,
    effect_fn = warrior_taunt,
    hotkey='t'
)

bastion_ability = Ability(
    name="Bastion",
    description="Raise your shield, improving your defenses by 1 until next turn.",
    energy_cost=0,
    variable_cost=False,
    move_cost=True,
    attack_cost=False,
    effect_fn = warrior_bastion,
    hotkey='b'
)

shield_bash_ability = Ability(
    name="Shield Bash",
    description="Deal X physical damage to an adjacent enemy and gain X shield counters.",
    energy_cost=1,
    variable_cost=True,
    move_cost=False,
    attack_cost=False,
    effect_fn=warrior_shield_bash,
    hotkey='s'
)

smite_ability = Ability(
    color=HOLY,
    name="Smite",
    description="Deal 5 elemental damage to an adjacent enemy.",
    energy_cost=1,
    variable_cost=False,
    move_cost=False,
    attack_cost=True,
    effect_fn=paladin_smite,
    hotkey='s'
)

holy_shield_ability = Ability(
    color=HOLY,
    name="Holy Shield",
    description="Deal 1 Elemental damage to all adjacent enemies.  Raise your defenses by 1 and taunt until next turn.",
    energy_cost=1,
    variable_cost=False,
    move_cost=False,
    attack_cost=False,
    effect_fn=paladin_holy_shield,
    hotkey='h'
)

healing_light_ability = Ability(
    color=HEAL,
    name="Healing Light",
    description="Heal an ally within Range 5 for 2 health per energy spent.",
    energy_cost=1,
    variable_cost=True,
    move_cost=False,
    attack_cost=False,
    effect_fn=paladin_healing_light,
    hotkey='l'
)

dual_wield_ability = Ability(
    name="Dual Wield",
    description="Deal 2 physical damage to an adjacent enemy.",
    energy_cost=0,
    variable_cost=False,
    move_cost=True,
    attack_cost=False,
    effect_fn=rogue_dual_wield,
    hotkey='d'
)

eviscerate_ability = Ability(
    name="Eviscerate",
    description="Consume all combo points to deal 2 physical damage per combo point to an adjacent enemy.  (You gain a combo point once per turn when you attack.  You lose a combo point if a turn passes without you attacking).",
    energy_cost=2,
    variable_cost=False,
    move_cost=False,
    attack_cost=False,
    effect_fn=rogue_eviscerate,
    setup_routine=rogue_eviscerate_setup,
    hotkey='e'
)

vanish_ability = Ability(
    name="Vanish",
    description="Until your next turn, enemies will deprioritize you over equidistant heroes.  If you are adjacent to an enemy, you may move up to 2 spaces away from them.",
    energy_cost=0,
    variable_cost=False,
    move_cost=False,
    attack_cost=False,
    effect_fn=rogue_vanish,
    hotkey='v'
)

power_shot_ability = Ability(
    name="Power Shot",
    description="Deal 5 physical damage to an enemy within Range 5.",
    energy_cost=1,
    variable_cost=False,
    move_cost=True,
    attack_cost=True,
    effect_fn=ranger_power_shot,
    hotkey='p'
)

spirit_link_ability = Ability(
    name="Spirit Link",
    description="Heal an ally within Range 5 for 1 health and allow them to move up to 2 spaces.",
    energy_cost=1,
    variable_cost=False,
    move_cost=False,
    attack_cost=False,
    effect_fn=ranger_spirit_link,
    hotkey='l'
)

quick_step_ability = Ability(
    name="Quick Step",
    description="Move up to 1 spaces in any direction.  This ability can be used even if you have not activated.",
    energy_cost=0,
    variable_cost=False,
    move_cost=False,
    attack_cost=False,
    usable_off_turn=True,
    effect_fn=ranger_quick_step,
    hotkey='q'
)

fireball_ability = Ability(
    color=FIRE,
    name="Fireball",
    description="Deal 4 elemental damage to an enemy within Range 4 and apply Burning 5.",
    energy_cost=2,
    variable_cost=False,
    move_cost=False,
    attack_cost=True,
    effect_fn=mage_fireball,
    hotkey='f'
)

fire_nova_ability = Ability(
    color=FIRE,
    name="Fire Nova",
    description="Deal X elemental damage to all enemies within Range 2.",
    energy_cost=1,
    variable_cost=True,
    move_cost=False,
    attack_cost=False,
    effect_fn=mage_fire_nova,
    hotkey='n'
)

combustion_ability = Ability(
    name="Combustion",
    description="When dealing elemental damage to burning enemies, they have -1 defense, and for every 1 they roll you regain 1 energy.",
    energy_cost=0,
    variable_cost=False,
    move_cost=False,
    attack_cost=False,
    passive=True,
    effect_fn=None,
    setup_routine=mage_combustion_setup
)

word_of_healing_ability = Ability(
    color=HEAL,
    name="Healing Word",
    description="Heal an ally within Range 5 for 3 health.",
    energy_cost=1,
    variable_cost=False,
    move_cost=False,
    attack_cost=False,
    effect_fn=priest_word_of_healing,
    hotkey='w'
)

circle_of_healing_ability = Ability(
    color=HEAL,
    name="Healing Circle",
    description="Heal all allies within Range 2 for X health.",
    energy_cost=1,
    variable_cost=True,
    move_cost=False,
    attack_cost=False,
    effect_fn=priest_circle_of_healing,
    hotkey='c'
)

renew_ability = Ability(
    color=HEAL,
    name="Renew",
    description="Apply Regen 5 to an ally within Range 5.",
    energy_cost=1,
    variable_cost=False,
    move_cost=False,
    attack_cost=True,
    effect_fn=priest_renew,
    hotkey='r'
)

# ---------------------------------------------------------------------------
# Playtest classes: Shaman, Warlock, Arcanist (new_characters.txt)
# ---------------------------------------------------------------------------

arc_of_lightning_ability = Ability(
    color=LIGHTNING,
    name="Arc of Lightning",
    description="Deal 4 elemental damage to an enemy within Range 5. It then jumps to another enemy within Range 2 of the target for 2, and from there to a third within Range 2 for 1 (random if several).",
    energy_cost=1,
    attack_cost=True,
    effect_fn=shaman_arc_of_lightning,
    hotkey='l'
)

arc_of_healing_ability = Ability(
    color=HEAL,
    name="Arc of Healing",
    description="Heal an ally within Range 5 for 4. It then jumps to another wounded hero within Range 2 of them for 2, and from there to a third within Range 2 for 1, choosing whoever has the lowest % of their health left.",
    energy_cost=2,
    move_cost=True,
    effect_fn=shaman_arc_of_healing,
    hotkey='h'
)

stoneskin_ability = Ability(
    name="Stoneskin",
    description="A hero within Range 5 (you included) improves all their defenses by 1 until next turn.",
    energy_cost=0,
    effect_fn=shaman_stoneskin,
    hotkey='s'
)

drain_life_ability = Ability(
    color=SHADOW,
    name="Drain Life",
    description="Deal 2+X elemental damage to an enemy within Range 4. You heal 1 HP for each HP the target loses.",
    energy_cost=1,
    variable_cost=True,
    move_cost=True,
    attack_cost=True,
    effect_fn=warlock_drain_life,
    hotkey='d'
)

life_tap_ability = Ability(
    color=SHADOW,
    name="Life Tap",
    description="Lose 2 HP and gain 2 energy. (Can't be used at 2 HP or less.)",
    energy_cost=0,
    effect_fn=warlock_life_tap,
    can_cast_fn=warlock_life_tap_castable,
    cant_cast_text="Not enough HP",
    hotkey='t'
)

summon_voidwalker_ability = Ability(
    color=SHADOW,
    name="Summon Voidwalker",
    description="If your Voidwalker is dead, resummon it at full health in a square adjacent to you. (You start each fight with it. It acts whenever you activate, for free.)",
    energy_cost=5,
    effect_fn=warlock_summon_voidwalker,
    can_cast_fn=warlock_summon_castable,
    cant_cast_text="Only when your Voidwalker is dead and there's a free square next to you",
    hotkey='v'
)

evocation_ability = Ability(
    color=ARCANE,
    name="Evocation",
    description="Gain 1 energy. Uses your Move.",
    energy_cost=0,
    move_cost=True,
    effect_fn=arcanist_evocation,
    hotkey='e'
)

arcane_link_ability = Ability(
    color=ARCANE,
    name="Arcane Link",
    description="Another hero within Range 5 gains X energy.",
    energy_cost=1,
    variable_cost=True,
    effect_fn=arcanist_arcane_link,
    hotkey='k'
)

arcane_blast_ability = Ability(
    color=ARCANE,
    name="Arcane Blast",
    description="Deal 5 elemental damage to an enemy within Range 4, then gain a stack of Uncontrolled Power. Each stack makes this cost 1 more energy and deal 3 more damage. A basic attack clears all stacks.",
    energy_cost=1,
    effect_fn=arcanist_arcane_blast,
    cost_fn=arcanist_arcane_blast_cost,
    attack_cost=True,
    setup_routine=arcanist_arcane_blast_setup,
    hotkey='b'
)
