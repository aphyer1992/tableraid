from enum import Enum


class ItemSlot(Enum):
    HEAD = 'head'
    ARMOR = 'armor'
    GLOVES = 'gloves'
    BOOTS = 'boots'
    MAIN_HAND = 'main_hand'
    OFF_HAND = 'off_hand'
    BOTH_HANDS = 'both_hands'  # occupies Main Hand and Off Hand at once
    AMULET = 'amulet'
    RING = 'ring'
    CLOAK = 'cloak'
    POTION = 'potion'


class Item:
    def __init__(self, id, name, slot, description):
        self.id = id
        self.name = name
        self.slot = slot        # ItemSlot
        self.description = description

    def apply(self, hero, fight_map):
        """Called at fight start for each hero carrying this item. Register listeners, modify stats, add abilities."""
        pass

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'slot': self.slot.value,
            'description': self.description,
        }
