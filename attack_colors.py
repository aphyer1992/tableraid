"""
Animation colours for attacks, AOE rings and heals in the web frontend.

The colours themselves live with the things that use them:
  * a Figure's `attack_color` (set where the figure is created, or in a hero
    archetype's 'attack_color'): a CSS colour, or {'physical': ..., 'elemental': ...}
    to colour by damage type. Used for its basic attacks and anything it does
    without a more specific colour.
  * an Ability's `color` (e.g. Healing Word is green, Storm's Eye is blue): wins
    over the hero's own colour for everything that ability does, including the
    hits/heals resolved after the player picks a target.
  * a boss card's 'color' key, for everything that card does.
Effects run inside `combat_trace.color(...)` to apply an ability's/card's colour.

This module is just the shared palette and the fallback rules.
"""

METALLIC = '#c3cad3'   # steel grey: default for physical
FIRE = '#ff3b2f'       # red
HOLY = '#ffc83d'       # gold
ICE = '#4da6ff'        # blue
HEAL = '#4dff88'       # green: default for heals
ARCANE = '#c77dff'     # purple: default for elemental
LIGHTNING = '#7fdbff'  # pale electric blue: Shaman
SHADOW = '#7b2cbf'     # deep violet: Warlock
BLIGHT = '#5b6b1f'     # murky olive green: Aveliss's elemental (deliberately not HEAL's bright green)

DEFAULT = {'physical': METALLIC, 'elemental': ARCANE}


def attack_color(source, physical=0, elemental=0, override=None):
    """Colour for an attack/AOE by `source`. `override` is the colour of the ability or
    card in effect (combat_trace.current_color()), which wins when set."""
    kind = 'elemental' if elemental else 'physical'
    for spec in (override, getattr(source, 'attack_color', None)):
        if isinstance(spec, str):
            return spec
        if isinstance(spec, dict) and spec.get(kind):
            return spec[kind]
    return DEFAULT[kind]


def heal_color(override=None):
    return override if isinstance(override, str) else HEAL
