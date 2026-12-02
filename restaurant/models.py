"""Data tier: entities from the project's ER / class diagrams.

Customer, RestaurantTable, Reservation, MenuItem, Order, OrderItem  (ER diagram)
Inventory, Bill                                                     (class diagram)
Profile                                                             (3 roles: customer / staff / manager)
"""
from decimal import Decimal
import uuid

from django.conf import settings
from django.contrib.auth.models import User
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver


class Profile(models.Model):
    CUSTOMER, STAFF, MANAGER = "customer", "staff", "manager"
    ROLES = [(CUSTOMER, "Customer"), (STAFF, "Staff"), (MANAGER, "Manager")]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    role = models.CharField(max_length=10, choices=ROLES, default=CUSTOMER)
    phone = models.CharField(max_length=20, blank=True)

    def __str__(self):
        return f"{self.user.username} ({self.role})"


@receiver(post_save, sender=User)
def _create_profile(sender, instance, created, **kwargs):
    if created:
        role = Profile.MANAGER if instance.is_superuser else Profile.CUSTOMER
        Profile.objects.create(user=instance, role=role)


class Customer(models.Model):
    user = models.OneToOneField(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="customer"
    )
    first_name = models.CharField(max_length=50)
    last_name = models.CharField(max_length=50, blank=True)
    phone_number = models.CharField(max_length=20, blank=True)
    email = models.EmailField(max_length=100, blank=True)

    def __str__(self):
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def full_name(self):
        return str(self)


class RestaurantTable(models.Model):
    AVAILABLE, OCCUPIED, RESERVED = "available", "occupied", "reserved"
    STATUSES = [(AVAILABLE, "Available"), (OCCUPIED, "Occupied"), (RESERVED, "Reserved")]

    table_number = models.CharField(max_length=10, unique=True)
    capacity = models.PositiveIntegerField(default=2)
    status = models.CharField(max_length=20, choices=STATUSES, default=AVAILABLE)

    class Meta:
        ordering = ["table_number"]

    def __str__(self):
        return f"Table {self.table_number} ({self.capacity} seats)"


class Reservation(models.Model):
    CONFIRMED, SEATED, COMPLETED, CANCELLED = "confirmed", "seated", "completed", "cancelled"
    STATUSES = [
        (CONFIRMED, "Confirmed"),
        (SEATED, "Seated"),
        (COMPLETED, "Completed"),
        (CANCELLED, "Cancelled"),
    ]

    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="reservations")
    table = models.ForeignKey(RestaurantTable, on_delete=models.PROTECT, related_name="reservations")
    reservation_date_time = models.DateTimeField()
    number_of_guests = models.PositiveIntegerField()
    status = models.CharField(max_length=20, choices=STATUSES, default=CONFIRMED)
    notes = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["reservation_date_time"]

    def __str__(self):
        return f"Reservation #{self.pk} - {self.customer} @ {self.reservation_date_time:%d %b %H:%M}"


class MenuItem(models.Model):
    CATEGORIES = [
        ("starter", "Starters"),
        ("main", "Main Course"),
        ("bread", "Breads & Rice"),
        ("dessert", "Desserts"),
        ("beverage", "Beverages"),
    ]

    item_name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=8, decimal_places=2)
    category = models.CharField(max_length=50, choices=CATEGORIES, default="main")
    is_vegetarian = models.BooleanField(default=True)
    spice_level = models.PositiveSmallIntegerField(default=0, help_text="0-3")
    is_available = models.BooleanField(default=True)
    image_emoji = models.CharField(max_length=8, blank=True, default="🍽️")

    class Meta:
        ordering = ["category", "item_name"]

    def __str__(self):
        return self.item_name


class Inventory(models.Model):
    """Stock for a menu item (finished dish / drink) or a raw ingredient (item is null)."""

    name = models.CharField(max_length=100)
    item = models.OneToOneField(
        MenuItem, on_delete=models.CASCADE, null=True, blank=True, related_name="inventory"
    )
    unit = models.CharField(max_length=15, default="pcs")
    stock_level = models.IntegerField(default=0)
    low_stock_threshold = models.PositiveIntegerField(default=10)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "inventory"

    def __str__(self):
        return f"{self.name}: {self.stock_level} {self.unit}"

    @property
    def is_low(self):
        return self.stock_level <= self.low_stock_threshold


