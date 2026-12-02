"""Application tier - page views. Business rules live in services/, not here."""
from datetime import datetime, timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.http import HttpResponse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .api import insight_facts
from .forms import InventoryForm, MenuItemForm, RegisterForm
from .models import Bill, Customer, Inventory, MenuItem, Order, OrderItem, Reservation, RestaurantTable, Feedback, ExitPass, LoyaltyAccount, AuditLog
from .permissions import customer_for, is_staff_role, manager_required, role_of, staff_required
from .services import billing, inventory as inventory_service, orders, reports, reservations
from .services.exceptions import ServiceError


# ---------------------------------------------------------------- public
def home(request):
    featured = MenuItem.objects.filter(is_available=True, category="main")[:4]
    return render(request, "restaurant/home.html", {"featured": featured})


def register(request):
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, f"Welcome, {user.first_name}!")
        return redirect("home")
    return render(request, "registration/register.html", {"form": form})


@login_required
def post_login(request):
    return redirect("staff_orders" if is_staff_role(request.user) else "home")


def _menu_payload():
    return [
        {"id": m.pk, "name": m.item_name, "description": m.description, "price": float(m.price),
         "category": m.category, "veg": m.is_vegetarian, "spice": m.spice_level, "emoji": m.image_emoji,
         "stock": (m.inventory.stock_level if hasattr(m, "inventory") else None)}
        for m in MenuItem.objects.filter(is_available=True).select_related("inventory")
    ]


def _builder(request, *, mode, edit_order=None):
    cfg = {
        "mode": mode, "menu": _menu_payload(),
        "categories": [{"key": k, "label": v} for k, v in MenuItem.CATEGORIES],
        "tables": [{"id": t.pk, "label": f"Table {t.table_number} · {t.capacity} seats", "status": t.status}
                   for t in RestaurantTable.objects.all()],
        "editId": edit_order.pk if edit_order else None,
        "initial": ([{"item_id": i.item_id, "quantity": i.quantity} for i in edit_order.items.all()]
                    if edit_order else []),
        "authed": request.user.is_authenticated,
        "done_url": "/staff/orders/" if mode == "staff" else "/orders/",
    }
    return render(request, "restaurant/order_builder.html", {"cfg": cfg, "mode": mode, "edit_order": edit_order})


def menu_page(request):
    return _builder(request, mode="customer")


def meal_planner(request):
    return render(request, "restaurant/meal_planner.html")


# ---------------------------------------------------------------- customer
@login_required
def my_orders(request):
    customer = customer_for(request.user)
    qs = customer.orders.prefetch_related(Prefetch("items", OrderItem.objects.select_related("item")))
    return render(request, "restaurant/my_orders.html", {"orders": qs, "flow": Order.FLOW})


@login_required
def order_edit(request, pk):
    order = get_object_or_404(Order, pk=pk)
    if not (is_staff_role(request.user) or (order.customer and order.customer.user_id == request.user.pk)):
        raise PermissionDenied
    if order.status not in Order.EDITABLE:
        messages.error(request, "That order is already on its way and can't be changed.")
        return redirect("my_orders")
    return _builder(request, mode="staff" if is_staff_role(request.user) else "customer", edit_order=order)


def _parse_when(value):
    try:
        return timezone.make_aware(datetime.strptime(value, "%Y-%m-%dT%H:%M"))
    except (TypeError, ValueError):
        raise ServiceError("Enter a valid date and time.")


def _int(value, label="value"):
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ServiceError(f"Enter a valid {label}.")


@login_required
def my_reservations(request):
    customer = customer_for(request.user)
    if request.method == "POST":
        try:
            r = reservations.book_table(
                customer=customer, when=_parse_when(request.POST.get("when")),
                guests=_int(request.POST.get("guests"), "party size"), notes=request.POST.get("notes", ""))
            messages.success(request, f"Booked! Table {r.table.table_number} for {r.number_of_guests} on "
                                      f"{timezone.localtime(r.reservation_date_time):%a %d %b, %I:%M %p}.")
            return redirect("my_reservations")
        except ServiceError as e:
            messages.error(request, str(e))
    upcoming = customer.reservations.filter(
        reservation_date_time__gte=timezone.now() - timedelta(hours=2)).exclude(status=Reservation.CANCELLED)
    past = customer.reservations.exclude(pk__in=upcoming.values("pk"))[:5]
    return render(request, "restaurant/my_reservations.html", {
        "upcoming": upcoming, "past": past, "today": timezone.localdate().isoformat(),
        "post": request.POST})


