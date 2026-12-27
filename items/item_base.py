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

    @property
    def occupies(self):
        """The body slots it takes up: its own, except that a two-handed weapon fills both hands."""
        return [ItemSlot.MAIN_HAND, ItemSlot.OFF_HAND] if self.slot == ItemSlot.BOTH_HANDS else [self.slot]

    def conflicts_with(self, other):
        """Whether one hero can't use both items at once."""
        return bool(set(self.occupies) & set(other.occupies))

    def apply(self, hero, fight_map):
        """Called at fight start for each hero carrying this item. Register listeners, modify stats, add abilities."""
        pass

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'slot': self.slot.value,
            'occupies': [slot.value for slot in self.occupies],
            'description': self.description,
        }