class Order(models.Model):
    PENDING, PREPARING, READY, SERVED, PAID, CANCELLED = (
        "pending", "preparing", "ready", "served", "paid", "cancelled",
    )
    STATUSES = [
        (PENDING, "Pending"),
        (PREPARING, "Preparing"),
        (READY, "Ready"),
        (SERVED, "Served"),
        (PAID, "Paid"),
        (CANCELLED, "Cancelled"),
    ]
    FLOW = [PENDING, PREPARING, READY, SERVED, PAID]
    ACTIVE = [PENDING, PREPARING, READY, SERVED]
    EDITABLE = [PENDING, PREPARING]

    DINE_IN, TAKEAWAY = "dine_in", "takeaway"
    TYPES = [(DINE_IN, "Dine-in"), (TAKEAWAY, "Takeaway")]

    order_date = models.DateTimeField(auto_now_add=True)
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    status = models.CharField(max_length=20, choices=STATUSES, default=PENDING)
    order_type = models.CharField(max_length=10, choices=TYPES, default=DINE_IN)
    customer = models.ForeignKey(
        Customer, on_delete=models.SET_NULL, null=True, blank=True, related_name="orders"
    )
    table = models.ForeignKey(
        RestaurantTable, on_delete=models.SET_NULL, null=True, blank=True, related_name="orders"
    )
    notes = models.CharField(max_length=250, blank=True)

    class Meta:
        ordering = ["-order_date"]

    def __str__(self):
        return f"Order #{self.pk}"

    def recalculate_total(self):
        total = sum((i.line_total for i in self.items.all()), Decimal("0.00"))
        self.total_amount = total
        self.save(update_fields=["total_amount"])
        return total

    @property
    def next_status(self):
        if self.status in self.FLOW and self.status != self.PAID:
            return self.FLOW[self.FLOW.index(self.status) + 1]
        return None

    @property
    def progress_pct(self):
        if self.status == self.CANCELLED:
            return 0
        return int((self.FLOW.index(self.status) + 1) / len(self.FLOW) * 100)


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    item = models.ForeignKey(MenuItem, on_delete=models.PROTECT, related_name="order_items")
    quantity = models.PositiveIntegerField(default=1)
    price_at_order = models.DecimalField(max_digits=8, decimal_places=2)

    @property
    def line_total(self):
        return self.price_at_order * self.quantity

    def __str__(self):
        return f"{self.quantity} x {self.item}"


class Bill(models.Model):
    CASH, CARD, UPI = "cash", "card", "upi"
    METHODS = [(CASH, "Cash"), (CARD, "Card"), (UPI, "UPI")]

    order = models.OneToOneField(Order, on_delete=models.CASCADE, related_name="bill")
    subtotal = models.DecimalField(max_digits=10, decimal_places=2)
    tax = models.DecimalField(max_digits=10, decimal_places=2)
    discount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    payment_method = models.CharField(max_length=10, choices=METHODS, default=CASH)
    bill_date = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Bill #{self.pk} for {self.order}"


class LoyaltyAccount(models.Model):
    customer = models.OneToOneField(Customer, on_delete=models.CASCADE, related_name="loyalty")
    points = models.PositiveIntegerField(default=0)
    visits = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.customer} · {self.points} points"


class Feedback(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="feedback")
    order = models.OneToOneField(Order, on_delete=models.SET_NULL, null=True, blank=True, related_name="feedback")
    food_rating = models.PositiveSmallIntegerField(default=5)
    service_rating = models.PositiveSmallIntegerField(default=5)
    cleanliness_rating = models.PositiveSmallIntegerField(default=5)
    comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Feedback #{self.pk} · {self.customer}"


class ExitPass(models.Model):
    order = models.OneToOneField(Order, on_delete=models.CASCADE, related_name="exit_pass")
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    scanned_at = models.DateTimeField(null=True, blank=True)
    scanned_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)

    @property
    def is_valid(self):
        from django.utils import timezone
        return self.scanned_at is None and timezone.now() <= self.expires_at


class AuditLog(models.Model):
    actor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    action = models.CharField(max_length=100)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
