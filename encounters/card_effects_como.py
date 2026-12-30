import combat_trace
from figure import Figure, FigureType
from game_targeting import TargetingContext
from game_events import GameEvent
from game_conditions import Condition
from encounters.enemy_ai import choose_target_hero, make_enemy_move
import random

HELLFIRE_THRESHOLD = 3  # Elemental damage in one hit that sets off Hellfire
HELLFIRE_BURN = 3

def como_hellfire_listener(figure, damage_dealt, **kwargs):
    """Hellfire passive: a hero hit by 3+ Elemental damage in one go suffers Burning 3.
    It counts the damage dealt, before defense rolls and Shielded: a big hit (a meteor,
    Flames of the Pit next to 3 lava, an Inferno attack) burns even if every die is blocked.

    Heroic: any Hellfire proc that leaves a hero on 6+ Burning makes them explode
    (8 Burning -> 11 explodes too). This fires mid-hit
    (DAMAGE_TAKEN comes before the health loss), so it only marks the hero; the
    encounter sets the explosion off once the attack is over
    (EncounterComo.resolve_hellfire_explosions)."""
    encounter = figure.map.encounter
    if getattr(encounter, 'hellfire_suppressed', False):
        return  # Hellfire explosions don't proc Hellfire
    if figure.figure_type == FigureType.HERO and damage_dealt['elemental'] >= HELLFIRE_THRESHOLD:
        figure.add_condition(Condition.BURN, HELLFIRE_BURN, incremental=True)
        print(f"{figure.name} suffers Burning 3 from Hellfire!")
        threshold = getattr(encounter, 'tuning', {}).get('hellfire_explosion_burning')
        if threshold and (figure.get_condition(Condition.BURN) or 0) >= threshold:
            figure.add_effect('hellfire_explosion_pending', True, overwrite=True)
            print(f"{figure.name} is about to explode!")

def como_basic_action(map, como, encounter=None):
    """Comorragh's basic action - changes based on current form"""
    if encounter and encounter.current_form == 'champion':
        como_form_champion_attack(map, como)
    elif encounter and encounter.current_form == 'inferno':
        como_form_inferno_attack(map, como)
    else:
        # Default form - standard basic action
        from encounters.enemy_ai import basic_action
        basic_action(map, como)

# (Physical, Elemental) damage a meteor deals to a hero 0, 1 and 2 squares from its impact.
METEOR_DAMAGE_BY_RANGE = ((3, 3), (0, 2), (0, 1))
METEOR_TEXT = ("A meteor deals 3 Physical and 3 Elemental damage to a hero on its square, 2 Elemental to heroes "
               "1 square away and 1 Elemental to heroes 2 squares away, then leaves lava.")


def como_meteor_falls_listener(map, encounter):
    """Handle meteor impacts when they fall"""
    markers = map.get_figures_by_name("Incoming Meteor")
    
    # If no markers exist, another listener already processed them
    if not markers:
        return
    
    with combat_trace.simultaneous():
        for marker in markers:
            combat_trace.record('aoe', source=marker, origin=marker.position, radius=len(METEOR_DAMAGE_BY_RANGE) - 1,
                                physical=METEOR_DAMAGE_BY_RANGE[0][0], elemental=METEOR_DAMAGE_BY_RANGE[0][1])
            for hero in map.get_figures_by_type(FigureType.HERO, {TargetingContext.AOE_ABILITY_HITTABLE: True}):
                if hero.position is None:
                    continue  # killed by an earlier meteor's impact this same turn
                distance = map.distance_between(marker.position, hero.position)
                if distance < len(METEOR_DAMAGE_BY_RANGE):
                    physical, elemental = METEOR_DAMAGE_BY_RANGE[distance]
                    map.deal_damage(marker, hero, physical_damage=physical, elemental_damage=elemental)

    for marker in markers:
        lava_tile = Figure("LAVA", FigureType.MARKER, cell_color="#ff4500", hazard_damage=1, icon='lava')
        map.add_figure(lava_tile, marker.position, on_occupied='colocate')

        # Spawn Doomguard if Call of the Legion was used
        if encounter.spawn_doomguard_on_meteor:
            doomguard = Figure("Doomguard", FigureType.MINION,
                             health=encounter.tuning['doomguard_health'], physical_def=4, elemental_def=4,
                             move=1, physical_dmg=2, elemental_dmg=0, attack_range=1, icon='doomguard')
            map.add_figure(doomguard, marker.position, on_occupied='colocate')
            print(f"A Doomguard spawns at {marker.position}!")
            encounter.spawn_doomguard_on_meteor = False  # Reset flag after spawning
        
        map.remove_figure(marker)

