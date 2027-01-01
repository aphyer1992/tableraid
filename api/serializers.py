"""
Serializers: convert game objects into JSON-safe dicts for the API response.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from figure import FigureType
from game_targeting import TargetingContext
from effects_display import EFFECTS_DISPLAY
from attack_colors import attack_color, heal_color, FIRE


def _sanitize_boss_display(items):
    """Strip non-serializable values (callables) from boss display card dicts."""
    result = []
    for item in items:
        result.append({k: v for k, v in item.items() if not callable(v)})
    return result


def serialize_pending_interaction(pending):
    """Serialize a controller.pending_interaction dict (strip non-JSON callback)."""
    if pending is None:
        return None
    result = {k: v for k, v in pending.items() if k != 'callback'}
    return result


def _stats(figure, game_map):
    """The numbers a player needs to judge a figure, as they stand right now."""
    stats = {
        'physical_def': figure.effective_physical_def,
        'elemental_def': figure.effective_elemental_def,
        'base_move': figure.base_move,
        # .move asks the map's listeners (Slowed, Stunned), so it needs the figure to be on it
        'move': figure.move if figure.map is not None else figure.base_move,
        'attack': game_map.encounter.get_figure_attack(figure),
        'targeting_priority': figure.targeting_parameters.get(TargetingContext.TARGETING_PRIORITY) or 0,
    }
    return stats


def serialize_figure_notes(game_map):
    """{figure id: [sentences]} for the figures the encounter has something to say about.
    Sent once per response, not with every animation step's board."""
    notes = {}
    for figure in game_map.figures:
        lines = game_map.encounter.get_figure_notes(figure)
        if lines:
            notes[str(figure.id)] = lines
    return notes


def serialize_figure(figure, game_map):
    """Serialize a Figure to a dict."""
    pos = game_map.get_figure_position(figure)
    effects = []
    for key, display in EFFECTS_DISPLAY.items():
        if display.get('is_condition'):
            value = figure.get_condition(key)
        else:
            value = figure.get_effect(key)
        if value is not None and value != 0 and value is not False:
            effects.append({
                'key': key,
                'name': display['name'],
                'description': display['description'],
                'icon': display['icon'],
                'position': display['position'],
                'color': display.get('color', '#000'),
                'quantity': value if display.get('show_quantity') else None,
            })

    fights = figure.figure_type in (FigureType.HERO, FigureType.BOSS, FigureType.MINION)
    return {
        'id': getattr(figure, 'id', None),
        'name': figure.name,
        'type': figure.figure_type.value,
        'stats': _stats(figure, game_map) if fights else None,
        # Only things that fight get a health bar: markers, gates, drops, terrain
        # have a nominal 1 HP that nothing can damage.
        'show_health': fights,
        'hazard_damage': figure.hazard_damage,
        'position': {'x': pos.x, 'y': pos.y} if pos else None,
        'size': figure.size,  # a big figure is listed in each square it covers; position is the bottom-left one
        'current_health': figure.current_health,
        'max_health': figure.max_health,
        'conditions': dict(figure.conditions),
        'active_effects': dict(figure.active_effects),
        'cell_color': figure.cell_color,
        'icon': figure.icon,
        'fixed_representation': figure.fixed_representation,
        'rendering_priority': figure.targeting_parameters.get(TargetingContext.RENDERING_PRIORITY, 0),
        'effects_display': effects,
        # Which player's hero this is, in a two-player fight
        'team': figure.hero.team if figure.figure_type == FigureType.HERO else None,
        'archetype': figure.hero.archetype['name'] if figure.figure_type == FigureType.HERO else None,
    }


def serialize_ability(ability):
    """Serialize an Ability to a dict."""
    return {
        'name': ability.name,
        'description': ability.description,
        'energy_cost': ability.base_cost(),
        'effective_cost': ability.effective_cost(),
        'variable_cost': ability.variable_cost,
        'min_x': ability.min_x() if ability.variable_cost else None,
        'max_x': ability.max_x() if ability.variable_cost else None,
        'move_cost': ability.move_cost,
        'attack_cost': ability.attack_cost,
        'passive': ability.passive,
        'usable_off_turn': ability.usable_off_turn,
        'used': ability.used or ability.per_fight_used,
        'is_castable': ability.is_castable(),
        'cast_blocker': ability.cast_blocker(),
        'hotkey': ability.hotkey,
    }


