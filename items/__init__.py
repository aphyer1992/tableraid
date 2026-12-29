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


def active_item_positions(item_ids: list[str]) -> set[int]:
    """Which of a hero's items they use: one per slot, the last in the list winning (a new
    item, or one just swapped back in, goes to the end). Returns positions rather than ids
    because a hero can own two of the same item."""
    items = [get_item(i) for i in item_ids]
    active = set()
    for position in reversed(range(len(items))):
        if not any(items[position].conflicts_with(items[other]) for other in active):
            active.add(position)
    return active


def active_item_ids(item_ids: list[str]) -> list[str]:
    return [item_ids[position] for position in sorted(active_item_positions(item_ids))]