def como_aim_meteor(map, encounter):
    """Aim a meteor at one random targetable hero"""
    target_heroes = map.get_figures_by_type(FigureType.HERO, {TargetingContext.ENEMY_TARGETABLE: True})
    if not target_heroes:
        return
    
    # Filter out heroes who already have a meteor aimed at them
    heroes_without_meteors = []
    for hero in target_heroes:
        figures_at_position = map.get_square_contents(hero.position)
        has_meteor = any(fig.is_called("Incoming Meteor") for fig in figures_at_position)
        if not has_meteor:
            heroes_without_meteors.append(hero)
    
    # Choose from heroes without meteors if possible, otherwise any hero
    if heroes_without_meteors:
        hero = random.choice(heroes_without_meteors)
    else:
        hero = random.choice(target_heroes)
    
    incoming_meteor = Figure("Incoming Meteor", FigureType.MARKER, cell_color="#FFD700", icon='meteor_marker')
    map.add_figure(incoming_meteor, hero.position, on_occupied='colocate')

# Basic Cards

def como_call(map):
    """Call of the Legion - Next meteor spawns a Doomguard"""
    como = map.get_figures_by_type(FigureType.BOSS)[0]
    como_basic_action(map, como, map.encounter)
    
    # Set flag so next meteor spawns a Doomguard
    map.encounter.spawn_doomguard_on_meteor = True
    print("Call of the Legion: The next meteor will spawn a Doomguard!")

def como_flames_of_the_pit(map):
    """Flames of the Pit - Heroes take 1 elemental damage per nearby lava tile"""
    como = map.get_figures_by_type(FigureType.BOSS)[0]
    como_basic_action(map, como, map.encounter)
    
    lava_tiles = map.get_figures_by_name("LAVA")
    heroes = map.get_figures_by_type(FigureType.HERO, {TargetingContext.AOE_ABILITY_HITTABLE: True})
    
    # Every lava tile erupts at once: one burst (radius 1) per tile, all in one beat.
    with combat_trace.simultaneous():
        for lava in lava_tiles:
            combat_trace.record('aoe', source=como, origin=lava.position, radius=1,
                                physical=0, elemental=1)
        for hero in heroes:
            if hero.position is None:
                continue
            damage_count = 0
            for lava in lava_tiles:
                if map.distance_between(hero.position, lava.position) <= 1:
                    damage_count += 1
            
            if damage_count > 0:
                map.deal_damage(como, hero, physical_damage=0, elemental_damage=damage_count)

# Special Cards

def como_meteor_shower(map):
    """Meteor Shower - Summon 2 additional meteors this turn"""
    como = map.get_figures_by_type(FigureType.BOSS)[0]
    como_basic_action(map, como, map.encounter)
    
    # Aim 2 extra meteors (in addition to the one aimed at end of turn)
    for _ in range(2):
        como_aim_meteor(map, map.encounter)

VISAGE_FLEE_DISTANCE = 3

def como_visage(map):
    """Visage of Terror - All heroes must move 3 spaces away from Comorragh; a hero
    unable to move the full distance loses 1 health per unspent move.

    Heroes flee one at a time, furthest from Comorragh first, each choosing their
    destination through the controller's pending-choice flow (map.ui.request_choice).
    Each hero's options are worked out when it's their turn to flee, so squares
    vacated/taken by earlier fleers are accounted for. The turn's meteor is aimed
    only after everyone has fled (see EncounterComo.perform_boss_turn)."""
    como = map.get_figures_by_type(FigureType.BOSS)[0]
    como_basic_action(map, como, map.encounter)

    heroes = map.get_figures_by_type(FigureType.HERO, {TargetingContext.ENEMY_TARGETABLE: True})
    heroes.sort(key=lambda h: map.distance_between(h.position, como.position), reverse=True)

    map.encounter.visage_flee_queue = list(heroes)
    como_visage_process_next_flee(map)

def _visage_flee_options(map, hero, como):
    """Return (destinations, unspent_moves) for a fleeing hero: the squares that get
    them as far as possible (up to 3 spaces) from where they stand, moving away from
    Comorragh, with path info.

    A flee may spend at most 3 move (less if the hero's own move is lower), so there is
    no detouring round lava: routes are found within that budget, least lava first.
    How far a square is counts as its distance on an empty board (diagonals 1, 2, 1...),
    not the move spent reaching it, so a 2-away square reached by a 3-move detour is
    still only a 2-space flee."""
    budget = min(hero.move, VISAGE_FLEE_DISTANCE)
    flee_info = map.move_away_squares(hero, como, max_distance=budget) or {}
    start = hero.position
    distance = {c: map.distance_between(start, c) for c in flee_info}
    reachable = {c: info for c, info in flee_info.items() if 0 < distance[c] and info['move_cost'] <= budget}
    if not reachable:
        return {}, VISAGE_FLEE_DISTANCE
    best = max(distance[c] for c in reachable)
    destinations = {c: info for c, info in reachable.items() if distance[c] == best}
    return destinations, int(VISAGE_FLEE_DISTANCE - best)