def serialize_hero(hero, game_map):
    """Serialize a Hero (and its underlying Figure) to a dict."""
    fig = hero.figure
    pos = game_map.get_figure_position(fig) if fig.map else None
    return {
        'name': hero.name,
        'team': hero.team,
        'is_dead': fig.current_health <= 0,
        'current_energy': hero.current_energy,
        'max_energy': hero.max_energy,
        'activated': hero.activated,
        'can_activate': hero.can_activate,
        'move_available': hero.move_available,
        'attack_available': hero.attack_available,
        'activation_cost': hero.activation_cost(),  # cost to activate next (after item discounts)
        'current_health': fig.current_health,
        'max_health': fig.max_health,
        'physical_def': fig.effective_physical_def,
        'elemental_def': fig.effective_elemental_def,
        'stats': _stats(fig, game_map),
        'archetype': hero.archetype['name'],
        'owner': hero.owner.name if hero.is_pet else None,
        'activation_blocker': hero.activation_blocker(),
        'items': [item.to_dict() for item in hero.items],
        'conditions': dict(fig.conditions),
        'active_effects': {k: v for k, v in fig.active_effects.items()
                           if not k.startswith('_')},
        'position': {'x': pos.x, 'y': pos.y} if pos else None,
        'abilities': [serialize_ability(a) for a in hero.abilities],
    }


def serialize_map(game_map, heroes):
    """Serialize the full map state."""
    cells = []
    for y in range(game_map.height):
        row = []
        for x in range(game_map.width):
            contents = game_map.cell_contents[y][x]
            figures_in_cell = [serialize_figure(f, game_map) for f in contents]
            row.append({
                'x': x, 'y': y,
                'figures': figures_in_cell,
            })
        cells.append(row)

    # Cell highlights: terrain coloring, hazard danger zones, preview icons -
    # whatever the encounter wants to draw on the board, recomputed every turn.
    cell_highlights = [
        {**{k: v for k, v in highlight.items() if k != 'coords'},
         'coords': [{'x': c.x, 'y': c.y} for c in highlight['coords']]}
        for highlight in game_map.encounter.get_cell_highlights()
    ]

    return {
        'width': game_map.width,
        'height': game_map.height,
        'cells': cells,
        'current_round': game_map.current_round,
        'heroes_activated': game_map.heroes_activated,
        'cell_highlights': cell_highlights,
        'view_window': game_map.encounter.get_view_window(),
    }


def serialize_session(session):
    """Full game state snapshot for the frontend."""
    if session.map is None:
        return {
            'phase': session.phase,
            'map': None,
            'heroes': [],
            'boss_display': [],
            'pending_interaction': None,
            'placement_zone': [],
            'placement_next_hero': None,
            'log': session.log_messages[-20:],
        }

    placement_next = (
        session.placement_queue[0].name if session.placement_queue else None
    )

    return {
        'phase': session.phase,
        'encounter': {'id': session.encounter_id, 'mode': session.mode},
        'map': serialize_map(session.map, session.heroes),
        'heroes': [serialize_hero(h, session.map) for h in session.heroes],
        'figure_notes': serialize_figure_notes(session.map),
        'boss_display': _sanitize_boss_display(session.map.encounter.get_boss_display_info()),
        'pending_interaction': serialize_pending_interaction(
            session.controller.pending_interaction if session.controller else None
        ),
        'placement_zone': [{'x': c.x, 'y': c.y} for c in session.placement_zone],
        'placement_next_hero': placement_next,
        'undo_available': len(session.undo_stack) > 1 or session.placement_to_undo() is not None,
        'fight_result': session.fight_result(),
        'meter': session.map.combat_meter.serialize() if getattr(session.map, 'combat_meter', None) else None,
        'log': session.log_messages[-20:],
    }

# ---------------------------------------------------------------------------
# Animation steps (see combat_trace.py)
# ---------------------------------------------------------------------------

def _xy(coords):
    return {'x': coords.x, 'y': coords.y} if coords is not None else None


def _figure_ref(figure, game_map):
    if figure is None or not hasattr(figure, 'figure_type'):
        return None
    pos = game_map.center_of(figure) if figure in game_map.positions else None  # where effects are drawn
    return {'id': getattr(figure, 'id', None), 'name': figure.name, 'type': figure.figure_type.value,
            'position': _xy(pos)}


