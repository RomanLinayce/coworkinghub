from django.db import transaction
from django.utils import timezone
from resources.models import ResourceOutage
from .models import Booking
from .service import deadline, expire_due, lock_resource, Refused, transition


@transaction.atomic
def process(user, pk, action, data):
    if user.role_id != "owner_admin":
        raise Refused("Нет доступа.")
    resource = Booking.objects.filter(pk=pk).values_list("resource_id", flat=True).first()
    if not resource:
        raise Refused("Бронь не найдена.")
    lock_resource(resource)
    b = Booking.objects.select_for_update().get(pk=pk)
    now = timezone.now()
    if b.status_id == "pending" and now >= deadline(b):
        transition(b, "expired", None, now, "Срок подтверждения истёк")
        return "Срок заявки истёк. Интервал освобождён."
    if action == "access":
        if b.status_id == "access_granted":
            return "Доступ уже предоставлен."
        if b.status_id != "confirmed":
            raise Refused("Предоставить доступ можно только по подтверждённой брони.")
        if not b.starts_at <= now < b.ends_at:
            raise Refused("Доступ разрешён только во время брони.")
        status = "access_granted"
    elif action in ("approve", "reject") and b.status_id == "pending":
        if action == "reject":
            reason = data.get("reason", "").strip()
            if not 1 <= len(reason) <= 500:
                raise Refused("Укажите причину отказа до 500 символов.")
            transition(b, "rejected", user, now, reason)
            return f"Заявка № {pk} отклонена."
        status = "confirmed"
    else:
        raise Refused("Состояние заявки изменилось. Проверьте её статус.")
    if ResourceOutage.objects.filter(resource_id=resource, starts_at__lt=b.ends_at,
                                      ends_at__gt=max(now, b.starts_at)).exists():
        raise Refused("Ресурс недоступен в выбранное время.")
    transition(b, status, user, now)
    return f"Бронь № {pk} подтверждена." if status == "confirmed" else f"Доступ по брони № {pk} предоставлен."


def context():
    expire_due()
    now = timezone.now()
    outages = {}
    for o in ResourceOutage.objects.filter(ends_at__gt=now):
        outages.setdefault(o.resource_id, []).append(o)
    rows = list(Booking.objects.select_related("client", "resource", "status")
                .prefetch_related("events__actor", "events__status").order_by("-created_at"))
    for b in rows:
        b.due = deadline(b) if b.status_id == "pending" else None
        b.faults = [o for o in outages.get(b.resource_id, [])
                    if b.status_id in Booking.HOLDING and o.starts_at < b.ends_at and o.ends_at > b.starts_at]
        b.ready = b.status_id == "confirmed" and b.starts_at <= now < b.ends_at and not b.faults
        b.log = sorted(b.events.all(), key=lambda e:(e.occurred_at,e.pk))
    return dict(rows=rows, pending=sum(bool(b.due) for b in rows),
                affected=sum(bool(b.faults) for b in rows))
