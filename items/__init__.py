from items.item_base import Item
from items.sael_items import ALL_ITEMS as SAEL_ITEMS
from items.como_items import ALL_ITEMS as COMO_ITEMS
from items.crafted_items import ALL_ITEMS as CRAFTED_ITEMS

ITEM_REGISTRY: dict[str, Item] = {}

for _item in SAEL_ITEMS + COMO_ITEMS + CRAFTED_ITEMS:
    ITEM_REGISTRY[_item.id] = _item


def get_item(item_id: str) -> Item:
    item = ITEM_REGISTRY.get(item_id)
    if item is None:
        raise KeyError(f"Unknown item id: {item_id!r}")
    return item
