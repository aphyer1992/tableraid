"""
Scripted players for the playtest harness.

None of these is meant to be a strong player. They're meant to be *consistent*
players, so that comparing parties / encounters / tuning values across a few
hundred seeded games says something about the fight rather than about luck.
Sa'el and Comorragh are the calibration points: run them first and read new
encounters relative to those numbers, not as absolute win rates.

  RandomAgent     - picks uniformly among legal actions (biased away from
                    ending the turn early). A floor, and a crash-finder.
  HeuristicAgent  - a generic greedy player with no encounter-specific
                    knowledge. Its `style` controls how freely it spends energy:
                      'balanced'   default
                      'aggressive' activates nearly everyone, dumps energy into damage
                      'turtle'     heals first, keeps DPS passive unless the activation
                                   is cheap, ranged heroes hang back (the "bring three
                                   healers and wear the boss down" plan)
"""

import random

from figure import FigureType
from game_conditions import Condition
from game_targeting import TargetingContext

TANKS = {'Warrior', 'Paladin'}

STYLES = {
    #   energy_value: what 1 energy must buy (expected damage/heal) before an ability is worth it
    #   max_activation_cost: the most energy it will pay to activate one more hero
    #   dps_max_cost: same, for a hero who'd only be attacking (turtle keeps DPS passive)
    #   heal_trigger: heal an ally once they're missing this much HP
    #   hang_back: extra distance ranged heroes keep from the boss
    'balanced':   dict(energy_value=0.5, max_activation_cost=3, dps_max_cost=3, heal_trigger=2, hang_back=0),
    'aggressive': dict(energy_value=0.2, max_activation_cost=5, dps_max_cost=5, heal_trigger=3, hang_back=0),
    'turtle':     dict(energy_value=1.0, max_activation_cost=3, dps_max_cost=1, heal_trigger=1, hang_back=2),
}


# ----------------------------------------------------------------------------
# Small helpers
# ----------------------------------------------------------------------------

def dist(a, b):
    """Movement-style distance with alternating 1/2 diagonals (the game's rule)."""
    dx, dy = abs(a.x - b.x), abs(a.y - b.y)
    return max(dx, dy) + min(dx, dy) // 2


def pass_chance(defense):
    """Chance one point of damage gets through: a d6 roll >= defense blocks it."""
    return min(max(defense - 1, 0), 6) / 6


def expected_damage(phys, elem, target):
    ev = phys * pass_chance(target.effective_physical_def) + elem * pass_chance(target.effective_elemental_def)
    shield = target.get_condition(Condition.SHIELDED) or 0
    return max(0.0, ev - shield * 0.5)  # shields soak; don't fully ignore them


def targetable(fig):
    return fig.targeting_parameters.get(TargetingContext.ENEMY_TARGETABLE, True)


class RandomAgent:
    name = 'random'

    def __init__(self, seed=None, end_turn_bias=0.15):
        self.rng = random.Random(seed)
        self.end_turn_bias = end_turn_bias

    def choose(self, game, actions):
        others = [a for a in actions if a.kind not in ('end_turn', 'cancel')]
        if others and self.rng.random() > self.end_turn_bias:
            return self.rng.choice(others)
        ends = [a for a in actions if a.kind == 'end_turn']
        return ends[0] if ends else self.rng.choice(actions)


