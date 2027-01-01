from attack_colors import ICE
import combat_trace
from figure import Figure, FigureType
from coords import Coords
from combat_helpers import aoe_attack, aoe_attack_all_heroes
from encounters.enemy_ai import basic_action, choose_target_hero, make_enemy_move, reach
from game_events import GameEvent
from game_conditions import Condition
from game_targeting import TargetingContext
import random

BITING_COLD_SOURCE = "Biting Cold"  # damage_source of the proc damage
FROST_TOMB_DAMAGE = 1  # Elemental, to the hero inside at the start of every hero and enemy turn
# (Physical, Elemental) damage of Ice Collapse on a marked square and next to it
ICE_COLLAPSE_DIRECT = (4, 4)
ICE_COLLAPSE_ADJACENT = (1, 1)

def sael_biting_cold_listener(figure, roll_data, damage_type, map, damage_source=None):
    """DEFENSE_ROLL listener: an Elemental defense roll at or below the Biting Cold
    counter count Slows the hero and deals them 1 Elemental damage. The proc is only
    tallied here; sael_biting_cold_damage_listener deals it once the hit that caused
    it is over. Rolls against the proc damage itself never proc again."""
    if damage_source == BITING_COLD_SOURCE:
        return
    counters = map.encounter.biting_cold_counters
    roll = roll_data["value"]
    if damage_type == 'Elemental' and figure.figure_type == FigureType.HERO and roll <= counters:
        print(f"{figure.name} is affected by Biting Cold!")
        figure.add_condition(Condition.SLOWED, 1)
        pending = figure.get_effect('biting_cold_pending') or 0
        figure.add_effect('biting_cold_pending', pending + 1, overwrite=True)

def sael_biting_cold_damage_listener(figure, **kwargs):
    """DAMAGE_RESOLVED listener: deal the procs from the hit that just finished, as
    ordinary Elemental damage (1 per proc) that the hero can defend against or
    absorb with Shielded. It is its own hit, so it never adds to the original hit's
    damage or knockback, and it costs health even after Eye of the Storm, whose own
    damage only knocks back."""
    pending = figure.get_effect('biting_cold_pending')
    if not pending:
        return
    figure.add_effect('biting_cold_pending', None, overwrite=True)
    if figure.current_health > 0:  # the hit itself may have killed them
        figure.take_damage(0, pending, damage_source=BITING_COLD_SOURCE)

def tail_lash(map, sael, main_target):
    """Two-player fight: after her basic attack, a second one against someone else next to her. The
    basic attack's target is only hit again if nobody else is in reach."""
    damage = map.encounter.tuning['tail_lash']
    in_reach = [h for h in map.get_figures_by_type(FigureType.HERO, {TargetingContext.ENEMY_TARGETABLE: True})
                if reach(map, sael, h) <= sael.attack_range]
    if not damage or not in_reach:
        return
    random.shuffle(in_reach)
    target = max(in_reach, key=lambda h: h.targeting_parameters[TargetingContext.TARGETING_PRIORITY]
                 - (100 if h is main_target else 0))
    print(f"Sa'el lashes her tail at {target.name}!")
    map.deal_damage(sael, target, physical_damage=damage, elemental_damage=0)

def sael_basic_action(map, sael):
    basic_action(map, sael, lambda target: tail_lash(map, sael, target))

def sael_avalanche_crush(map, sael):
    def knockback_listener(figure, damage_taken, damage_source, **kwargs):
        if figure.figure_type == FigureType.HERO and isinstance(damage_source, Figure) and damage_source.figure_type == FigureType.BOSS:
            map.knock_back(figure, map.nearest_square_of(damage_source, figure.position), damage_taken['physical_damage_taken'])

    listener_id = map.events.register(GameEvent.DAMAGE_TAKEN, knockback_listener)
    for _ in range(map.encounter.tuning['avalanche_attacks']):  # without tail lashes
        basic_action(map, sael)
    map.events.deregister(GameEvent.DAMAGE_TAKEN, listener_id)

def sael_frozen_servants(map, sael):
    sael_basic_action(map, sael)

    health = map.encounter.tuning['elemental_health']
    map.add_figure(Figure("Frost Elemental", FigureType.MINION, health=health, physical_def=4, elemental_def=4, move=1, physical_dmg=1, elemental_dmg=1, icon='elemental', attack_color=ICE), Coords(0, map.height - 3), on_occupied='find_empty')
    map.add_figure(Figure("Frost Elemental", FigureType.MINION, health=health, physical_def=4, elemental_def=4, move=1, physical_dmg=1, elemental_dmg=1, icon='elemental', attack_color=ICE), Coords(map.width - 1, map.height - 3), on_occupied='find_empty')
    
def storm_shield_pulse(map, sael):
    print('Storm Shield pulse from Sa\'el!')
    aoe_attack_all_heroes(sael, map, elemental_damage=1)

