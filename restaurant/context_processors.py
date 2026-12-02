from django.conf import settings

from .ai import gemini
from .permissions import is_staff_role, role_of


def globals(request):
    ctx = {
        "RESTAURANT_NAME": settings.RESTAURANT_NAME,
        "CUR": settings.CURRENCY_SYMBOL,
        "role": role_of(request.user),
        "is_staff_role": is_staff_role(request.user),
        "ai_live": gemini.is_configured(),
        "debug_demo": settings.DEBUG,
    }
    if ctx["is_staff_role"]:
        from .services import inventory
        ctx["low_stock_count"] = len(inventory.low_stock_items())
    return ctx
