"""
Recount-style combat meter: per-hero damage done, healing done, overhealing and
damage taken for the current fight, shown by the frontend's DamageMeter panel.

Lives on the Map (`map.combat_meter`) so Undo / Restart Round roll it back with
the rest of the fight (GameStateSnapshot copies the whole map graph). Figure
calls it directly from lose_health / heal / add_condition; nothing here
registers event listeners. Everything is keyed by figure *name*, not object
identity, because a restored snapshot swaps in fresh Figure objects.

Attribution rules:
  - Damage done: HP a hero takes off a non-hero figure (overkill on a dying
    minion is not counted; boss overtime damage is). Burn/Bleed/Poison ticks count for
    the hero who last applied that condition to the target.
  - Healing done: HP a hero restores to a hero (self included). Overhealing is
    the part of a heal that hit full health. Regen ticks count for whoever
    applied the Regen.
  - Damage taken: HP any hero loses, broken down by what dealt it.
  - Damage dice / expected damage: damaging defense dice before rolls, and their
    expected unblocked damage from the target's defense thresholds alone.
  - Attacks taken: damaging events against a hero (including conditions and
    hazards), with physical and elemental dice also counted separately.
  - Activations / activation energy: each time a hero activates (Hero.activate),
    broken down by the cost paid. Pets activating with their owner don't count.
  - Ability energy: energy paid to cast abilities, broken down by ability.
  - Pets (e.g. the Warlock's Voidwalker) count as part of their owner: everything
    they do or take goes on the owner's bar, with breakdown lines tagged
    '(via <pet>)' / '(on <pet>)' so the pet's share can still be seen.
"""

from figure import FigureType
from game_conditions import Condition

# deal_damage()/heal() source strings used by conditions.py for condition ticks
CONDITION_TICK_SOURCES = {
    'Burning condition': Condition.BURN.value,
    'Bleeding condition': Condition.BLEED.value,
    'Poison condition': Condition.POISON.value,
    'Regen condition': Condition.REGEN.value,
}

STATS = ('damage_done', 'healing_done', 'overhealing', 'damage_taken',
         'activations', 'activation_energy', 'ability_energy',
         'damage_dice_rolled', 'expected_damage', 'attacks_taken',
         'physical_dice_taken', 'elemental_dice_taken', 'expected_damage_taken')

INCOMING_STATS = {'damage_taken', 'attacks_taken', 'physical_dice_taken',
                  'elemental_dice_taken', 'expected_damage_taken'}


def _pass_chance(defense):
    return min(max(defense - 1, 0), 6) / 6


def _name(obj):
    if obj is None:
        return None
    if isinstance(obj, str):
        return obj
    return getattr(obj, 'name', str(obj))


def _is_hero(obj):
    return getattr(obj, 'figure_type', None) == FigureType.HERO


def _pet_owner(figure):
    """The owner's Figure if `figure` is a pet hero, else None."""
    hero = getattr(figure, 'hero', None)
    owner = getattr(hero, 'owner', None)
    return owner.figure if owner is not None else None