def sael_storm_shield(map, sael):
    sael_basic_action(map, sael)
    sael.add_condition(Condition.SHIELDED, map.encounter.tuning['storm_shield'], incremental=True)
    storm_shield_pulse(map, sael)

    listener_id = None  # placeholder

    def shield_listener():
        if sael.get_condition(Condition.SHIELDED):
            storm_shield_pulse(map, sael)
        else:
            map.events.deregister(GameEvent.BOSS_TURN_START, listener_id)

    listener_id = map.events.register(GameEvent.BOSS_TURN_START, shield_listener)
    
def sael_icicle_shards(map, sael):
    sael_basic_action(map, sael)

    heroes = map.get_figures_by_type(FigureType.HERO, {TargetingContext.AOE_ABILITY_HITTABLE: True})
    with combat_trace.simultaneous():
        combat_trace.record('aoe', source=sael, origin=sael.position, radius=None, physical=1, elemental=0)
        for hero in heroes:
            dmg_dealt = map.deal_damage(sael, hero, physical_damage=1, elemental_damage=0)
            if dmg_dealt > 0:
                hero.add_condition(Condition.BLEED, hero.max_health - hero.current_health)

def sael_chilling_winds(map, sael):
    sael_basic_action(map, sael)

    heroes = map.get_figures_by_type(FigureType.HERO, {TargetingContext.AOE_ABILITY_HITTABLE: True})
    with combat_trace.simultaneous():
        combat_trace.record('aoe', source=sael, origin=sael.position, radius=None, physical=0, elemental=1)
        for hero in heroes:
            dmg_dealt = map.deal_damage(sael, hero, physical_damage=0, elemental_damage=1)
            if dmg_dealt > 0:
                hero.add_condition(Condition.SLOWED, 1)

def sael_frost_tomb(map, sael):
    sael_basic_action(map, sael)
    candidates = map.get_figures_by_type(FigureType.HERO, {TargetingContext.ENEMY_TARGETABLE: True})
    if not candidates:
        return  # every remaining hero is already entombed/untargetable (or the basic action killed the last one)
    count = min(map.encounter.tuning['frost_tomb_targets'], len(candidates))
    for target_hero in [random.choice(candidates)] if count == 1 else random.sample(candidates, count):
        entomb(map, target_hero)

def entomb(map, target_hero):
    tomb = Figure("Frost Tomb", FigureType.MINION, health=map.encounter.tuning['frost_tomb_health'], physical_def=4, elemental_def=4, move=0, cell_color="#0D126B", attack_color=ICE, icon='frost_tomb')
    tomb.targeting_parameters[TargetingContext.RENDERING_PRIORITY] = 1 # in front of the hero.
    map.add_figure(tomb, target_hero.position, on_occupied='colocate')

    # Make hero not targetable by enemies or AOE, but still targetable by allies
    target_hero.targeting_parameters[TargetingContext.ENEMY_TARGETABLE] = False
    target_hero.targeting_parameters[TargetingContext.AOE_ABILITY_HITTABLE] = False
    target_hero.add_condition(Condition.STUNNED, 99)
    target_hero.add_effect('entombed', True, overwrite=True)

    # Disable the hero's ability to activate
    target_hero.hero.can_activate = False

    def tomb_damage_listener():
        if target_hero not in map.figures:
            return  # hero already dead, nothing to damage
        if not target_hero.get_effect('entombed'):
            return  # hero was freed (e.g. by restart round restoring snapshot)
        map.deal_damage(tomb, target_hero, physical_damage=0, elemental_damage=FROST_TOMB_DAMAGE)

    def tomb_freedom_listener(figure):
        if figure != tomb and figure != target_hero:
            return

        # Deregister all tomb-related listeners regardless of which figure died
        map.events.deregister(GameEvent.HERO_TURN_START, hero_damage_listener_id)
        map.events.deregister(GameEvent.BOSS_TURN_START, boss_damage_listener_id)
        map.events.deregister(GameEvent.FIGURE_DEATH, death_listener_id)

        if figure == tomb:
            # Tomb was destroyed — free the hero (if still alive)
            if target_hero in map.figures:
                target_hero.targeting_parameters[TargetingContext.ENEMY_TARGETABLE] = True
                target_hero.targeting_parameters[TargetingContext.AOE_ABILITY_HITTABLE] = True
                target_hero.remove_condition(Condition.STUNNED)
                target_hero.add_effect('entombed', None, overwrite=True)
                target_hero.hero.can_activate = True
                for ability in target_hero.hero.abilities:
                    ability.used = False
        else:
            # Hero died while entombed — remove the now-empty tomb. A Voidwalker can be
            # summoned again, and mustn't come back untargetable.
            target_hero.targeting_parameters[TargetingContext.ENEMY_TARGETABLE] = True
            target_hero.targeting_parameters[TargetingContext.AOE_ABILITY_HITTABLE] = True
            if tomb in map.figures:
                map.remove_figure(tomb)

    # tomb regularly damages, you are freed when it dies
    hero_damage_listener_id = map.events.register(GameEvent.HERO_TURN_START, lambda: tomb_damage_listener())
    boss_damage_listener_id = map.events.register(GameEvent.BOSS_TURN_START, lambda: tomb_damage_listener())
    death_listener_id = map.events.register(GameEvent.FIGURE_DEATH, lambda figure: tomb_freedom_listener(figure))

