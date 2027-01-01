import combat_trace
from figure import FigureType
from game_conditions import Condition
from game_targeting import TargetingContext
from game_events import GameEvent
from combat_helpers import aoe_attack, chain_effect, targets_by_square
from event_helpers import modify_stat_temporarily

def warrior_taunt(figure, energy_spent, ui=None):
    modify_stat_temporarily(figure, {('targeting_parameters', TargetingContext.TARGETING_PRIORITY): 1})

def warrior_bastion(figure, energy_spent, ui=None):
    modify_stat_temporarily(figure, {'physical_def': -1, 'elemental_def': -1})

def warrior_shield_bash(warrior_figure, energy_spent, ui=None):
    ui.hero_attack(warrior_figure.hero, range=1, physical_damage=energy_spent, elemental_damage=0)
    warrior_figure.add_condition(Condition.SHIELDED, energy_spent, incremental=True, source=warrior_figure)
    
def paladin_smite(figure, energy_spent, ui=None):
    ui.hero_attack(figure.hero, range=1, physical_damage=0, elemental_damage=5)

def paladin_holy_shield(figure, energy_spent, ui=None):
    aoe_attack(figure, ui, range=1, elemental_damage=1)

    modify_stat_temporarily(figure, {
        'physical_def': -1,
        'elemental_def': -1,
        ('targeting_parameters', TargetingContext.TARGETING_PRIORITY): 1
    })

def paladin_healing_light(figure, energy_spent, ui=None):
    assert(energy_spent >= 1)
    callback_fn = lambda target: target.heal(2 * energy_spent, source=figure)
    ui.choose_friendly_target(figure.position, range=5, callback_fn=callback_fn)

def rogue_dual_wield(figure, energy_spent, ui=None):
    ui.hero_attack(figure.hero, range=1, physical_damage=2, elemental_damage=0)
    
def rogue_eviscerate_attack_listener(damage_source, hero):
    if damage_source == hero.figure:
        if not hero.figure.get_effect('gained_combo_points'):
            hero.figure.add_effect('combo_points', hero.figure.get_effect('combo_points') + 1, overwrite=True)
            hero.figure.add_effect('gained_combo_points', True, overwrite=True)

def rogue_eviscerate_turn_end_listener(hero):
    if not hero.figure.get_effect('gained_combo_points'):
        current_combo_points = hero.figure.get_effect('combo_points')
        hero.figure.add_effect('combo_points', max(0, current_combo_points - 1), overwrite=True)

    hero.figure.add_effect('gained_combo_points', False, overwrite=True)
    return

def rogue_eviscerate_setup(hero):
    hero.figure.add_effect('combo_points', 0)
    hero.figure.add_effect('gained_combo_points', False)
    hero.figure.map.events.register("damage_taken", lambda damage_source, **kwargs: rogue_eviscerate_attack_listener(damage_source, hero))
    hero.figure.map.events.register("hero_turn_end", lambda: rogue_eviscerate_turn_end_listener(hero))

def rogue_eviscerate(figure, energy_spent, ui=None):
    current_combo_points = figure.get_effect('combo_points')
    ui.hero_attack(
        figure.hero,
        physical_damage=2*current_combo_points,
        elemental_damage=0,
        range=1
    )
    figure.add_effect('combo_points', 0, overwrite=True)

def rogue_vanish(figure, energy_spent, ui=None):
    modify_stat_temporarily(figure, {('targeting_parameters', TargetingContext.TARGETING_PRIORITY): -1})

    # Check if there's an adjacent enemy
    adjacent_enemies = []
    for neighbor in figure.map.get_horver_neighbors(figure.position) + figure.map.get_diag_neighbors(figure.position):
        for fig in figure.map.get_square_contents(neighbor):
            if fig.figure_type in [FigureType.BOSS, FigureType.MINION]:
                adjacent_enemies.append(fig)
    
    # Only allow vanish movement if there's an adjacent enemy
    if adjacent_enemies:
        # Calculate valid vanish destinations (must move away from enemies)
        all_possible_moves = figure.hero.get_valid_move_destinations(2)
        current_pos = figure.position
        
        valid_vanish_destinations = {}  # keeps the path info, so hazards on the way count
        for destination, info in all_possible_moves.items():
            # Check if this destination is farther from ALL adjacent enemies
            can_move_here = True
            for enemy in adjacent_enemies:
                current_distance = figure.map.distance_to_figure(current_pos, enemy)
                new_distance = figure.map.distance_to_figure(destination, enemy)
                # Must move to greater distance from each enemy
                if new_distance <= current_distance:
                    can_move_here = False
                    break
            
            if can_move_here:
                valid_vanish_destinations[destination] = info
        
        if len(valid_vanish_destinations) > 0:
            valid_vanish_destinations[current_pos] = all_possible_moves[current_pos]  # Allow no-move option
            ui.hero_move(figure.hero, move_distance=2, valid_destinations=valid_vanish_destinations)