def _visage_finish(map):
    encounter = map.encounter
    encounter.visage_flee_queue = None
    if getattr(encounter, 'visage_meteor_deferred', False):
        encounter.visage_meteor_deferred = False
        encounter.aim_meteors()  # now that everyone has fled, aim at their new squares

def como_visage_process_next_flee(map):
    """Prompt the next hero in the Visage of Terror flee queue (or finish up)."""
    encounter = map.encounter
    queue = getattr(encounter, 'visage_flee_queue', None)
    bosses = map.get_figures_by_type(FigureType.BOSS)
    while queue:
        hero_figure = queue.pop(0)
        if hero_figure.position is None or not bosses:
            continue  # died since the card resolved (or the boss did)
        como = bosses[0]
        destinations, unspent = _visage_flee_options(map, hero_figure, como)

        if not destinations:
            print(f"{hero_figure.name} cannot flee and loses {unspent} health!")
            hero_figure.lose_health(unspent, source=como)
            continue

        def flee_callback(coords, hero_figure=hero_figure, destinations=destinations, unspent=unspent, como=como):
            if coords != hero_figure.position:
                map.move_figure(hero_figure, coords, path=destinations[coords].get('path'))
            if unspent > 0 and hero_figure.position is not None:
                print(f"{hero_figure.name} could only flee {VISAGE_FLEE_DISTANCE - unspent} spaces and loses {unspent} health!")
                hero_figure.lose_health(unspent, source=como)
            como_visage_process_next_flee(map)

        controller = getattr(map, 'ui', None)
        if controller is None or not hasattr(controller, 'request_choice'):
            # Headless (no controller): pick a destination automatically.
            flee_callback(random.choice(list(destinations)))
            return
        hero_name = hero_figure.hero.name if getattr(hero_figure, 'hero', None) else hero_figure.name
        message = f"Visage of Terror: {hero_name} must flee from Comorragh"
        if unspent:
            message += f" (can only manage {VISAGE_FLEE_DISTANCE - unspent} of 3 spaces: will lose {unspent} health)"
        controller.request_choice(
            'visage_flee', list(destinations), flee_callback,
            message=message, hero_name=hero_name, cancellable=False,
            move_paths={c: info for c, info in destinations.items()},
        )
        return  # resumes from flee_callback once the player picks a square

    _visage_finish(map)

def como_rite(map):
    """Rite of Flame - Move to furthest lava, gain shields, heal while shielded"""
    como = map.get_figures_by_type(FigureType.BOSS)[0]
    como_basic_action(map, como, map.encounter)
    
    # Find lava tile furthest from any hero
    lava_tiles = map.get_figures_by_name("LAVA")
    heroes = map.get_figures_by_type(FigureType.HERO)
    
    if lava_tiles and heroes:
        best_lava = None
        max_min_distance = -1
        
        for lava in lava_tiles:
            # Find minimum distance from this lava to any hero
            min_distance = min(map.distance_between(lava.position, hero.position) for hero in heroes)
            if min_distance > max_min_distance:
                max_min_distance = min_distance
                best_lava = lava
        
        if best_lava:
            map.move_figure(como, best_lava.position)
    
    # Gain shield counters (10, 15 on heroic)
    como.add_condition(Condition.SHIELDED, map.encounter.tuning['rite_shield'], incremental=True)
    
    # Set up healing listener
    listener_id = None  # placeholder
    
    def rite_heal_listener():
        shield_count = como.get_condition(Condition.SHIELDED)
        if shield_count:
            heal_amount = shield_count // 2
            if heal_amount > 0:
                como.heal(heal_amount, source=como)
        else:
            # No more shields, deregister
            map.events.deregister(GameEvent.BOSS_TURN_START, listener_id)
    
    listener_id = map.events.register(GameEvent.BOSS_TURN_START, rite_heal_listener)

# Form abilities - these switch forms and apply defense changes

