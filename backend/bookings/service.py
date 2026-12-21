from datetime import timedelta
from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone
from resources.models import Resource, ResourceOutage
from tariffs.models import TariffVersion
from tariffs.pricing import quote
from .models import Booking, BookingEvent, BookingPriceSegment


class Refused(Exception):
    pass


def deadline(b):
    return min(b.starts_at, b.created_at + timedelta(minutes=30))


def lock_resource(pk):
    # All writers use the same transaction-scoped lock, including the expiry job.
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s::bigint)", [pk])


def transition(b, status, actor, now, reason=None):
    b.status_id = status
    b.save(update_fields=["status"])
    BookingEvent.objects.create(booking=b, status_id=status, actor=actor,
                                occurred_at=now, reason=reason)


def due(now):
    return Booking.objects.filter(status_id="pending").filter(
        Q(starts_at__lte=now) | Q(created_at__lte=now-timedelta(minutes=30)))


def expire_locked(pk, now):
    for b in due(now).filter(resource_id=pk).select_for_update():
        transition(b, "expired", None, now, "Срок подтверждения истёк")


def expire_due():
    for pk in due(timezone.now()).values_list("resource_id", flat=True).distinct():
        with transaction.atomic():
            lock_resource(pk)
            expire_locked(pk, timezone.now())


@transaction.atomic
def reserve(client, pk, start, end, expected):
    lock_resource(pk)
    now = timezone.now()
    if start < now or end <= start:
        raise Refused("Проверьте время начала и окончания.")
    item = Resource.objects.filter(pk=pk, archived_at=None).first()
    if not item:
        raise Refused("Ресурс недоступен.")
    expire_locked(pk, now)
    overlap = dict(resource_id=pk, starts_at__lt=end, ends_at__gt=start)
    if ResourceOutage.objects.filter(**overlap).exists():
        raise Refused("В это время ресурс неисправен.")
    if Booking.objects.filter(**overlap, status_id__in=Booking.HOLDING).exists():
        raise Refused("Это время уже занято. Выберите другой интервал.")
    rates = TariffVersion.objects.filter(resource_id=pk, published_at__lte=now,
                                          valid_from__lt=end, valid_until__gt=start)
    parts = quote(start, end, list(rates))
    if not parts:
        raise Refused("На часть периода нет тарифа. Рассчитать цену невозможно.")
    total = sum(p["price"] for p in parts)
    if total != expected or total >= 10**10:
        raise Refused("Стоимость изменилась или превышает лимит. Повторите поиск.")
    status = "pending" if item.requires_approval else "confirmed"
    b = Booking.objects.create(resource=item, client=client, status_id=status,
                               starts_at=start, ends_at=end, created_at=now, agreed_total=total)
    for p in parts:
        BookingPriceSegment.objects.create(booking=b, tariff=p["rate"],
                                            starts_at=p["start"], ends_at=p["end"])
    BookingEvent.objects.create(booking=b, status_id=status, actor=client, occurred_at=now)
    return b


@transaction.atomic
def cancel(client, pk):
    resource = Booking.objects.filter(pk=pk, client=client).values_list("resource_id", flat=True).first()
    if resource is None:
        raise Refused("Бронь недоступна.")
    lock_resource(resource)
    b = Booking.objects.select_for_update().get(pk=pk, client=client)
    now = timezone.now()
    if b.status_id == "pending" and deadline(b) <= now:
        transition(b, "expired", None, now, "Срок подтверждения истёк")
        return "Срок заявки уже истёк."
    if now >= b.starts_at:
        raise Refused("Бронь уже началась. Обратитесь к администратору.")
    if b.status_id not in ("pending", "confirmed"):
        raise Refused("Эту бронь уже нельзя отменить.")
    transition(b, "cancelled", client, now)
    return f"Бронь № {pk} отменена. Время снова свободно."