def ranger_power_shot(figure, energy_spent, ui=None):
    ui.hero_attack(figure.hero, physical_damage=5, elemental_damage=0, range=5)

def ranger_spirit_link(figure, energy_spent, ui=None):
    def spirit_link_callback(target):
        target.heal(1, source=figure)
        ui.hero_move(target.hero, move_distance=2)
    
    ui.choose_friendly_target(figure.position, range=5, callback_fn=spirit_link_callback, auto_cleanup=False)

def ranger_quick_step(figure, energy_spent, ui=None):
    assert ui
    ui.hero_move(figure.hero, move_distance=1)

def mage_fireball_callback(figure, target, dmg_dealt, ui):
    target.add_condition(Condition.BURN, 5, incremental=False, source=figure)

def mage_fireball(figure, energy_spent, ui=None):
    ui.hero_attack(
        figure.hero,
        physical_damage=0,
        elemental_damage=4,
        range=4,
        after_attack_callback=mage_fireball_callback
    )

def mage_fire_nova(figure, energy_spent, ui=None):
    aoe_attack(figure, ui, range=2, elemental_damage=energy_spent)

def mage_combustion_listener(mage_hero, figure, roll_data, damage_type, damage_source):
    """Modify defense roll for burning targets - reduce roll by 1 on exact defense match, grant bonus on critical success"""
    if damage_source != mage_hero.figure:
        return
    if damage_type == 'Elemental' and figure.get_condition(Condition.BURN) is not None:
        roll = roll_data["value"]
        if roll == 1:
            print('Mage Combustion triggered for bonus Energy!')
            mage_hero.gain_energy(1)
        elif roll == figure.effective_elemental_def:  # if you just barely missed
            # Reduce the roll by 1 so it fails the defense
            roll_data["value"] = roll - 1
            print('Mage Combustion triggered for extra damage!')

def mage_combustion_setup(hero):
    hero.figure.map.events.register(
        GameEvent.DEFENSE_ROLL, 
        lambda figure, roll_data, damage_type, damage_source: mage_combustion_listener(hero, figure, roll_data, damage_type, damage_source)
    )
    return

def priest_word_of_healing(figure, energy_spent, ui=None):
    callback_fn = lambda target: target.heal(3, source=figure)
    ui.choose_friendly_target(figure.position, range=5, callback_fn=callback_fn)

def priest_circle_of_healing(figure, energy_spent, ui=None):
    assert(energy_spent >= 1)
    heroes = figure.map.get_figures_by_type(FigureType.HERO, {TargetingContext.ALLY_TARGETABLE: True})
    with combat_trace.simultaneous():
        combat_trace.record('aoe', source=figure, origin=figure.position, radius=2, heal=True)
        for hero in heroes:
            if figure.map.distance_between(figure.position, hero.position) <= 2:
                hero.heal(energy_spent, source=figure)

def priest_renew(figure, energy_spent, ui=None):
    callback_fn = lambda target: target.add_condition(Condition.REGEN, 5, incremental=False, source=figure)
    ui.choose_friendly_target(figure.position, range=5, callback_fn=callback_fn)

# ---------------------------------------------------------------------------
# Playtest classes: Shaman, Warlock, Arcanist (new_characters.txt)
# ---------------------------------------------------------------------------
import random as _random


def _enemy_targets_in_range(figure, rng):
    return figure.hero.get_valid_attack_targets(rng)


def _choose_enemy(figure, ui, rng, on_pick):
    """Pick an enemy within `rng`; then on_pick(target), in the casting ability's colour."""
    targets = targets_by_square(_enemy_targets_in_range(figure, rng))
    if not targets:
        return
    trace_color = combat_trace.current_color()  # for when this resolves

    def resolve(coords):
        with combat_trace.color(trace_color):
            on_pick(targets[coords])

    ui.request_choice('hero_attack', list(targets), resolve, hero_name=figure.hero.name)


def _attack_with_followup(figure, ui, rng, physical, elemental, followup=None):
    """Pick an enemy within `rng` and attack it; then followup(target, target_squares, dmg_dealt).
    Like ui.hero_attack, but remembers where the target stood (it may die from the hit)."""
    def attack(target):
        squares = figure.map.squares_of(target)
        dmg = ui.map.deal_damage(figure, target, physical, elemental)
        if followup:
            followup(target, squares, dmg)
    _choose_enemy(figure, ui, rng, attack)


# --- Shaman -----------------------------------------------------------------

SHAMAN_RANGE = 5  # all three abilities
ARC_JUMP_RANGE = 2  # how far both Arcs reach with each jump, from the target before
ARC_AMOUNTS = (4, 2, 1)  # damage or healing to the first target, then to each one jumped to


