from decimal import Decimal

from django.db import transaction

from ..models import MenuItem, Order, OrderItem, RestaurantTable
from . import inventory
from .exceptions import ServiceError


def _normalise(lines):
    """[{'item_id': 1, 'quantity': 2}, ...] -> {item_id: qty}, merged and validated."""
    merged = {}
    for line in lines or []:
        try:
            item_id, qty = int(line["item_id"]), int(line["quantity"])
        except (KeyError, TypeError, ValueError):
            raise ServiceError("Invalid order line.")
        if qty < 0 or qty > 50:
            raise ServiceError("Quantity must be between 1 and 50.")
        if qty:
            merged[item_id] = merged.get(item_id, 0) + qty
    if not merged:
        raise ServiceError("Add at least one item to the order.")
    return merged


def _apply_lines(order, merged):
    items = {m.pk: m for m in MenuItem.objects.filter(pk__in=merged)}
    for item_id, qty in merged.items():
        item = items.get(item_id)
        if not item or not item.is_available:
            raise ServiceError("An item in your order is no longer available.")
        inventory.consume(item, qty)
        OrderItem.objects.create(order=order, item=item, quantity=qty, price_at_order=item.price)
    order.recalculate_total()


@transaction.atomic
def place_order(*, customer, lines, order_type=Order.DINE_IN, table_id=None, notes=""):
    merged = _normalise(lines)
    table = None
    if order_type == Order.DINE_IN and table_id:
        table = RestaurantTable.objects.select_for_update().filter(pk=table_id).first()
        if not table:
            raise ServiceError("Selected table does not exist.")
        if table.status != RestaurantTable.AVAILABLE:
            raise ServiceError("That table is no longer available. Please choose another table.")
    order = Order.objects.create(
        customer=customer, order_type=order_type, table=table, notes=notes[:250]
    )
    _apply_lines(order, merged)
    if table:
        table.status = RestaurantTable.OCCUPIED
        table.save(update_fields=["status"])
    return order


@transaction.atomic
def modify_order(order, lines):
    """Replace the line items of an order (add/remove items, change quantities)."""
    order = Order.objects.select_for_update().get(pk=order.pk)
    if order.status not in Order.EDITABLE:
        raise ServiceError("This order is already being finished and can't be changed.")
    merged = _normalise(lines)
    for old in order.items.select_related("item"):
        inventory.restore(old.item, old.quantity)
    order.items.all().delete()
    _apply_lines(order, merged)
    return order


@transaction.atomic
def update_status(order, new_status):
    order = Order.objects.select_for_update().get(pk=order.pk)
    valid = {s for s, _ in Order.STATUSES}
    if new_status not in valid:
        raise ServiceError("Unknown status.")
    if new_status == Order.PAID:
        raise ServiceError("Orders become Paid when a bill is generated.")
    if order.status in (Order.PAID, Order.CANCELLED):
        raise ServiceError("This order is closed.")
    if new_status == Order.CANCELLED:
        return cancel_order(order)
    order.status = new_status
    order.save(update_fields=["status"])
    return order


@transaction.atomic
def cancel_order(order):
    order = Order.objects.select_for_update().get(pk=order.pk)
    if order.status not in Order.EDITABLE:
        raise ServiceError("Only pending or preparing orders can be cancelled.")
    for oi in order.items.select_related("item"):
        inventory.restore(oi.item, oi.quantity)
    order.status = Order.CANCELLED
    order.save(update_fields=["status"])
    release_table_if_idle(order.table)
    return order


def release_table_if_idle(table):
    if table and not table.orders.filter(status__in=Order.ACTIVE).exists():
        if table.status == RestaurantTable.OCCUPIED:
            table.status = RestaurantTable.AVAILABLE
            table.save(update_fields=["status"])