def como_form_champion(map):
    """Enter Form of the Champion - Changes basic attack to line attack"""
    como = map.get_figures_by_type(FigureType.BOSS)[0]
    encounter = map.encounter
    
    # Remove old form bonuses if any
    # (Inferno raised physical_def and lowered elemental_def by 1, so undo that.
    # Getting this sign wrong made each Inferno -> Champion swap drift his
    # defenses further, ending at 7 Physical / 1 Elemental.)
    if encounter.current_form == 'inferno':
        como.physical_def -= 1  # Remove inferno penalty
        como.elemental_def += 1  # Remove inferno bonus
    
    # Apply champion bonuses
    encounter.current_form = 'champion'
    como.physical_def -= 1  # +1 becomes lower threshold
    como.elemental_def += 1  # -1 becomes higher threshold
    print(f"Comorragh enters Form of the Champion! Physical Def: {como.physical_def}, Elemental Def: {como.elemental_def}")

def como_form_champion_attack(map, como):
    """Attack while in Form of the Champion - 5 physical damage in a line"""
    target_hero = choose_target_hero(map, como)
    if not target_hero:
        return
    
    make_enemy_move(map, enemy=como, player=target_hero)
    
    if map.distance_between(como.position, target_hero.position) <= como.attack_range:
        # Deal damage to primary target. Grab its square first: if this kills it,
        # target_hero.position becomes None but the line behind it still gets hit.
        target_pos = target_hero.position
        
        # Hit targets in a straight line behind the primary target, out to
        # Range 3 of Comorragh (the card text). A very tight cone (cos ~5.7°)
        # keeps it to the squares on that line.
        target_area = map.squares_within_cone(
            origin=como.position,
            target=target_pos,
            distance=3,
            angle_threshold=0.995
        )
        
        # Animated as one attack streak from Comorragh to the far end of the line.
        line_end = max(target_area | {target_pos},
                       key=lambda sq: (map.distance_between(como.position, sq),
                                       -abs((sq.x - como.position.x) * (target_pos.y - como.position.y)
                                            - (sq.y - como.position.y) * (target_pos.x - como.position.x))))
        
        damage = map.encounter.tuning['champion_physical']
        with combat_trace.simultaneous():
            combat_trace.record('line', source=como, to=line_end, physical=damage, elemental=0)
            map.deal_damage(como, target_hero, physical_damage=damage, elemental_damage=0)
            for hero in map.get_figures_by_type(FigureType.HERO, {TargetingContext.AOE_ABILITY_HITTABLE: True}):
                if hero != target_hero and hero.position in target_area:
                    map.deal_damage(como, hero, physical_damage=damage, elemental_damage=0)

def como_form_inferno(map):
    """Enter Form of the Inferno - Changes basic attack to AOE attack"""
    como = map.get_figures_by_type(FigureType.BOSS)[0]
    encounter = map.encounter
    
    # Remove old form bonuses if any
    if encounter.current_form == 'champion':
        como.physical_def += 1  # Remove champion bonus
        como.elemental_def -= 1  # Remove champion penalty
    
    # Apply inferno bonuses
    encounter.current_form = 'inferno'
    como.physical_def += 1  # -1 becomes higher threshold
    como.elemental_def -= 1  # +1 becomes lower threshold
    print(f"Comorragh enters Form of the Inferno! Physical Def: {como.physical_def}, Elemental Def: {como.elemental_def}")

def como_form_inferno_attack(map, como):
    """Attack while in Form of the Inferno - 2/2 damage plus AOE splash"""
    target_hero = choose_target_hero(map, como)
    if not target_hero:
        return
    
    make_enemy_move(map, enemy=como, player=target_hero)
    
    if map.distance_between(como.position, target_hero.position) <= como.attack_range:
        # Deal damage to primary target (grab its square first in case this kills it)
        target_pos = target_hero.position
        tuning = map.encounter.tuning
        map.deal_damage(como, target_hero, physical_damage=tuning['inferno_physical'],
                        elemental_damage=tuning['inferno_elemental'])
        
        # Deal 1 elemental to other heroes within range 1 of target (excluding primary target)
        nearby_heroes = map.get_figures_within_distance(target_pos, 1)
        with combat_trace.simultaneous():
            # Splash drawn as a burst centred on the primary target, after its own hit.
            combat_trace.record('aoe', source=como, origin=target_pos, radius=1,
                                physical=0, elemental=1)
            for hero in nearby_heroes:
                if hero.figure_type == FigureType.HERO and hero != target_hero:
                    map.deal_damage(como, hero, physical_damage=0, elemental_damage=1)

def como_form_swap(map):
    """Swap Forms between Champion and Inferno"""
    encounter = map.encounter
    
    if encounter.current_form == 'champion':
        como_form_inferno(map)
    else:
        como_form_champion(map)