def serialize_trace_step(kind, data, session):
    """Turn one combat_trace record into a JSON animation step for the frontend.

    Each step carries the board (and hero panel) as it stands right after the
    recorded moment, so the client can animate from the previous step's board
    into this one and never needs to re-implement any game logic."""
    game_map = session.map
    step = {'kind': kind}
    if 'figure' in data:
        step['figure'] = _figure_ref(data['figure'], game_map)
    if kind == 'attack':
        step['source'] = _figure_ref(data['source'], game_map)
        step['target'] = _figure_ref(data['target'], game_map)
        step['physical'] = data.get('physical', 0)
        step['elemental'] = data.get('elemental', 0)
        step['color'] = attack_color(data['source'], step['physical'], step['elemental'], data.get('color'))
    elif kind == 'aoe':
        step['source'] = _figure_ref(data['source'], game_map)
        step['origin'] = _xy(data['origin'])
        step['radius'] = data.get('radius')  # None = whole board
        if (data['source'] in game_map.positions and data['source'].size > 1  # from all of it, not one corner
                and data['origin'] == data['source'].position):  # but not a burst it sets off elsewhere
            step['origin'] = step['source']['position']
            if step['radius'] is not None:
                step['radius'] += (data['source'].size - 1) / 2
        if data.get('toward') is not None:  # a cone: drawn as an arc of the ring
            step['toward'] = _xy(data['toward'])
            step['half_angle'] = data.get('half_angle', 45)
        if data.get('waves', 1) > 1:
            step['waves'] = data['waves']
        step['color'] = (heal_color(data.get('color')) if data.get('heal') else
                         attack_color(data['source'], data.get('physical', 0), data.get('elemental', 0), data.get('color')))
    elif kind == 'flyover':  # a big off-board flyer crossing the board (Vari'el's Deep Breath)
        for key in ('image', 'label', 'left', 'width', 'side', 'rows'):
            step[key] = data.get(key)
        step['columns'] = [{'x': x, 'damage': d} for x, d in sorted(data.get('columns', {}).items())]
        step['color'] = data.get('color') or FIRE
    elif kind == 'line':
        step['source'] = _figure_ref(data['source'], game_map)
        step['to'] = _xy(data['to'])
        step['color'] = attack_color(data['source'], data.get('physical', 0), data.get('elemental', 0), data.get('color'))
    elif kind == 'defense':
        step['rolls'] = list(data['rolls'])
    elif kind in ('hp', 'heal'):
        step['amount'] = data['amount']
        if kind == 'heal':
            step['color'] = heal_color(data.get('color'))
            src = data.get('source')
            if src is not None and src is not data.get('figure') and hasattr(src, 'figure_type'):
                step['source'] = _figure_ref(src, game_map)  # drawn as a line from healer to target
    elif kind == 'move':
        step['path'] = [_xy(c) for c in data['path']]
    elif kind == 'banner':
        step['text'] = data['text']
    if data.get('drawn_from') is not None and step.get('source'):
        step['source']['position'] = _xy(data['drawn_from'])  # a jump starts at the first target
    step['map'] = serialize_map(game_map, session.heroes)
    step['heroes'] = [serialize_hero(h, game_map) for h in session.heroes]
    return step


class TraceStepRecorder:
    """combat_trace listener that collects serialized animation steps for one
    action. Consecutive single-square moves of the same figure (enemy AI moves
    one square at a time) are merged into one step with the full path, so the
    frontend shows one continuous slide. Records inside a
    combat_trace.simultaneous() block become one {'kind': 'group', 'steps': [...]}
    step, which the frontend plays as a single beat."""

    def __init__(self, session):
        self.session = session
        self.steps = []
        self._group_depth = 0
        self._group = None

    @staticmethod
    def _append(steps, step):
        prev = steps[-1] if steps else None
        if (step['kind'] == 'move' and prev is not None and prev['kind'] == 'move'
                and prev['figure'] and step['figure']
                and prev['figure']['id'] == step['figure']['id']
                and prev['path'][-1] == step['path'][0]):
            prev['path'].extend(step['path'][1:])
            prev['figure'] = step['figure']
            prev['map'] = step['map']
            prev['heroes'] = step['heroes']
            return
        steps.append(step)

    def __call__(self, kind, data):
        if kind == 'group_start':
            self._group_depth += 1
            if self._group_depth == 1:
                self._group = []
            return
        if kind == 'group_end':
            self._group_depth = max(0, self._group_depth - 1)
            if self._group_depth == 0 and self._group is not None:
                group, self._group = self._group, None
                if len(group) == 1:
                    self._append(self.steps, group[0])
                elif group:
                    # The board once the whole group is over (e.g. after a hero
                    # killed by the group's last hit is removed).
                    game_map = self.session.map
                    self.steps.append({'kind': 'group', 'steps': group,
                                       'map': serialize_map(game_map, self.session.heroes),
                                       'heroes': [serialize_hero(h, game_map) for h in self.session.heroes]})
            return
        step = serialize_trace_step(kind, data, self.session)
        self._append(self._group if self._group_depth else self.steps, step)
