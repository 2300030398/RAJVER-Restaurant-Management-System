import json
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone

from .ai import gemini
from .models import Customer, Inventory, MenuItem, Order, Profile, Reservation, RestaurantTable
from .services import billing, orders, reservations
from .services.exceptions import ServiceError


def make_user(name, role):
    u = User.objects.create_user(name, password="pw12345!x", first_name=name.title())
    Profile.objects.filter(user=u).update(role=role)
    return u


def next_slot(hour=19, days=2):
    d = timezone.localtime() + timedelta(days=days)
    return d.replace(hour=hour, minute=0, second=0, microsecond=0)


class BaseData(TestCase):
    def setUp(self):
        self.t2 = RestaurantTable.objects.create(table_number="T1", capacity=2)
        self.t4 = RestaurantTable.objects.create(table_number="T2", capacity=4)
        self.naan = MenuItem.objects.create(item_name="Naan", price=Decimal("70"), category="bread")
        self.curry = MenuItem.objects.create(item_name="Curry", price=Decimal("300"), is_vegetarian=False, spice_level=2)
        self.inv = Inventory.objects.create(name="Naan", item=self.naan, stock_level=5, low_stock_threshold=2)
        self.cust = Customer.objects.create(first_name="Asha")


class OrderServiceTests(BaseData):
    def lines(self, naan=2, curry=1):
        return [{"item_id": self.naan.pk, "quantity": naan}, {"item_id": self.curry.pk, "quantity": curry}]

    def test_total_and_price_snapshot(self):
        o = orders.place_order(customer=self.cust, lines=self.lines())
        self.assertEqual(o.total_amount, Decimal("440.00"))
        self.naan.price = Decimal("99"); self.naan.save()
        o.recalculate_total()
        self.assertEqual(o.total_amount, Decimal("440.00"))  # price_at_order is frozen

    def test_stock_decrements_and_blocks_oversell(self):
        orders.place_order(customer=self.cust, lines=self.lines(naan=3))
        self.inv.refresh_from_db(); self.assertEqual(self.inv.stock_level, 2)
        with self.assertRaises(ServiceError):
            orders.place_order(customer=self.cust, lines=self.lines(naan=3))
        self.inv.refresh_from_db(); self.assertEqual(self.inv.stock_level, 2)  # rolled back
        self.assertEqual(Order.objects.count(), 1)

    def test_modify_restores_and_reapplies_stock(self):
        o = orders.place_order(customer=self.cust, lines=self.lines(naan=3))
        orders.modify_order(o, self.lines(naan=1, curry=2))
        o.refresh_from_db(); self.inv.refresh_from_db()
        self.assertEqual(self.inv.stock_level, 4)
        self.assertEqual(o.total_amount, Decimal("670.00"))

    def test_cancel_restores_stock_and_frees_table(self):
        o = orders.place_order(customer=self.cust, lines=self.lines(), table_id=self.t2.pk)
        self.t2.refresh_from_db(); self.assertEqual(self.t2.status, "occupied")
        orders.cancel_order(o)
        self.inv.refresh_from_db(); self.t2.refresh_from_db()
        self.assertEqual(self.inv.stock_level, 5); self.assertEqual(self.t2.status, "available")

    def test_cannot_modify_ready_order(self):
        o = orders.place_order(customer=self.cust, lines=self.lines())
        orders.update_status(o, "ready")
        with self.assertRaises(ServiceError):
            orders.modify_order(o, self.lines())

    def test_validation(self):
        for bad in ([], [{"item_id": self.naan.pk, "quantity": 0}], [{"item_id": "x", "quantity": 1}],
                    [{"item_id": self.naan.pk, "quantity": 999}]):
            with self.assertRaises(ServiceError):
                orders.place_order(customer=self.cust, lines=bad)
        self.curry.is_available = False; self.curry.save()
        with self.assertRaises(ServiceError):
            orders.place_order(customer=self.cust, lines=self.lines())


class BillingTests(BaseData):
    def test_gst_discount_and_paid(self):
        o = orders.place_order(customer=self.cust, lines=[{"item_id": self.curry.pk, "quantity": 2}], table_id=self.t2.pk)
        b = billing.generate_bill(o, discount_percent=10)
        self.assertEqual((b.subtotal, b.discount, b.tax, b.amount),
                         (Decimal("600.00"), Decimal("60.00"), Decimal("27.00"), Decimal("567.00")))
        o.refresh_from_db(); self.t2.refresh_from_db()
        self.assertEqual(o.status, "paid"); self.assertEqual(self.t2.status, "available")
        self.assertTrue(hasattr(o, "exit_pass"))
        self.assertEqual(o.customer.loyalty.visits, 1)
        self.assertEqual(billing.generate_bill(o).pk, b.pk)  # idempotent

    def test_rejects_bad_discount_and_cancelled(self):
        o = orders.place_order(customer=self.cust, lines=[{"item_id": self.curry.pk, "quantity": 1}])
        with self.assertRaises(ServiceError):
            billing.generate_bill(o, discount_percent=150)
        orders.cancel_order(o)
        with self.assertRaises(ServiceError):
            billing.generate_bill(o)