@login_required
@require_POST
def reservation_edit(request, pk):
    r = get_object_or_404(Reservation, pk=pk)
    if not (is_staff_role(request.user) or r.customer.user_id == request.user.pk):
        raise PermissionDenied
    try:
        reservations.modify_reservation(r, when=_parse_when(request.POST.get("when")),
                                        guests=_int(request.POST.get("guests"), "party size"))
        messages.success(request, "Reservation updated.")
    except ServiceError as e:
        messages.error(request, str(e))
    return redirect("staff_reservations" if is_staff_role(request.user) else "my_reservations")


@login_required
@require_POST
def reservation_cancel(request, pk):
    r = get_object_or_404(Reservation, pk=pk)
    if not (is_staff_role(request.user) or r.customer.user_id == request.user.pk):
        raise PermissionDenied
    reservations.set_status(r, Reservation.CANCELLED)
    messages.success(request, "Reservation cancelled.")
    return redirect("staff_reservations" if is_staff_role(request.user) else "my_reservations")


# ---------------------------------------------------------------- staff
def _board_context():
    active = (Order.objects.filter(status__in=Order.ACTIVE)
              .select_related("table", "customer").prefetch_related("items__item").order_by("order_date"))
    columns = [{"key": s, "label": dict(Order.STATUSES)[s], "orders": [o for o in active if o.status == s]}
               for s in Order.ACTIVE]
    return {"columns": columns, "stats": reports.summary_today()}


@staff_required
def staff_orders(request):
    ctx = _board_context()
    ctx["tables"] = RestaurantTable.objects.all()
    ctx["low"] = inventory_service.low_stock_items()
    ctx["board_only"] = request.GET.get("partial") == "1"
    if ctx["board_only"]:
        return render(request, "restaurant/_board.html", ctx)
    return render(request, "restaurant/staff_orders.html", ctx)


@staff_required
def staff_pos(request):
    edit = request.GET.get("edit")
    order = get_object_or_404(Order, pk=edit) if edit else None
    if order and order.status not in Order.EDITABLE:
        messages.error(request, "That order can't be changed any more.")
        return redirect("staff_orders")
    return _builder(request, mode="staff", edit_order=order)


@staff_required
def staff_reservations(request):
    if request.method == "POST":
        try:
            name = request.POST.get("name", "").strip()[:50]
            if not name:
                raise ServiceError("Enter the guest's name.")
            customer = Customer.objects.create(first_name=name, phone_number=request.POST.get("phone", "")[:20])
            r = reservations.book_table(customer=customer, when=_parse_when(request.POST.get("when")),
                                        guests=_int(request.POST.get("guests"), "party size"),
                                        notes=request.POST.get("notes", ""))
            messages.success(request, f"Booked table {r.table.table_number} for {name}.")
            return redirect("staff_reservations")
        except ServiceError as e:
            messages.error(request, str(e))
    try:
        day = datetime.strptime(request.GET.get("date", ""), "%Y-%m-%d").date()
    except ValueError:
        day = timezone.localdate()
    items = (Reservation.objects.filter(reservation_date_time__date=day)
             .select_related("customer", "table"))
    return render(request, "restaurant/staff_reservations.html", {
        "items": items, "day": day, "prev": day - timedelta(days=1), "next": day + timedelta(days=1),
        "today": timezone.localdate()})


@staff_required
@require_POST
def reservation_status(request, pk):
    r = get_object_or_404(Reservation, pk=pk)
    try:
        reservations.set_status(r, request.POST.get("status"))
        messages.success(request, f"Reservation marked {r.get_status_display().lower()}.")
    except ServiceError as e:
        messages.error(request, str(e))
    return redirect(request.META.get("HTTP_REFERER") or "staff_reservations")


@staff_required
def staff_inventory(request):
    form = InventoryForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Stock item added.")
        return redirect("staff_inventory")
    return render(request, "restaurant/staff_inventory.html", {
        "rows": Inventory.objects.select_related("item"), "form": form})


@staff_required
def staff_bill(request, pk):
    order = get_object_or_404(Order.objects.select_related("table", "customer"), pk=pk)
    if request.method == "POST":
        try:
            billing.generate_bill(order, discount_percent=request.POST.get("discount") or 0,
                                  payment_method=request.POST.get("method") or Bill.CASH)
            messages.success(request, "Bill generated and order marked paid.")
            return redirect("staff_bill", pk=pk)
        except ServiceError as e:
            messages.error(request, str(e))
    bill = getattr(order, "bill", None)
    return render(request, "restaurant/staff_bill.html", {
        "order": order, "bill": bill, "items": order.items.select_related("item"),
        "tax_pct": round(settings.TAX_RATE * 100, 2)})


# ---------------------------------------------------------------- manager
@manager_required
def manager_menu(request):
    return render(request, "restaurant/manager_menu.html", {
        "items": MenuItem.objects.select_related("inventory")})


