"""
Colours of attack animations in the web frontend (attack streaks and AOE rings).

Look-up order for an attacker: its hero archetype name (so 'Mage 2' uses 'Mage'),
then its figure name, then DEFAULT. Each entry maps a damage type to a CSS colour;
an attack with any elemental damage uses the 'elemental' colour, a purely
physical one the 'physical' colour. A missing key falls back to DEFAULT.
Edit freely: it's display only.
"""

METALLIC = '#c3cad3'   # steel grey
FIRE = '#ff3b2f'       # red
HOLY = '#ffc83d'       # gold
ICE = '#4da6ff'        # blue
ARCANE = '#c77dff'     # purple, the fallback for elemental

DEFAULT = {'physical': METALLIC, 'elemental': ARCANE}

ATTACK_COLORS = {
    # Heroes (physical attacks use DEFAULT's metallic grey)
    'Mage': {'physical': FIRE, 'elemental': FIRE},
    'Priest': {'elemental': HOLY},
    'Paladin': {'elemental': HOLY},

    # Sa'el and her adds / hazards
    "Sa'el, Frozen Queen": {'physical': METALLIC, 'elemental': ICE},
    'Frost Elemental': {'physical': ICE, 'elemental': ICE},
    'Frost Tomb': {'physical': ICE, 'elemental': ICE},
    'Blizzard': {'physical': ICE, 'elemental': ICE},
    'Incoming Ice': {'physical': ICE, 'elemental': ICE},
}


def attack_color(source, physical=0, elemental=0):
    key = None
    hero = getattr(source, 'hero', None)
    if hero is not None and getattr(hero, 'archetype', None):
        key = hero.archetype.get('name')
    entry = ATTACK_COLORS.get(key) or ATTACK_COLORS.get(getattr(source, 'name', None)) or {}
    kind = 'elemental' if elemental else 'physical'
    return entry.get(kind) or DEFAULT[kind]