class ReservationTests(BaseData):
    def test_picks_smallest_fitting_table_and_blocks_overlap(self):
        when = next_slot()
        r1 = reservations.book_table(customer=self.cust, when=when, guests=2)
        self.assertEqual(r1.table, self.t2)
        r2 = reservations.book_table(customer=self.cust, when=when + timedelta(minutes=30), guests=2)
        self.assertEqual(r2.table, self.t4)  # t2 busy -> next size up
        with self.assertRaises(ServiceError):
            reservations.book_table(customer=self.cust, when=when + timedelta(minutes=30), guests=2)
        # after the 90 minute window the small table is free again
        r3 = reservations.book_table(customer=self.cust, when=when + timedelta(minutes=95), guests=2)
        self.assertEqual(r3.table, self.t2)

    def test_rules(self):
        with self.assertRaises(ServiceError):  # past
            reservations.book_table(customer=self.cust, when=timezone.now() - timedelta(hours=1), guests=2)
        with self.assertRaises(ServiceError):  # after hours
            reservations.book_table(customer=self.cust, when=next_slot(hour=3), guests=2)
        with self.assertRaises(ServiceError):  # too many guests for any table
            reservations.book_table(customer=self.cust, when=next_slot(), guests=9)

    def test_modify_and_cancel_free_table(self):
        when = next_slot()
        r = reservations.book_table(customer=self.cust, when=when, guests=2)
        reservations.modify_reservation(r, when=when + timedelta(hours=1), guests=3)
        r.refresh_from_db(); self.assertEqual(r.table, self.t4)
        reservations.set_status(r, Reservation.CANCELLED)
        self.assertTrue(reservations.available_tables(when, 3).filter(pk=self.t4.pk).exists())


