from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, F, Sum
from django.db.models.functions import TruncDate, ExtractHour
from django.utils import timezone

from ..models import Bill, OrderItem, Order


def summary_today():
    today = timezone.localdate()
    bills = Bill.objects.filter(bill_date__date=today)
    agg = bills.aggregate(revenue=Sum("amount"), n=Count("id"))
    revenue = agg["revenue"] or Decimal("0")
    n = agg["n"] or 0
    month_start = today.replace(day=1)
    monthly_revenue = Bill.objects.filter(bill_date__date__gte=month_start).aggregate(v=Sum("amount"))["v"] or Decimal("0")
    total_orders = Order.objects.count()
    completed_orders = Order.objects.filter(status=Order.PAID).count()
    pending_orders = Order.objects.filter(status__in=(Order.PENDING, Order.PREPARING)).count()
    cancelled_orders = Order.objects.filter(status=Order.CANCELLED).count()
    peak = (Order.objects.annotate(hour=ExtractHour("order_date"))
            .values("hour").annotate(n=Count("id")).order_by("-n").first())
    return {
        "revenue": revenue,
        "paid_orders": n,
        "avg_order": (revenue / n) if n else Decimal("0"),
        "open_orders": Order.objects.filter(status__in=Order.ACTIVE).count(),
        "monthly_revenue": monthly_revenue,
        "total_orders": total_orders,
        "completed_orders": completed_orders,
        "pending_orders": pending_orders,
        "cancelled_orders": cancelled_orders,
        "peak_hour": peak["hour"] if peak else None,
        "customer_visits": Order.objects.exclude(customer=None).values("customer_id").distinct().count(),
    }


def daily_sales(days=7):
    start = timezone.localdate() - timedelta(days=days - 1)
    rows = (
        Bill.objects.filter(bill_date__date__gte=start)
        .annotate(day=TruncDate("bill_date"))
        .values("day").annotate(revenue=Sum("amount"), orders=Count("id")).order_by("day")
    )
    by_day = {r["day"]: r for r in rows}
    out = []
    for i in range(days):
        d = start + timedelta(days=i)
        r = by_day.get(d)
        out.append({"date": d, "label": d.strftime("%a %d"),
                    "revenue": float(r["revenue"]) if r else 0.0,
                    "orders": r["orders"] if r else 0})
    return out


def popular_items(days=30, limit=8):
    since = timezone.now() - timedelta(days=days)
    return list(
        OrderItem.objects.filter(order__status=Order.PAID, order__order_date__gte=since)
        .values(name=F("item__item_name"), emoji=F("item__image_emoji"), category=F("item__category"))
        .annotate(qty=Sum("quantity"), revenue=Sum(F("quantity") * F("price_at_order")))
        .order_by("-qty")[:limit]
    )


def category_split(days=30):
    since = timezone.now() - timedelta(days=days)
    return list(
        OrderItem.objects.filter(order__status=Order.PAID, order__order_date__gte=since)
        .values(category=F("item__category"))
        .annotate(revenue=Sum(F("quantity") * F("price_at_order")))
        .order_by("-revenue")
    )
