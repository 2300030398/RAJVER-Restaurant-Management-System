from decimal import ROUND_HALF_UP, Decimal
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from ..models import Bill, Order, ExitPass, LoyaltyAccount
from . import orders as order_service
from .exceptions import ServiceError

TWO = Decimal("0.01")


def _q(x):
    return Decimal(x).quantize(TWO, rounding=ROUND_HALF_UP)


@transaction.atomic
def generate_bill(order, *, discount_percent=0, payment_method=Bill.CASH):
    order = Order.objects.select_for_update().get(pk=order.pk)
    if hasattr(order, "bill"):
        ExitPass.objects.get_or_create(order=order, defaults={"expires_at": timezone.now() + timedelta(hours=12)})
        return order.bill
    if order.status == Order.CANCELLED:
        raise ServiceError("Cancelled orders can't be billed.")
    if not order.items.exists():
        raise ServiceError("Order has no items.")
    try:
        pct = Decimal(str(discount_percent or 0))
    except Exception:
        raise ServiceError("Invalid discount.")
    if pct < 0 or pct > 100:
        raise ServiceError("Discount must be between 0 and 100%.")
    subtotal = _q(order.recalculate_total())
    discount = _q(subtotal * pct / 100)
    tax = _q((subtotal - discount) * Decimal(str(settings.TAX_RATE)))
    bill = Bill.objects.create(
        order=order, subtotal=subtotal, discount=discount, tax=tax,
        amount=subtotal - discount + tax, payment_method=payment_method,
    )
    order.status = Order.PAID
    order.save(update_fields=["status"])
    order_service.release_table_if_idle(order.table)
    # The existing application records staff-confirmed bills as paid. Create a
    # one-time exit credential only after that confirmation.
    ExitPass.objects.create(order=order, expires_at=timezone.now() + timedelta(hours=12))
    if order.customer_id:
        account, _ = LoyaltyAccount.objects.get_or_create(customer=order.customer)
        account.points += int(bill.amount // Decimal("10"))  # 1 point per ₹10 spent
        account.visits += 1
        account.save(update_fields=["points", "visits", "updated_at"])
    return bill
