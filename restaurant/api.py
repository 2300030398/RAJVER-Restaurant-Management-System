"""Application tier - JSON API consumed by the front-end JavaScript."""
import json
from datetime import datetime
from functools import wraps

from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone

from .ai import gemini
from .models import Customer, Inventory, MenuItem, Order, AuditLog
from .permissions import customer_for, is_staff_role, role_of
from .services import billing, inventory, orders, reports, reservations
from .services.exceptions import ServiceError


def api(methods=("POST",), staff=False, manager=False, auth=True):
    def deco(view):
        @wraps(view)
        def wrapper(request, *a, **kw):
            if request.method not in methods:
                return JsonResponse({"error": "Method not allowed"}, status=405)
            if auth and not request.user.is_authenticated:
                return JsonResponse({"error": "Please sign in first."}, status=401)
            if manager and role_of(request.user) != "manager":
                return JsonResponse({"error": "Managers only."}, status=403)
            if staff and not is_staff_role(request.user):
                return JsonResponse({"error": "Staff only."}, status=403)
            request.json = {}
            if request.method == "POST" and request.body:
                try:
                    request.json = json.loads(request.body)
                except ValueError:
                    return JsonResponse({"error": "Invalid JSON."}, status=400)
            try:
                return view(request, *a, **kw)
            except ServiceError as e:
                return JsonResponse({"error": str(e)}, status=400)
        return wrapper
    return deco


def order_json(o):
    return {
        "id": o.pk, "status": o.status, "total": float(o.total_amount),
        "items": [{"name": i.item.item_name, "quantity": i.quantity, "price": float(i.price_at_order)}
                  for i in o.items.select_related("item")],
    }


def _can_touch(request, order):
    return is_staff_role(request.user) or (order.customer and order.customer.user_id == request.user.pk)


# ---- menu --------------------------------------------------------------
@api(methods=("GET",), auth=False)
def menu(request):
    items = MenuItem.objects.filter(is_available=True)
    return JsonResponse({"items": [
        {"id": m.pk, "name": m.item_name, "price": float(m.price), "category": m.category} for m in items]})


# ---- orders ------------------------------------------------------------
@api()
def order_create(request):
    d = request.json
    if is_staff_role(request.user):
        name = (d.get("customer_name") or "").strip()[:50]
        customer = Customer.objects.create(first_name=name) if name else None
    else:
        customer = customer_for(request.user)
    order = orders.place_order(
        customer=customer, lines=d.get("lines"), order_type=d.get("order_type") or Order.DINE_IN,
        table_id=d.get("table_id") or None, notes=d.get("notes") or "",
    )
    return JsonResponse(order_json(order), status=201)


@api()
def order_modify(request, pk):
    order = get_object_or_404(Order, pk=pk)
    if not _can_touch(request, order):
        return JsonResponse({"error": "Not your order."}, status=403)
    return JsonResponse(order_json(orders.modify_order(order, request.json.get("lines"))))


@api()
def order_status(request, pk):
    if not is_staff_role(request.user):
        return JsonResponse({"error": "Staff only."}, status=403)
    order = get_object_or_404(Order, pk=pk)
    previous = order.status
    updated = orders.update_status(order, request.json.get("status"))
    AuditLog.objects.create(actor=request.user, action="order_status_changed",
                            details={"order_id": order.pk, "from": previous, "to": updated.status})
    return JsonResponse(order_json(updated))


@api()
def order_cancel(request, pk):
    order = get_object_or_404(Order, pk=pk)
    if not _can_touch(request, order):
        return JsonResponse({"error": "Not your order."}, status=403)
    return JsonResponse(order_json(orders.cancel_order(order)))


@api(methods=("GET",))
def order_state(request, pk):
    """Light polling endpoint so customers can watch their order status live."""
    order = get_object_or_404(Order, pk=pk)
    if not _can_touch(request, order):
        return JsonResponse({"error": "Not your order."}, status=403)
    return JsonResponse({"id": order.pk, "status": order.status, "progress": order.progress_pct,
                         "label": order.get_status_display()})


# ---- reservations ------------------------------------------------------
@api(methods=("GET",), auth=False)
def reservation_slots(request):
    try:
        date = datetime.strptime(request.GET.get("date", ""), "%Y-%m-%d").date()
        guests = int(request.GET.get("guests", "2"))
    except ValueError:
        return JsonResponse({"error": "Pick a valid date and party size."}, status=400)
    slots = reservations.suggest_slots(date, max(1, min(guests, 20)))
    return JsonResponse({"slots": [{"value": timezone.localtime(s).strftime("%Y-%m-%dT%H:%M"),
                                    "label": timezone.localtime(s).strftime("%I:%M %p").lstrip("0")} for s in slots]})


# ---- inventory ---------------------------------------------------------
@api(staff=True)
def inventory_update(request, pk):
    d = request.json
    get_object_or_404(Inventory, pk=pk)
    try:
        level = int(d["level"]) if d.get("level") not in (None, "") else None
        delta = int(d["delta"]) if d.get("delta") not in (None, "") else None
    except (TypeError, ValueError):
        raise ServiceError("Enter a whole number.")
    inv = inventory.set_stock(pk, level=level, delta=delta)
    return JsonResponse({"id": inv.pk, "stock": inv.stock_level, "low": inv.is_low})


# ---- AI ----------------------------------------------------------------
@api(auth=False)
def ai_chat(request):
    return JsonResponse(gemini.concierge_reply(request.json.get("message"), request.json.get("history")))


@api(auth=False)
def ai_recommend(request):
    d = request.json
    try:
        party = max(1, min(int(d.get("party") or 1), 20))
    except (TypeError, ValueError):
        party = 1
    return JsonResponse(gemini.recommend(
        diet=d.get("diet", "any"), spice=d.get("spice", "any"),
        budget=d.get("budget"), mood=d.get("mood", ""), party=party))


@api(manager=True)
def ai_describe(request):
    d = request.json
    return JsonResponse(gemini.generate_description(
        d.get("name"), d.get("category", ""), bool(d.get("vegetarian", True)), d.get("spice", 0)))


@api(manager=True)
def ai_insights(request):
    return JsonResponse(gemini.business_insights(insight_facts()))


def insight_facts():
    return {
        "daily_sales": reports.daily_sales(7),
        "popular_items": [{"name": p["name"], "qty": p["qty"], "revenue": float(p["revenue"])}
                          for p in reports.popular_items(30, 8)],
        "low_stock": [{"name": i.name, "stock": i.stock_level, "unit": i.unit}
                      for i in inventory.low_stock_items()],
    }


@api(manager=True)
def ai_forecast(request):
    return JsonResponse(gemini.sales_forecast(reports.daily_sales(30)))