class HeuristicAgent:
    def __init__(self, style='balanced', seed=None):
        if style not in STYLES:
            raise ValueError(f"Unknown style {style!r}; choose from {sorted(STYLES)}")
        self.style = style
        self.name = f'heuristic-{style}'
        self.p = STYLES[style]
        self.rng = random.Random(seed)
        self.current = None        # name of the hero whose activation we're working through
        self.intent = None         # what the next pending selection is for
        self.done_heroes = set()   # finished this round
        self.round_seen = None
        self.moved = set()

    # ------------------------------------------------------------------
    def choose(self, game, actions):
        by_key = {a.key: a for a in actions}
        kinds = {a.kind for a in actions}

        if game.phase == 'placement':
            return self._place(game, actions)
        if 'flee' in kinds:
            return self._best_cell(game, None, actions, flee=True)
        if game.pending is not None:
            return self._resolve_pending(game, actions)

        if self.round_seen != game.round:
            self.round_seen = game.round
            self.current, self.intent = None, None
            self.done_heroes, self.moved = set(), set()

        for _ in range(4):  # a hero finishing hands over to the next one
            if self.current is None:
                self.current = self._pick_next_activation(game, by_key)
                if self.current is None:
                    return by_key['end_turn']
                if f"activate:{self.current}" in by_key:
                    return by_key[f"activate:{self.current}"]
            step = self._hero_step(game, game.hero_by_name(self.current), by_key)
            if step is not None:
                return step
            self.done_heroes.add(self.current)
            self.current = None
        return by_key['end_turn']

    # ------------------------------------------------------------------
    # Placement
    # ------------------------------------------------------------------
    def _place(self, game, actions):
        hero = game.session.placement_queue[0]
        boss = (game.bosses() or game.enemies() or [None])[0]
        centre_x = boss.position.x if boss else game.map.width // 2
        melee = hero.archetype['attack_range'] <= 1
        best, best_score = None, None
        for a in actions:
            score = -abs(a.x - centre_x) * (1.0 if melee else 0.3)
            score += a.y * (1.0 if melee else -0.5)  # melee up front, others behind
            # spread out: keep away from already-placed heroes
            for h in game.living_heroes():
                if dist(h.figure.position, _xy(a)) <= 1:
                    score -= 2
            score += self.rng.random() * 0.1
            if best_score is None or score > best_score:
                best, best_score = a, score
        return best

    # ------------------------------------------------------------------
    # Activation choice
    # ------------------------------------------------------------------
    def _pick_next_activation(self, game, by_key):
        cost = game.map.heroes_activated
        if cost > self.p['max_activation_cost']:
            return None
        best, best_score = None, None
        for hero in game.living_heroes():
            if hero.activated or hero.name in self.done_heroes:
                continue
            if f"activate:{hero.name}" not in by_key:
                continue
            energy_after = hero.current_energy - cost
            heal = self._heal_value(game, hero, energy_after)
            value = self._activation_value(game, hero, energy_after)
            if value < 0.75:
                continue
            if heal <= 0 and cost > self.p['dps_max_cost']:
                continue
            # cheap slots are best spent on low-energy heroes; rich heroes can pay later
            score = value + 0.3 * (hero.max_energy - hero.current_energy)
            if best_score is None or score > best_score:
                best, best_score = hero.name, score
        return best

    def _energy_price(self, hero):
        """What one energy is worth to this hero right now. Energy at the cap is
        regen about to be wasted, so it's cheap."""
        price = self.p['energy_value']
        return price * (0.4 if hero.current_energy >= hero.max_energy else 1.0)

    def _move_plan(self, game, hero):
        """(best destination, score gain over staying put), cached per decision."""
        key = (hero.name, len(game.history))
        cache = getattr(self, '_plan_cache', {})
        if key not in cache:
            fig = hero.figure
            dests = hero.get_valid_move_destinations(fig.move)
            best = self._best_destination(game, hero, dests)
            gain = (self._position_score(game, hero, best, dests[best].get('hazard_damage', 0))
                    - self._position_score(game, hero, fig.position, 0) - 0.2) if best != fig.position else 0.0
            if len(cache) > 50:
                cache = {}
            cache[key] = (best, max(0.0, gain))
            self._plan_cache = cache
        return cache[key]

    def _activation_value(self, game, hero, energy_after):
        """Value of activating this hero now, judged on what _hero_step would
        actually do with them (heal, reposition, attack from the new square)."""
        name = hero.archetype['name']
        heal = self._heal_value(game, hero, energy_after)
        dest, gain = self._move_plan(game, hero)
        rng = hero.archetype['attack_range']
        best = 0.0
        for e in game.enemies():
            if targetable(e) and dist(dest, e.position) <= max(rng, 1):
                best = max(best, self._best_attack_ev(hero, e, energy_after))
        if heal > 0 and name == 'Priest':
            best *= 0.5
        return heal + min(gain, 4.0) + best

    def _heal_value(self, game, hero, energy):
        name = hero.archetype['name']
        if name not in ('Priest', 'Paladin') or energy < 1:
            return 0.0
        missing = [h.figure.max_health - h.figure.current_health for h in game.living_heroes()]
        worst = max(missing, default=0)
        if worst < self.p['heal_trigger']:
            return 0.0
        per = 3 if name == 'Priest' else 2
        return min(worst, per * (energy if name == 'Paladin' else 1)) * 1.3

    def _best_attack_ev(self, hero, target, energy):
        a = hero.archetype
        best = expected_damage(a['physical_dmg'], a['elemental_dmg'], target)
        for ab in hero.abilities:
            ev = _ability_damage_ev(ab.name, hero, target, energy)
            if ev is not None:
                best = max(best, ev - self._energy_price(hero) * ab.effective_cost())
        return best

    # ------------------------------------------------------------------
    # One step of an activated hero's turn. Returns an Action or None (done).
    # ------------------------------------------------------------------
    def _hero_step(self, game, hero, by_key):
        if not game.hero_alive(hero):
            return None
        name = hero.name
        arch = hero.archetype['name']
        fig = hero.figure
        e = hero.current_energy

        def cast(ability_name, energy=None, intent=None):
            for idx, ab in enumerate(hero.abilities):
                if ab.name == ability_name:
                    spend = energy if energy is not None else (ab.min_x() if ab.variable_cost else ab.effective_cost())
                    k = f"cast:{name}:{idx}:{spend}"
                    if k in by_key:
                        self.intent = intent
                        return by_key[k]
            return None

        # 0. Free utility
        if arch == 'Warrior' and self._adjacent_enemies(game, fig.position, bosses_only=True):
            a = cast('Taunt')
            if a:
                return a

        # 1. Healing (before moving: heals have range 5)
        heal_target = self._most_hurt(game, fig.position, 5)
        if heal_target is not None:
            missing = heal_target.max_health - heal_target.current_health
            if arch == 'Priest':
                hurt_near = [h for h in game.living_heroes()
                             if dist(h.figure.position, fig.position) <= 2
                             and h.figure.max_health - h.figure.current_health >= 2]
                if len(hurt_near) >= 3 and e >= 2:
                    a = cast('Healing Circle', energy=min(e, 3))
                    if a:
                        return a
                if missing >= self.p['heal_trigger']:
                    a = cast('Healing Word', intent=('friendly', heal_target.position))
                    if a:
                        return a
                    if missing >= 2 and not heal_target.get_condition(Condition.REGEN):
                        a = cast('Renew', intent=('friendly', heal_target.position))
                        if a:
                            return a
            elif arch == 'Paladin' and missing >= max(self.p['heal_trigger'], 3):
                x = max(1, min(e - (1 if self.style != 'aggressive' else 0), (missing + 1) // 2))
                a = cast('Healing Light', energy=x, intent=('friendly', heal_target.position))
                if a:
                    return a

        # 2. Move-cost attacks from where we stand, if standing still is fine here
        here_bad = self._position_danger(game, fig.position) > 0
        if hero.move_available and not here_bad:
            if arch == 'Ranger':
                tgt = self._best_target(game, hero, fig.position, 5, lambda t: expected_damage(5, 0, t))
                if tgt and e >= 1 and expected_damage(5, 0, tgt) > self._energy_price(hero) + 1:
                    a = cast('Power Shot', intent=('attack', tgt.position))
                    if a:
                        return a
            if arch == 'Rogue' and self._adjacent_enemies(game, fig.position):
                tgt = self._best_target(game, hero, fig.position, 1, lambda t: expected_damage(2, 0, t))
                if tgt:
                    a = cast('Dual Wield', intent=('attack', tgt.position))
                    if a:
                        return a
            if arch == 'Warrior' and self._adjacent_enemies(game, fig.position, bosses_only=True):
                a = cast('Bastion')
                if a and hero.attack_available:
                    return a

        # 3. Move
        if hero.move_available and name not in self.moved and f"move:{name}" in by_key:
            best, _ = self._move_plan(game, hero)
            self.moved.add(name)
            if best is not None and best != fig.position:
                self.intent = ('move', best)
                return by_key[f"move:{name}"]

        # 4. Main attack (attack-cost options)
        options = []
        if f"attack:{name}" in by_key:
            a = hero.archetype
            tgt = self._best_target(game, hero, fig.position, a['attack_range'],
                                    lambda t: expected_damage(a['physical_dmg'], a['elemental_dmg'], t))
            if tgt:
                options.append((expected_damage(a['physical_dmg'], a['elemental_dmg'], tgt),
                                by_key[f"attack:{name}"], ('attack', tgt.position)))
        for ab_name, rng, phys, elem, bonus in (('Smite', 1, 0, 5, 0), ('Fireball', 4, 0, 4, 1.5),
                                                ('Power Shot', 5, 5, 0, 0)):
            tgt = self._best_target(game, hero, fig.position, rng, lambda t: expected_damage(phys, elem, t))
            a = cast(ab_name, intent=('attack', tgt.position) if tgt else None) if tgt else None
            if a:
                ev = expected_damage(phys, elem, tgt) + bonus
                options.append((ev - self._energy_price(hero) * hero.abilities[a.ability_index].effective_cost(),
                                a, ('attack', tgt.position)))
        if options:
            options.sort(key=lambda o: o[0], reverse=True)
            ev, action, intent = options[0]
            if ev > 0:
                self.intent = intent
                return action

        # 5. Energy dumps that don't need the attack
        adj = self._adjacent_enemies(game, fig.position)
        if arch == 'Rogue' and adj and (fig.get_effect('combo_points') or 0) >= 2 and e >= 2:
            tgt = self._best_target(game, hero, fig.position, 1, lambda t: t.figure_type == FigureType.BOSS)
            ev = expected_damage(2 * fig.get_effect('combo_points'), 0, tgt) if tgt else 0
            if tgt and ev > 2 * self.p['energy_value']:
                a = cast('Eviscerate', intent=('attack', tgt.position))
                if a:
                    return a
        if arch == 'Mage':
            near = [x for x in game.enemies() if targetable(x) and dist(x.position, fig.position) <= 2]
            if near and e >= 1:
                per = sum(expected_damage(0, 1, t) for t in near)
                x = e if self.style == 'aggressive' else max(0, e - 2)
                if x >= 1 and per > self.p['energy_value']:
                    a = cast('Fire Nova', energy=x)
                    if a:
                        return a
        if arch == 'Warrior' and adj:
            x = e if self.style == 'aggressive' else max(0, e - 2)
            if x >= 1:
                tgt = self._best_target(game, hero, fig.position, 1, lambda t: expected_damage(x, 0, t))
                if tgt:
                    a = cast('Shield Bash', energy=x, intent=('attack', tgt.position))
                    if a:
                        return a
        if arch == 'Paladin' and adj and e >= (1 if self.style == 'aggressive' else 2):
            a = cast("Holy Shield")
            if a:
                return a
        if hero.move_available and self._enemies_within(game, fig.position, 2):
            a = cast("Storm's Eye")
            if a:
                return a
        return None

    # ------------------------------------------------------------------
    # Pending interactions
    # ------------------------------------------------------------------
    def _resolve_pending(self, game, actions):
        selects = [a for a in actions if a.kind == 'select']
        intent, self.intent = self.intent, None
        if intent:
            _, cell = intent
            for a in selects:
                if (a.x, a.y) == (cell.x, cell.y):
                    return a
        kind = game.pending['type']
        if kind == 'hero_move':
            hero = game.hero_by_name(game.pending['hero_name'])
            return self._best_cell(game, hero, actions)
        if kind == 'hero_attack':
            def score(a):
                figs = [f for f in game.map.cell_contents[a.y][a.x] if f.figure_type in (FigureType.BOSS, FigureType.MINION)]
                return max((5 - f.current_health + (3 if f.figure_type == FigureType.MINION else 0)) for f in figs) if figs else -99
            return max(selects, key=score) if selects else actions[-1]
        if kind == 'choose_friendly_target':
            def hurt(a):
                figs = [f for f in game.map.cell_contents[a.y][a.x] if f.figure_type == FigureType.HERO]
                return max((f.max_health - f.current_health) for f in figs) if figs else -1
            return max(selects, key=hurt) if selects else actions[-1]
        return selects[0] if selects else actions[-1]

    def _best_cell(self, game, hero, actions, flee=False):
        cells = [a for a in actions if a.kind in ('select', 'flee')]
        if not cells:
            return actions[-1]
        if hero is None:
            # flee: the hero to move is whoever the message names
            pi = game.pending or {}
            name = pi.get('hero_name') or ''
            msg = pi.get('message') or ''
            hero = next((h for h in game.living_heroes() if h.name == name or h.name in msg), None)
        if hero is None:
            return cells[0]
        return max(cells, key=lambda a: self._position_score(game, hero, _xy(a), 0))

    # ------------------------------------------------------------------
    # Position evaluation
    # ------------------------------------------------------------------
    def _best_destination(self, game, hero, dests):
        best, best_score = None, None
        for coords, info in dests.items():
            s = self._position_score(game, hero, coords, info.get('hazard_damage', 0))
            if coords == hero.figure.position:
                s += 0.2
            if best_score is None or s > best_score:
                best, best_score = coords, s
        return best

    def _position_score(self, game, hero, pos, hazard_damage):
        arch = hero.archetype['name']
        rng = hero.archetype['attack_range']
        fig = hero.figure
        score = -2.5 * hazard_damage - 3 * self._position_danger(game, pos)

        enemies = [e for e in game.enemies() if targetable(e)]
        bosses = [b for b in game.bosses()]
        if enemies:
            a = hero.archetype
            best = None
            for e in enemies:
                d = dist(pos, e.position)
                ev = expected_damage(a['physical_dmg'], a['elemental_dmg'], e) + (0.5 if e.figure_type == FigureType.BOSS else 0)
                if arch in ('Priest',):
                    ev *= 0.5
                val = ev if d <= rng else ev - 0.4 * (d - rng)
                best = val if best is None else max(best, val)
            score += best

        for b in bosses:
            d = dist(pos, b.position)
            threat = b.move + b.attack_range
            if arch in TANKS:
                if d <= 1:
                    score += 1.5
            elif rng <= 1:
                # melee DPS has to be adjacent too, but shouldn't be the boss's nearest target
                tank_d = [dist(h.figure.position, b.position) for h in game.living_heroes()
                          if h.archetype['name'] in TANKS]
                if tank_d and d < min(tank_d):
                    score -= 1.0
            else:
                if d <= threat:
                    score -= 1.0 + 0.3 * (threat - d)
                if d < threat + self.p['hang_back']:
                    score -= 0.4 * (threat + self.p['hang_back'] - d)
                # stay farther than the tanks so the boss picks them
                tank_d = [dist(h.figure.position, b.position) for h in game.living_heroes()
                          if h.archetype['name'] in TANKS]
                if tank_d and d <= min(tank_d):
                    score -= 1.5

        for h in game.living_heroes():
            if h is hero:
                continue
            d = dist(pos, h.figure.position)
            if d <= 1:
                score -= 0.5          # spread out vs. AoE
            if arch == 'Priest' and d <= 2:
                score += 0.3          # stay near the party for Healing Circle
        return score + self.rng.random() * 0.05

    def _position_danger(self, game, pos):
        """Generic danger read from what the board shows: encounter danger zones,
        incoming-impact markers, hazard tiles nearby."""
        zones, markers = self._board_cache(game)
        danger = float(zones.get((pos.x, pos.y), 0))
        for f, pos_f in markers:
            d = dist(pos, pos_f)
            n = f.name.lower()
            if 'incoming' in n or 'marker' in n:
                if d == 0:
                    danger += 3
                elif d <= 1:
                    danger += 1
            elif getattr(f, 'hazard_damage', 0) and d <= 1:
                danger += 0.3 if d == 1 else 0.6
        return danger

    def _board_cache(self, game):
        """Danger zones and markers, computed once per decision (highlights run BFS)."""
        key = (id(game), len(game.history))
        if getattr(self, '_cache_key', None) != key:
            zones = {}
            try:
                for hl in game.map.encounter.get_cell_highlights():
                    if hl.get('kind') == 'zone':
                        for c in hl['coords']:
                            zones[(c.x, c.y)] = zones.get((c.x, c.y), 0) + 1
            except Exception:
                pass
            markers = [(f, f.position) for f in game.map.figures
                       if f.figure_type == FigureType.MARKER and f.position is not None]
            self._cache_key, self._cache = key, (zones, markers)
        return self._cache

    # ------------------------------------------------------------------
    def _best_target(self, game, hero, pos, rng, value):
        targets = [t for t in hero.get_valid_attack_targets(rng)] if pos == hero.figure.position else []
        if not targets:
            return None

        def score(t):
            v = float(value(t))
            if t.figure_type == FigureType.MINION:
                v += 1.0
                if t.current_health <= 3:
                    v += 1.5
            return v
        return max(targets, key=score)

    def _adjacent_enemies(self, game, pos, bosses_only=False):
        kinds = (FigureType.BOSS,) if bosses_only else (FigureType.BOSS, FigureType.MINION)
        return [e for e in game.map.figures if e.figure_type in kinds and e.position is not None
                and max(abs(e.position.x - pos.x), abs(e.position.y - pos.y)) <= 1]

    def _enemies_within(self, game, pos, d):
        return [e for e in game.enemies() if dist(pos, e.position) <= d]

    def _most_hurt(self, game, pos, rng):
        best, best_missing = None, 0
        for h in game.living_heroes():
            f = h.figure
            if dist(f.position, pos) > rng:
                continue
            missing = f.max_health - f.current_health
            # weight by how close to death they are
            urgency = missing + (2 if f.current_health <= 2 else 0)
            if urgency > best_missing:
                best, best_missing = f, urgency
        return best


def _ability_damage_ev(name, hero, target, energy):
    table = {
        'Smite': (0, 5, 1), 'Fireball': (0, 4, 2), 'Power Shot': (5, 0, 1),  # (phys, elem, energy)
        'Dual Wield': (2, 0, 0),
    }
    if name in table:
        p, e, cost = table[name]
        if energy < cost:
            return None
        ev = expected_damage(p, e, target)
        if name == 'Fireball' and not target.get_condition(Condition.BURN):
            ev += 2.0  # Burning 5: ~1 elemental per turn for a while
        return ev
    if name == 'Shield Bash' and energy >= 1:
        return expected_damage(energy, 0, target)
    if name == 'Eviscerate' and energy >= 2:
        cp = hero.figure.get_effect('combo_points') or 0
        return expected_damage(2 * cp, 0, target) if cp else None
    return None


def _xy(action):
    from coords import Coords
    return Coords(action.x, action.y)


AGENTS = {
    'random': lambda seed=None: RandomAgent(seed),
    'balanced': lambda seed=None: HeuristicAgent('balanced', seed),
    'aggressive': lambda seed=None: HeuristicAgent('aggressive', seed),
    'turtle': lambda seed=None: HeuristicAgent('turtle', seed),
}
