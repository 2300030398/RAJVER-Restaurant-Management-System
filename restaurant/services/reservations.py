from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from ..models import Reservation, RestaurantTable
from .exceptions import ServiceError

BLOCKING = [Reservation.CONFIRMED, Reservation.SEATED]


def _validate_slot(when, guests):
    if guests < 1 or guests > 20:
        raise ServiceError("Number of guests must be between 1 and 20.")
    if when <= timezone.now():
        raise ServiceError("Please choose a time in the future.")
    local = timezone.localtime(when)
    if not (settings.OPENING_HOUR <= local.hour < settings.CLOSING_HOUR):
        raise ServiceError(
            f"We are open {settings.OPENING_HOUR}:00 - {settings.CLOSING_HOUR}:00. Pick a time within those hours."
        )


def available_tables(when, guests, exclude_reservation_id=None):
    """Tables with enough seats and no overlapping reservation, smallest fit first."""
    span = timedelta(minutes=settings.RESERVATION_DURATION_MINUTES)
    busy = Reservation.objects.filter(
        status__in=BLOCKING,
        reservation_date_time__gt=when - span,
        reservation_date_time__lt=when + span,
    )
    if exclude_reservation_id:
        busy = busy.exclude(pk=exclude_reservation_id)
    busy_ids = busy.values_list("table_id", flat=True)
    return (
        RestaurantTable.objects.filter(capacity__gte=guests)
        .exclude(pk__in=busy_ids)
        .order_by("capacity", "table_number")
    )


@transaction.atomic
def book_table(*, customer, when, guests, notes=""):
    _validate_slot(when, guests)
    table = available_tables(when, guests).first()
    if not table:
        raise ServiceError("No table is free for that time and party size. Try another slot.")
    return Reservation.objects.create(
        customer=customer, table=table, reservation_date_time=when,
        number_of_guests=guests, notes=notes[:200],
    )


@transaction.atomic
def modify_reservation(reservation, *, when, guests, notes=None):
    if reservation.status != Reservation.CONFIRMED:
        raise ServiceError("Only confirmed reservations can be modified.")
    _validate_slot(when, guests)
    table = available_tables(when, guests, exclude_reservation_id=reservation.pk).first()
    if not table:
        raise ServiceError("No table is free for that new time / party size.")
    reservation.table = table
    reservation.reservation_date_time = when
    reservation.number_of_guests = guests
    if notes is not None:
        reservation.notes = notes[:200]
    reservation.save()
    return reservation


def set_status(reservation, status):
    if status not in {s for s, _ in Reservation.STATUSES}:
        raise ServiceError("Unknown status.")
    reservation.status = status
    reservation.save(update_fields=["status"])
    return reservation


def suggest_slots(date, guests, count=6):
    """Free start times on a given local date (30 min step) - used by the booking UI."""
    tz = timezone.get_current_timezone()
    out = []
    for hour in range(settings.OPENING_HOUR, settings.CLOSING_HOUR):
        for minute in (0, 30):
            when = timezone.make_aware(
                timezone.datetime(date.year, date.month, date.day, hour, minute), tz
            )
            if when > timezone.now() and available_tables(when, guests).exists():
                out.append(when)
    return out