def shaman_arc_of_lightning(figure, energy_spent, ui=None):
    def enemies():
        return [f for f in figure.map.get_figures_by_type([FigureType.BOSS, FigureType.MINION])
                if f.targeting_parameters[TargetingContext.ENEMY_TARGETABLE]]

    def strike(target, jump):
        ui.execute_attack(figure, target, 0, ARC_AMOUNTS[jump])

    _choose_enemy(figure, ui, SHAMAN_RANGE, lambda target: chain_effect(
        figure, target, strike, enemies, ARC_JUMP_RANGE, max_jumps=len(ARC_AMOUNTS) - 1))


def shaman_arc_of_healing(figure, energy_spent, ui=None):
    def wounded():
        return [f for f in figure.map.get_figures_by_type(FigureType.HERO)
                if f.targeting_parameters[TargetingContext.ALLY_TARGETABLE] and f.current_health < f.max_health]

    def strike(target, jump):
        target.heal(ARC_AMOUNTS[jump], source=figure)

    ui.choose_friendly_target(figure.position, range=SHAMAN_RANGE, callback_fn=lambda target: chain_effect(
        figure, target, strike, wounded, ARC_JUMP_RANGE, max_jumps=len(ARC_AMOUNTS) - 1,
        priority=lambda f: f.current_health / f.max_health))


def shaman_stoneskin(figure, energy_spent, ui=None):
    # Lower defence numbers are better (you block on a roll >= your defence).
    callback_fn = lambda target: modify_stat_temporarily(target, {'physical_def': -1, 'elemental_def': -1})
    ui.choose_friendly_target(figure.position, range=SHAMAN_RANGE, callback_fn=callback_fn)


# --- Warlock ----------------------------------------------------------------

def warlock_drain_life(figure, energy_spent, ui=None):
    def drain(target, target_squares, dmg):
        if dmg > 0 and figure in figure.map.figures:  # Riposte may have killed them
            figure.heal(dmg, source=figure)
    _attack_with_followup(figure, ui, 4, 0, 2 + energy_spent, drain)


def warlock_life_tap(figure, energy_spent, ui=None):
    figure.lose_health(2, source=figure)
    figure.hero.gain_energy(2)


def warlock_life_tap_castable(hero):
    return hero.figure.current_health > 2  # don't let it kill you


def _dead_pets(hero):
    return [p for p in hero.pets if p.figure not in hero.map.figures]


def _empty_adjacent_squares(figure):
    squares = []
    for c in figure.map.get_horver_neighbors(figure.position) + figure.map.get_diag_neighbors(figure.position):
        if not [f for f in figure.map.get_square_contents(c) if f.solid]:
            squares.append(c)
    return squares


def warlock_summon_castable(hero):
    if not hero.on_board:  # dead too: nowhere to summon it
        return False
    return bool(_dead_pets(hero)) and bool(_empty_adjacent_squares(hero.figure))


def warlock_summon_voidwalker(figure, energy_spent, ui=None):
    pet = _dead_pets(figure.hero)[0]

    def summon(coords):
        pf = pet.figure
        pf.current_health = pf.max_health
        pf.conditions = {}
        pf.active_effects = {}
        pet.activated = False          # it acts from next round
        pet.move_available = False
        pet.attack_available = False
        figure.map.add_figure(pf, coords)

    ui.request_choice('choose_friendly_target', _empty_adjacent_squares(figure), summon,
                      message=f'Place {pet.name}', hero_name=figure.hero.name)


# --- Arcanist ---------------------------------------------------------------

def arcanist_evocation(figure, energy_spent, ui=None):
    figure.hero.gain_energy(1)


def arcanist_arcane_link(figure, energy_spent, ui=None):
    allies = [f for f in figure.map.get_figures_within_distance(figure.position, 5)
              if f.figure_type == FigureType.HERO and f is not figure and not f.hero.is_pet]
    if not allies:
        return
    by_pos = {f.position: f for f in allies}
    ui.request_choice('choose_friendly_target', list(by_pos),
                      lambda coords: by_pos[coords].hero.gain_energy(energy_spent),
                      hero_name=figure.hero.name)


UNCONTROLLED_POWER = 'uncontrolled_power'


def arcanist_arcane_blast_cost(hero):
    return 1 + hero.figure.get_effect(UNCONTROLLED_POWER, 0)


def arcanist_arcane_blast(figure, energy_spent, ui=None):
    stacks = figure.get_effect(UNCONTROLLED_POWER, 0)

    def gain_stack(attacker, target, dmg, ui):
        figure.add_effect(UNCONTROLLED_POWER, stacks + 1, overwrite=True)
    ui.hero_attack(figure.hero, range=4, physical_damage=0, elemental_damage=5 + 3 * stacks,
                   after_attack_callback=gain_stack)


def arcanist_arcane_blast_setup(hero):
    hero.figure.add_effect(UNCONTROLLED_POWER, 0, overwrite=True)

    def on_basic_attack(figure, **kwargs):
        if figure is hero.figure:
            hero.figure.add_effect(UNCONTROLLED_POWER, 0, overwrite=True)
    hero.figure.map.events.register(GameEvent.HERO_BASIC_ATTACK, on_basic_attack)