class SecurityAndApiTests(BaseData):
    def setUp(self):
        super().setUp()
        self.customer = make_user("cu", Profile.CUSTOMER)
        self.staff = make_user("st", Profile.STAFF)
        self.manager = make_user("mg", Profile.MANAGER)

    def post(self, url, data):
        return self.client.post(url, json.dumps(data), content_type="application/json")

    def test_anonymous_redirected_from_portals(self):
        for url in ("/staff/orders/", "/manage/reports/", "/orders/", "/reservations/"):
            self.assertEqual(self.client.get(url).status_code, 302, url)

    def test_role_gates(self):
        self.client.force_login(self.customer)
        for url in ("/staff/orders/", "/staff/inventory/", "/manage/menu/", "/manage/reports/"):
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get("/staff/orders/").status_code, 200)
        self.assertEqual(self.client.get("/manage/menu/").status_code, 403)
        self.client.force_login(self.manager)
        for url in ("/manage/menu/", "/manage/reports/", "/staff/orders/", "/staff/inventory/"):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_customer_cannot_use_staff_or_manager_api(self):
        self.client.force_login(self.customer)
        o = orders.place_order(customer=self.cust, lines=[{"item_id": self.naan.pk, "quantity": 1}])
        self.assertEqual(self.post(f"/api/orders/{o.pk}/status/", {"status": "ready"}).status_code, 403)
        self.assertEqual(self.post("/api/ai/insights/", {}).status_code, 403)
        self.assertEqual(self.post("/api/ai/describe/", {"name": "x"}).status_code, 403)
        self.assertEqual(self.post(f"/api/inventory/{self.inv.pk}/", {"delta": 5}).status_code, 403)

    def test_customer_cannot_touch_someone_elses_order(self):
        o = orders.place_order(customer=self.cust, lines=[{"item_id": self.naan.pk, "quantity": 1}])
        self.client.force_login(self.customer)
        self.assertEqual(self.post(f"/api/orders/{o.pk}/cancel/", {}).status_code, 403)
        self.assertEqual(self.post(f"/api/orders/{o.pk}/modify/", {"lines": []}).status_code, 403)

    def test_end_to_end_customer_order_then_staff_flow(self):
        self.client.force_login(self.customer)
        r = self.post("/api/orders/", {"lines": [{"item_id": self.curry.pk, "quantity": 2}], "order_type": "takeaway"})
        self.assertEqual(r.status_code, 201); oid = r.json()["id"]
        self.assertEqual(self.client.get("/orders/").status_code, 200)
        self.assertEqual(self.client.get(f"/orders/{oid}/edit/").status_code, 200)
        self.client.force_login(self.staff)
        for s in ("preparing", "ready", "served"):
            self.assertEqual(self.post(f"/api/orders/{oid}/status/", {"status": s}).status_code, 200)
        self.assertEqual(self.post(f"/api/orders/{oid}/status/", {"status": "paid"}).status_code, 400)
        resp = self.client.post(f"/staff/orders/{oid}/bill/", {"discount": "0", "method": "upi"})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Order.objects.get(pk=oid).status, "paid")
        self.assertContains(self.client.get(f"/staff/orders/{oid}/bill/"), "Tax invoice")

    def test_csrf_enforced_on_api(self):
        from django.test import Client
        c = Client(enforce_csrf_checks=True); c.force_login(self.customer)
        self.assertEqual(c.post("/api/orders/", "{}", content_type="application/json").status_code, 403)

    def test_inventory_api_and_negative_guard(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.post(f"/api/inventory/{self.inv.pk}/", {"delta": 10}).json()["stock"], 15)
        self.assertEqual(self.post(f"/api/inventory/{self.inv.pk}/", {"delta": -99}).status_code, 400)

    def test_register_creates_customer_role(self):
        r = self.client.post("/register/", {"username": "newbie", "first_name": "New", "password1": "Zx9!kLm2pq", "password2": "Zx9!kLm2pq"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(User.objects.get(username="newbie").profile.role, "customer")

    def test_menu_delete_hides_when_ordered(self):
        orders.place_order(customer=self.cust, lines=[{"item_id": self.curry.pk, "quantity": 1}])
        self.client.force_login(self.manager)
        self.client.post(f"/manage/menu/{self.curry.pk}/delete/")
        self.curry.refresh_from_db(); self.assertFalse(self.curry.is_available)
        self.client.post(f"/manage/menu/{self.naan.pk}/delete/")
        self.assertFalse(MenuItem.objects.filter(pk=self.naan.pk).exists())


@override_settings(GEMINI_API_KEY="")
class AIFallbackTests(BaseData):
    def test_every_feature_works_without_a_key(self):
        self.assertEqual(gemini.concierge_reply("what are your timings?")["source"], "fallback")
        rec = gemini.recommend(diet="veg", spice="any", budget=None, mood="bread", party=2)
        self.assertEqual(rec["source"], "fallback")
        self.assertTrue(all(p["name"] != "Curry" for p in rec["picks"]))  # curry is non-veg
        self.assertIn("naan", gemini.generate_description("Butter Naan", "bread")["description"].lower())
        self.assertIn("Action:", gemini.business_insights({"daily_sales": [], "popular_items": [], "low_stock": []})["insights"])


@override_settings(GEMINI_API_KEY="test-key")
class AIGeminiPathTests(BaseData):
    def test_uses_gemini_text_and_validates_json_picks(self):
        with mock.patch.object(gemini, "_generate", return_value="Try the naan!"):
            self.assertEqual(gemini.concierge_reply("hi")["source"], "gemini")
        # model hallucinates an id and ignores diet -> both must be filtered out
        bad = json.dumps({"summary": "ok", "picks": [{"id": 9999, "reason": "x"}, {"id": self.curry.pk, "reason": "meat"}, {"id": self.naan.pk, "reason": "bread"}]})
        with mock.patch.object(gemini, "_generate", return_value=bad):
            r = gemini.recommend(diet="veg", spice="any", budget=None, mood="", party=1)
        self.assertEqual([p["id"] for p in r["picks"]], [self.naan.pk]); self.assertEqual(r["source"], "gemini")

    def test_failure_falls_back(self):
        with mock.patch.object(gemini, "_generate", side_effect=gemini.AIUnavailable("quota")):
            self.assertEqual(gemini.concierge_reply("hello")["source"], "fallback")
        with mock.patch.object(gemini, "_generate", return_value="not json"):
            self.assertEqual(gemini.recommend(diet="any", spice="any", budget=None, mood="", party=1)["source"], "fallback")


class AIForecastTests(BaseData):
    def test_forecast_returns_seven_nonnegative_estimates_without_gemini(self):
        result = gemini.sales_forecast([
            {"revenue": 100}, {"revenue": 120}, {"revenue": 140}, {"revenue": 160}
        ])
        self.assertEqual(len(result["forecast"]), 7)
        self.assertTrue(all(row["revenue"] >= 0 for row in result["forecast"]))
        self.assertEqual(result["source"], "fallback")
