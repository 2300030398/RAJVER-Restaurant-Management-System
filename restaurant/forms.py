from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.forms import UserCreationForm

from .models import Inventory, MenuItem


class RegisterForm(UserCreationForm):
    first_name = forms.CharField(max_length=50, label="First name")
    last_name = forms.CharField(max_length=50, required=False, label="Last name")
    email = forms.EmailField(required=False)
    phone = forms.CharField(max_length=20, required=False, label="Phone")

    class Meta:
        model = User
        fields = ("username", "first_name", "last_name", "email", "phone")

    def save(self, commit=True):
        user = super().save(commit=commit)
        if commit:
            user.profile.phone = self.cleaned_data["phone"]
            user.profile.save()
        return user


class MenuItemForm(forms.ModelForm):
    stock = forms.IntegerField(
        required=False, min_value=0, label="Stock on hand",
        help_text="Leave empty if this item isn't stock-tracked.",
    )
    low_stock_threshold = forms.IntegerField(required=False, min_value=0, initial=10, label="Low-stock alert at")

    class Meta:
        model = MenuItem
        fields = ["item_name", "category", "price", "description", "is_vegetarian",
                  "spice_level", "image_emoji", "is_available"]
        labels = {"item_name": "Dish name", "is_vegetarian": "Vegetarian", "spice_level": "Spice level (0-3)",
                  "image_emoji": "Emoji", "is_available": "Available to order"}
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        inv = getattr(self.instance, "inventory", None) if self.instance.pk else None
        if inv:
            self.fields["stock"].initial = inv.stock_level
            self.fields["low_stock_threshold"].initial = inv.low_stock_threshold

    def clean_price(self):
        p = self.cleaned_data["price"]
        if p <= 0:
            raise forms.ValidationError("Price must be greater than zero.")
        return p

    def clean_spice_level(self):
        s = self.cleaned_data["spice_level"]
        if s > 3:
            raise forms.ValidationError("Spice level is 0 to 3.")
        return s

    def save(self, commit=True):
        item = super().save(commit)
        stock = self.cleaned_data.get("stock")
        if commit and stock is not None:
            Inventory.objects.update_or_create(
                item=item,
                defaults={"name": item.item_name, "stock_level": stock,
                          "low_stock_threshold": self.cleaned_data.get("low_stock_threshold") or 10},
            )
        return item


class InventoryForm(forms.ModelForm):
    class Meta:
        model = Inventory
        fields = ["name", "unit", "stock_level", "low_stock_threshold", "item"]
        labels = {"stock_level": "Stock", "low_stock_threshold": "Alert at", "item": "Linked menu item"}
