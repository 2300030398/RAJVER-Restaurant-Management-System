from django.db import transaction

from ..models import Inventory
from .exceptions import ServiceError


def low_stock_items():
    return [i for i in Inventory.objects.select_related("item") if i.is_low]


def set_stock(inventory_id, level=None, delta=None):
    with transaction.atomic():
        inv = Inventory.objects.select_for_update().get(pk=inventory_id)
        new_level = level if level is not None else inv.stock_level + (delta or 0)
        if new_level < 0:
            raise ServiceError("Stock cannot be negative.")
        inv.stock_level = new_level
        inv.save(update_fields=["stock_level"])
        return inv


def consume(menu_item, qty):
    """Deduct stock for a menu item (if it is tracked). Caller runs in a transaction."""
    inv = Inventory.objects.select_for_update().filter(item=menu_item).first()
    if not inv:
        return
    if inv.stock_level < qty:
        raise ServiceError(f"Only {inv.stock_level} left of {menu_item.item_name}.")
    inv.stock_level -= qty
    inv.save(update_fields=["stock_level"])


def restore(menu_item, qty):
    inv = Inventory.objects.select_for_update().filter(item=menu_item).first()
    if inv:
        inv.stock_level += qty
        inv.save(update_fields=["stock_level"])
