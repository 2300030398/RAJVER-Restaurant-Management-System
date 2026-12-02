from django.contrib import admin

from . import models

for m in (models.Profile, models.Customer, models.RestaurantTable, models.Reservation,
          models.MenuItem, models.Inventory, models.Order, models.OrderItem, models.Bill):
    admin.site.register(m)