class CombatMeter:
    def __init__(self):
        # hero name -> {'class': str|None, stat -> total, stat + '_by' -> {other name: total}}
        self.heroes = {}
        # (target name, condition) -> hero Figure that last applied it
        self._condition_sources = {}

    # -- recording (called from Figure) ---------------------------------------

    def _entry(self, figure_or_name):
        name = _name(figure_or_name)
        entry = self.heroes.get(name)
        if entry is None:
            hero = getattr(figure_or_name, 'hero', None)
            archetype = getattr(hero, 'archetype', None) or {}
            entry = {'class': archetype.get('name')}
            for stat in STATS:
                entry[stat] = 0
                entry[stat + '_by'] = {}
            self.heroes[name] = entry
        return entry

    def _add(self, hero, stat, other, amount):
        owner = _pet_owner(hero)
        if owner is not None:   # a pet's numbers roll up to its owner
            other = f"{other or 'Unknown'} ({'on' if stat in INCOMING_STATS else 'via'} {_name(hero)})"
            hero = owner
        entry = self._entry(hero)
        entry[stat] += amount
        other = other or 'Unknown'
        entry[stat + '_by'][other] = entry[stat + '_by'].get(other, 0) + amount

    def register_hero(self, figure):
        """Make a hero show up (at 0) before they've done anything. Pets get no row."""
        if _pet_owner(figure) is None:
            self._entry(figure)

    def _resolve_tick_source(self, source, target):
        """A Burn/Bleed/Regen tick: return the hero Figure that applied it, else None."""
        condition = CONDITION_TICK_SOURCES.get(source) if isinstance(source, str) else None
        if condition is None:
            return None
        return self._condition_sources.get((_name(target), condition))

    def note_condition(self, target, condition, source):
        if _is_hero(source):
            self._condition_sources[(_name(target), condition)] = source

    def record_damage_rolls(self, target, source, physical, elemental):
        dice = physical + elemental
        if dice <= 0:
            return
        expected = (physical * _pass_chance(target.effective_physical_def)
                    + elemental * _pass_chance(target.effective_elemental_def))
        if _is_hero(target):
            label = _name(source) or 'Unknown'
            if isinstance(source, str) and source in CONDITION_TICK_SOURCES:
                label = source.replace(' condition', '')
            self._add(target, 'attacks_taken', label, 1)
            if physical:
                self._add(target, 'physical_dice_taken', label, physical)
            if elemental:
                self._add(target, 'elemental_dice_taken', label, elemental)
            if expected:
                self._add(target, 'expected_damage_taken', label, expected)
        else:
            source_hero = source if _is_hero(source) else self._resolve_tick_source(source, target)
            if source_hero is not None:
                self._add(source_hero, 'damage_dice_rolled', _name(target), dice)
                if expected:
                    self._add(source_hero, 'expected_damage', _name(target), expected)

    def record_hp_loss(self, target, amount, source):
        if amount <= 0:
            return
        if _is_hero(target):
            label = _name(source) or 'Unknown'
            if isinstance(source, str) and source in CONDITION_TICK_SOURCES:
                label = source.replace(' condition', '')
            self._add(target, 'damage_taken', label, amount)
        else:
            self._credit_damage_done(target, amount, source, _name(target))

    def record_absorbed(self, target, amount, source):
        """Damage a Shielded enemy's shield soaked up (e.g. Sa'el's Storm Shield): it counts
        as damage done, listed under '<target> (shield)' in the breakdown. Shields on heroes
        don't count as damage taken (no HP was lost)."""
        if amount <= 0 or _is_hero(target):
            return
        self._credit_damage_done(target, amount, source, f'{_name(target)} (shield)')

    def _credit_damage_done(self, target, amount, source, label):
        if _is_hero(source):
            self._add(source, 'damage_done', label, amount)
            return
        source_hero = self._resolve_tick_source(source, target)
        if source_hero is not None:
            self._add(source_hero, 'damage_done', label, amount)

    def record_heal(self, target, healed, overheal, source):
        if not _is_hero(target):
            return
        if _is_hero(source):
            source_hero = source
        else:
            source_hero = self._resolve_tick_source(source, target)
            if source_hero is None:
                return
        if healed > 0:
            self._add(source_hero, 'healing_done', _name(target), healed)
        if overheal > 0:
            self._add(source_hero, 'overhealing', _name(target), overheal)

    def record_activation(self, hero_figure, cost):
        bucket = f'Cost {cost}'
        self._add(hero_figure, 'activations', bucket, 1)
        self._add(hero_figure, 'activation_energy', bucket, cost)

    def record_ability_energy(self, hero_figure, ability_name, energy):
        self._add(hero_figure, 'ability_energy', ability_name, energy)

    # -- output ---------------------------------------------------------------

    def serialize(self):
        return {
            'heroes': [
                {'name': name, 'class': entry['class'],
                 **{stat: entry[stat] for stat in STATS},
                 **{stat + '_by': dict(sorted(entry[stat + '_by'].items(), key=lambda kv: -kv[1]))
                    for stat in STATS}}
                for name, entry in self.heroes.items()
            ],
        }
