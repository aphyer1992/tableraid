# effects_display.py (or in your Figure class/module)
from game_conditions import Condition

# name / description are what the player reads when they point at the icon, and in the
# How to Play guide. Keep them in step with conditions.py.
EFFECTS_DISPLAY = {
    Condition.BURN.value: {
        "name": "Burn",
        "description": ("Takes 1 Elemental damage (defense rolls apply) at the end of each hero turn, or of "
                        "each enemy turn if it's on an enemy. Then the counter drops by 1."),
        "icon": "🔥",      # Unicode or path to image
        "position": "right",
        "show_quantity": True,
        "is_condition": True,  
        "color" : "#ff4500",  # Optional color for display
    },
    Condition.BLEED.value: {
        "name": "Bleed",
        "description": ("Takes 1 Physical damage (defense rolls apply) at the end of each hero turn, or of "
                        "each enemy turn if it's on an enemy. Then the counter drops by 1."),
        "icon" : "🩸",      # Unicode or path to image
        "position": "right",
        "show_quantity": True,
        "is_condition": True,  
        "color" : "#8b0000",  # Optional color for display
    },
    Condition.POISON.value: {
        "name": "Poison",
        "description": ("Takes 1 damage, which defense rolls can't stop, at the end of each hero turn, or of "
                        "each enemy turn if it's on an enemy. Then the counter drops by 1."),
        "icon": "☠️",
        "position": "right",
        "show_quantity": True,
        "is_condition": True,
        "color": "#a6c13c",
    },
    Condition.SHIELDED.value: {
        "name": "Shielded",
        "description": ("Each counter absorbs 1 damage that got past the defense rolls, Physical first. Heroes "
                        "also lose 1 counter at the start of each hero turn; enemies keep theirs."),
        "icon": "🛡️",
        "position": "left",
        "show_quantity": True,
        "is_condition": True,  
        "color" : "#4682b4",  # Optional color for display
    },
    Condition.STUNNED.value: {
        "name": "Stunned",
        "description": ("Can't move, attack or use abilities. The counter drops by 1 at the end of each hero "
                        "turn, or of each enemy turn if it's on an enemy."),
        "icon": "⏳",      # Unicode or path to image
        "position": "right",
        "show_quantity": True,
        "is_condition": True,  
        "color" : "#ff4500",  # Optional color for display
    },
    Condition.SLOWED.value: {
        "name": "Slowed",
        "description": ("Can move at most 1 space. The counter drops by 1 at the end of each hero turn, or of "
                        "each enemy turn if it's on an enemy."),
        "icon": "❄️",      # Unicode or path to image
        "position": "right",
        "show_quantity": True,
        "is_condition": True,  
        "color" : "#1e90ff",  # Optional color for display
    },
    Condition.REGEN.value: {
        "name": "Regen",
        "description": ("Heals 1 HP at the start of each hero turn, or of each enemy turn if it's on an enemy. "
                        "Then the counter drops by 1."),
        "icon": "🌱",      # Unicode or path to image
        "position": "left",
        "show_quantity": True,
        "is_condition": True,  
        "color" : "#32cd32",  # Optional color for display
    },
    "combo_points": {
        "name": "Combo points",
        "description": ("The Rogue gains one the first time they attack each turn, and loses one if a turn "
                        "passes without attacking. Eviscerate spends them all."),
        "icon": "⚡",      # Unicode or path to image
        "position": "left",
        "show_quantity": True,
        "is_condition": False,
        "color" : "#ffd700",  # Optional color for display
    },
    "uncontrolled_power": {   # Arcanist's Arcane Blast stacks
        "name": "Uncontrolled Power",
        "description": ("The Arcanist gains one with each Arcane Blast. Each makes the next Arcane Blast cost "
                        "more energy and hit harder. A basic attack clears them all."),
        "icon": "🔮",
        "position": "left",
        "show_quantity": True,
        "is_condition": False,
        "color" : "#c77dff",
    },
    "dragonflame": {   # Blazing Ramparts: Fires of the Dragonqueen stacks
        "name": "Flame",
        "description": ("From Fires of the Dragonqueen. Each stack makes this enemy's attacks deal +1 "
                        "Elemental damage until it dies."),
        "icon": "🐉",
        "position": "left",
        "show_quantity": True,
        "is_condition": False,
        "color": "#ff3b2f",
    },
    "death_bolt": {   # Aveliss: marked for a Deathbolt
        "name": "Deathbolt",
        "description": ("Aveliss fires a Deathbolt at this hero next enemy turn. It hits the first figure "
                        "in the way."),
        "icon": "🎯",
        "position": "left",
        "show_quantity": False,
        "is_condition": False,
        "color": "#a6c13c",
    },
    "soul_bound": {   # Aveliss: Soul Binding, the damage they take next
        "name": "Soul Bound",
        "description": ("Linked to another hero. Both take this much Elemental damage at the end of the enemy "
                        "turn, 1 more each time, until they are at least Range 8 apart."),
        "icon": "🔗",
        "position": "left",
        "show_quantity": True,
        "is_condition": False,
        "color": "#ff6fb5",
    },
    "frenzy": {   # Aveliss: Stolen Power, basic actions in the next enemy turn
        "name": "Frenzy",
        "description": ("Takes this many basic actions in the next enemy turn, and 1 more every turn after. "
                        "Killing a Doomed Consort ends it."),
        "icon": "💢",
        "position": "left",
        "show_quantity": True,
        "is_condition": False,
        "color": "#ff3b2f",
    },
}
