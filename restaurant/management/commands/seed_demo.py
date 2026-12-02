import random
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.utils import timezone

from restaurant.models import (Bill, Customer, Inventory, MenuItem, Order, OrderItem,
                               Profile, RestaurantTable)
from restaurant.services import billing

MENU = [
    # name, category, price, veg, spice, emoji, description, stock
    ("Paneer Tikka", "starter", 289, True, 2, "🧀", "Charred cottage-cheese cubes marinated in yoghurt, ajwain and kashmiri chilli.", 40),
    ("Hara Bhara Kebab", "starter", 239, True, 1, "🥬", "Spinach, peas and potato patties pan-seared with mint chutney.", 35),
    ("Chicken 65", "starter", 319, False, 3, "🍗", "Crisp South-Indian fried chicken tossed with curry leaf and green chilli.", 30),
    ("Amritsari Fish Fry", "starter", 369, False, 2, "🐟", "Ajwain-spiced batter-fried fish with tangy chaat masala.", 20),
    ("Samosa Chaat", "starter", 179, True, 1, "🥟", "Crushed samosa, chickpeas, yoghurt, tamarind and sev.", 45),
    ("Butter Chicken", "main", 389, False, 1, "🍛", "Tandoor-roasted chicken in a silky tomato-butter gravy finished with fenugreek.", 40),
    ("Lamb Rogan Josh", "main", 449, False, 2, "🍖", "Slow-braised Kashmiri lamb with whole spices and saffron.", 25),
    ("Paneer Butter Masala", "main", 329, True, 1, "🍲", "Soft paneer in a creamy cashew-tomato gravy.", 40),
    ("Dal Makhani", "main", 289, True, 0, "🫘", "Black lentils simmered overnight with butter and cream.", 50),
    ("Chole Masala", "main", 259, True, 2, "🌶️", "Punjabi chickpea curry with amchur and pomegranate seed.", 40),
    ("Hyderabadi Chicken Biryani", "main", 419, False, 2, "🍚", "Dum-cooked basmati layered with marinated chicken, mint and fried onions.", 35),
    ("Vegetable Dum Biryani", "main", 339, True, 1, "🥘", "Seasonal vegetables and saffron rice sealed and steamed.", 35),
    ("Goan Prawn Curry", "main", 479, False, 3, "🦐", "Coconut-kokum curry with plump prawns and red chillies.", 18),
    ("Butter Naan", "bread", 69, True, 0, "🫓", "Tandoor-baked leavened bread brushed with butter.", 80),
    ("Garlic Naan", "bread", 79, True, 0, "🧄", "Naan topped with roasted garlic and coriander.", 80),
    ("Laccha Paratha", "bread", 75, True, 0, "🥞", "Flaky layered whole-wheat flatbread.", 60),
    ("Jeera Rice", "bread", 149, True, 0, "🍚", "Basmati tempered with cumin and ghee.", 60),
    ("Gulab Jamun", "dessert", 149, True, 0, "🍮", "Warm milk dumplings in cardamom-rose syrup.", 50),
    ("Rasmalai", "dessert", 169, True, 0, "🥛", "Soft paneer discs in chilled saffron milk.", 40),
    ("Kulfi Falooda", "dessert", 189, True, 0, "🍨", "Pistachio kulfi with rose syrup, vermicelli and basil seeds.", 30),
    ("Mango Lassi", "beverage", 129, True, 0, "🥭", "Thick Alphonso mango yoghurt drink.", 60),
    ("Masala Chai", "beverage", 79, True, 1, "☕", "Assam tea simmered with ginger and cardamom.", 100),
    ("Fresh Lime Soda", "beverage", 99, True, 0, "🍋", "Sweet, salted or mixed - your pick.", 80),
    ("Filter Coffee", "beverage", 89, True, 0, "☕", "South-Indian decoction with frothed milk.", 70),
]


class Command(BaseCommand):
    help = "Create demo users, menu, tables, stock and a fortnight of sales history."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="wipe restaurant data first")

    def handle(self, *args, **opts):
        random.seed(7)
        if opts["reset"]:
            for m in (Bill, OrderItem, Order, Inventory, MenuItem, RestaurantTable, Customer):
                m.objects.all().delete()
        self._users()
        if MenuItem.objects.exists():
            self.stdout.write("Menu already present - skipping data (use --reset to rebuild).")
            return
        for i in range(1, 8):
            cap = 2 if i <= 4 else 4
            RestaurantTable.objects.create(table_number=f"T{i}", capacity=cap)
        items = []
        for name, cat, price, veg, spice, emoji, desc, stock in MENU:
            m = MenuItem.objects.create(item_name=name, category=cat, price=price, is_vegetarian=veg,
                                        spice_level=spice, image_emoji=emoji, description=desc)
            Inventory.objects.create(name=name, item=m, stock_level=stock, low_stock_threshold=10)
            items.append(m)
        # a couple of items running low so the alert system has something to show
        for n in ("Goan Prawn Curry", "Amritsari Fish Fry", "Lamb Rogan Josh"):
            Inventory.objects.filter(name=n).update(stock_level=random.randint(3, 8))
        self._history(items)
        self.stdout.write(self.style.SUCCESS("Demo data ready."))
        self.stdout.write("Logins -> manager/manager123 | staff/staff123 | customer/customer123")

    def _users(self):
        spec = [("manager", "manager123", Profile.MANAGER, True), ("staff", "staff123", Profile.STAFF, False),
                ("customer", "customer123", Profile.CUSTOMER, False)]
        for username, pwd, role, su in spec:
            u, created = User.objects.get_or_create(username=username, defaults={
                "first_name": username.title(), "is_staff": su, "is_superuser": su})
            if created:
                u.set_password(pwd)
                u.save()
            Profile.objects.update_or_create(user=u, defaults={"role": role})

    def _history(self, items):
        names = ["Aarav", "Diya", "Kabir", "Meera", "Rohan", "Ishita", "Vihaan", "Anaya"]
        weights = [8 if i.category == "main" else 4 for i in items]
        weights[5] *= 3    # butter chicken is the hit
        weights[10] *= 2.5  # biryani too
        now = timezone.now()
        for d in range(13, -1, -1):
            n_orders = random.randint(9, 16) + (6 if (now - timedelta(days=d)).weekday() >= 4 else 0)
            for _ in range(n_orders):
                cust = Customer.objects.create(first_name=random.choice(names))
                o = Order.objects.create(customer=cust, order_type=random.choice(["dine_in", "dine_in", "takeaway"]))
                when = (now - timedelta(days=d)).replace(hour=random.randint(12, 22), minute=random.randint(0, 59))
                for item in set(random.choices(items, weights, k=random.randint(2, 5))):
                    OrderItem.objects.create(order=o, item=item, quantity=random.randint(1, 3), price_at_order=item.price)
                o.recalculate_total()
                bill = billing.generate_bill(o, payment_method=random.choice(["cash", "card", "upi", "upi"]))
                Order.objects.filter(pk=o.pk).update(order_date=when)
                Bill.objects.filter(pk=bill.pk).update(bill_date=when)