@manager_required
def menu_form(request, pk=None):
    item = get_object_or_404(MenuItem, pk=pk) if pk else None
    form = MenuItemForm(request.POST or None, instance=item)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Menu item saved.")
        return redirect("manager_menu")
    return render(request, "restaurant/menu_form.html", {"form": form, "item": item})


@manager_required
@require_POST
def menu_delete(request, pk):
    item = get_object_or_404(MenuItem, pk=pk)
    if item.order_items.exists():
        item.is_available = False
        item.save(update_fields=["is_available"])
        messages.success(request, f"{item.item_name} has past orders, so it was hidden from the menu instead of deleted.")
    else:
        item.delete()
        messages.success(request, "Menu item removed.")
    return redirect("manager_menu")


@manager_required
def manager_reports(request):
    return render(request, "restaurant/manager_reports.html", {
        "stats": reports.summary_today(),
        "data": {"daily": reports.daily_sales(7), "popular": list(reports.popular_items(30, 8)),
                 "categories": list(reports.category_split(30))},
        "week_total": sum(d["revenue"] for d in reports.daily_sales(7)),
    })


# ---------------------------------------------------------------- customer profile, feedback and QR passes
@login_required
def customer_profile(request):
    customer = customer_for(request.user)
    account, _ = LoyaltyAccount.objects.get_or_create(customer=customer)
    orders_qs = customer.orders.select_related("bill").prefetch_related("items__item")
    spend = sum((o.bill.amount for o in orders_qs if hasattr(o, "bill")), start=0)
    return render(request, "restaurant/customer_profile.html", {
        "customer": customer, "account": account, "orders": orders_qs[:10],
        "spend": spend, "visits": account.visits,
    })


@login_required
def customer_qr(request):
    customer = customer_for(request.user)
    try:
        import qrcode
        from io import BytesIO
        image = qrcode.make(f"SAFFRON-CUSTOMER:{customer.pk}")
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        return HttpResponse(buffer.getvalue(), content_type="image/png")
    except ImportError:
        return HttpResponse("Install qrcode[pil] to display QR codes.", status=503)


@login_required
@require_POST
def customer_feedback(request):
    customer = customer_for(request.user)
    try:
        food = max(1, min(5, int(request.POST.get("food_rating", 5))))
        service = max(1, min(5, int(request.POST.get("service_rating", 5))))
        clean = max(1, min(5, int(request.POST.get("cleanliness_rating", 5))))
    except (TypeError, ValueError):
        messages.error(request, "Ratings must be between 1 and 5.")
        return redirect("customer_profile")
    order_id = request.POST.get("order_id")
    order = customer.orders.filter(pk=order_id, status=Order.PAID).first() if order_id else None
    Feedback.objects.create(customer=customer, order=order, food_rating=food,
                            service_rating=service, cleanliness_rating=clean,
                            comment=request.POST.get("comment", "")[:1000])
    messages.success(request, "Thank you for your feedback!")
    return redirect("customer_profile")


@login_required
def exit_pass_qr(request, pk):
    customer = customer_for(request.user)
    pass_obj = get_object_or_404(ExitPass, order__pk=pk, order__customer=customer)
    if not pass_obj.is_valid:
        return HttpResponse("This exit pass is expired or already used.", status=410)
    try:
        import qrcode
        from io import BytesIO
        image = qrcode.make(str(pass_obj.token))
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        return HttpResponse(buffer.getvalue(), content_type="image/png")
    except ImportError:
        return HttpResponse("Install qrcode[pil] to display QR codes.", status=503)


@staff_required
def staff_exit_scanner(request):
    return render(request, "restaurant/staff_exit_scanner.html")


@staff_required
@require_POST
def staff_exit_verify(request):
    from django.utils import timezone
    token = request.POST.get("token", "").strip()
    try:
        pass_obj = ExitPass.objects.select_related("order").get(token=token)
    except (ExitPass.DoesNotExist, ValueError, ValidationError):
        messages.error(request, "Invalid exit pass.")
        return redirect("staff_exit_scanner")
    if not pass_obj.is_valid or pass_obj.order.status != Order.PAID:
        messages.error(request, "Exit pass is expired, already used, or payment is not confirmed.")
        return redirect("staff_exit_scanner")
    pass_obj.scanned_at = timezone.now()
    pass_obj.scanned_by = request.user
    pass_obj.save(update_fields=["scanned_at", "scanned_by"])
    AuditLog.objects.create(actor=request.user, action="exit_pass_verified",
                            details={"order_id": pass_obj.order_id, "pass_id": pass_obj.pk})
    messages.success(request, f"Exit authorized for order #{pass_obj.order_id}. Connect a door controller to trigger the physical lock.")
    return redirect("staff_exit_scanner")
