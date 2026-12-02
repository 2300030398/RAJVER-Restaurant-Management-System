from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse

from .models import Customer, Profile

STAFF_ROLES = (Profile.STAFF, Profile.MANAGER)


def role_of(user):
    if not user.is_authenticated:
        return None
    if user.is_superuser:
        return Profile.MANAGER
    profile = getattr(user, "profile", None)
    return profile.role if profile else Profile.CUSTOMER


def is_staff_role(user):
    return role_of(user) in STAFF_ROLES


def role_required(*roles):
    """Page decorator: redirect anonymous users to login, 403 for the wrong role."""
    def deco(view):
        @wraps(view)
        def wrapper(request, *a, **kw):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if role_of(request.user) not in roles:
                raise PermissionDenied
            return view(request, *a, **kw)
        return wrapper
    return deco


staff_required = role_required(*STAFF_ROLES)
manager_required = role_required(Profile.MANAGER)


def customer_for(user):
    """The Customer row for a logged-in user (created on first use)."""
    c = Customer.objects.filter(user=user).first()
    if not c:
        c = Customer.objects.create(
            user=user, first_name=user.first_name or user.username, last_name=user.last_name,
            email=user.email, phone_number=getattr(getattr(user, "profile", None), "phone", ""),
        )
    return c