def sael_whirlwind(map, sael):
    target_hero = choose_target_hero(map, sael)
    if target_hero:  # no targetable hero (e.g. all entombed): stay put, still whirl
        make_enemy_move(map, enemy=sael, player=target_hero)
    aoe_attack(sael, map, range=2, 
               physical_damage=sael.physical_dmg, 
               elemental_damage=sael.elemental_dmg + 1, 
               target_type=FigureType.HERO)

def sael_frost_breath(map, sael):
    target_hero = choose_target_hero(map, sael)
    if not target_hero:
        return
    make_enemy_move(map, enemy=sael, player=target_hero)

    breath_range = map.encounter.tuning['frost_breath_range']  # None: out to the edge of the board
    if reach(map, sael, target_hero) <= sael.attack_range:
        target_area = map.squares_within_cone(origin=map.center_of(sael), target=target_hero.position, distance=breath_range)
    else:
        target_area = []

    with combat_trace.simultaneous():
        if target_area:
            # 90-degree cone (squares_within_cone's default cos 45 threshold)
            combat_trace.record('aoe', source=sael, origin=sael.position, radius=breath_range,
                                toward=target_hero.position, half_angle=45, waves=3, physical=0, elemental=3)
        for hero in map.get_figures_by_type(FigureType.HERO, {TargetingContext.AOE_ABILITY_HITTABLE: True}):
            if hero.position in target_area:
                map.deal_damage(sael, hero, physical_damage=0, elemental_damage=3)
    if target_area:
        tail_lash(map, sael, target_hero)

def sael_ice_collapse_listener(map):
    markers = map.get_figures_by_name("Incoming Ice")
    if not markers:
        return  # markers were removed (e.g. by restart round), nothing to do
    with combat_trace.simultaneous():
        for marker in markers:
            combat_trace.record('aoe', source=marker, origin=marker.position, radius=1, physical=4, elemental=4)
            for hero in map.get_figures_by_type(FigureType.HERO, {TargetingContext.AOE_ABILITY_HITTABLE: True}):
                if hero.position is None:
                    continue  # killed by an earlier marker's impact this same collapse
                if hero.position == marker.position:
                    map.deal_damage(marker, hero, *ICE_COLLAPSE_DIRECT)
                elif map.distance_between(marker.position, hero.position) == 1:
                    map.deal_damage(marker, hero, *ICE_COLLAPSE_ADJACENT)

    for marker in markers:
        fallen_ice = Figure("ICEFALL", FigureType.OBSTACLE, cell_color="#B8860B", icon='collapse')
        map.add_figure(fallen_ice, marker.position, on_occupied='displace')
        map.remove_figure(marker)

def sael_ice_collapse(map, sael):
    sael_basic_action(map, sael)
    candidates = map.get_figures_by_type(FigureType.HERO, {TargetingContext.ENEMY_TARGETABLE: True})
    target_heroes = random.sample(candidates, min(map.encounter.tuning['ice_collapse_targets'], len(candidates)))  # fewer left: mark what's there
    for hero in target_heroes:
        incoming_ice = Figure("Incoming Ice", FigureType.MARKER, cell_color="#FFB6C1", attack_color=ICE, icon='ice_marker')
        map.add_figure(incoming_ice, hero.position, on_occupied='colocate')
    
    # Create a one-time listener that deregisters itself after running
    def one_time_collapse_listener():
        sael_ice_collapse_listener(map)
        map.events.deregister(GameEvent.BOSS_TURN_START, listener_id)
    
    listener_id = map.events.register(GameEvent.BOSS_TURN_START, one_time_collapse_listener)

# When Biting Cold is applied:

def sael_eye_of_the_storm(map, sael):
    sael_basic_action(map, sael)

    map.encounter.add_biting_cold(1)
    
    heroes = map.get_figures_by_type(FigureType.HERO, {TargetingContext.AOE_ABILITY_HITTABLE: True})
    heroes.sort(key=lambda h: map.distance_to_figure(h.position, sael), reverse=True)  # from furthest to closest
    with combat_trace.simultaneous():
        combat_trace.record('aoe', source=sael, origin=sael.position, radius=None, physical=0, elemental=4)
        for hero in heroes:
            # doesn't actually deal damage, just knocks back.
            dmg_dealt = map.deal_damage(sael, hero, physical_damage=0, elemental_damage=4, reduce_health=False)
            if dmg_dealt > 0 and hero in map.figures:  # Biting Cold may have killed them
                map.knock_back(hero, knockback_origin=map.nearest_square_of(sael, hero.position), knockback_distance=dmg_dealt)