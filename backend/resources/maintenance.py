from django import forms
from django.db import transaction
from django.utils import timezone
from bookings.service import lock_resource, Refused
from .models import Resource, ResourceOutage


class Fault(forms.Form):
    start = forms.DateTimeField()
    end = forms.DateTimeField()
    reason = forms.CharField(max_length=500)


@transaction.atomic
def process(user, pk, action, data):
    if user.role_id != "technician":
        raise Refused("Нет доступа.")
    if action == "restore":
        key = ResourceOutage.objects.filter(pk=pk).values_list("resource_id", flat=True).first()
        if not key:
            raise Refused("Запись не найдена.")
        lock_resource(key)
        o = ResourceOutage.objects.get(pk=pk)
        now = timezone.now()
        if not o.starts_at < now < o.ends_at:
            raise Refused("Восстановление возможно только во время неисправности.")
        o.ends_at = now
        o.save(update_fields=["ends_at"])
        return "Восстановление зафиксировано."
    form = Fault(data)
    if action != "fault" or not form.is_valid():
        raise Refused("Укажите период и причину до 500 символов.")
    d = form.cleaned_data
    lock_resource(pk)
    if not Resource.objects.filter(pk=pk, archived_at=None).exists():
        raise Refused("Ресурс недоступен.")
    if d["end"] <= max(d["start"], timezone.now()):
        raise Refused("Окончание должно быть позже начала и текущего времени.")
    if ResourceOutage.objects.filter(resource_id=pk, starts_at__lt=d["end"], ends_at__gt=d["start"]).exists():
        raise Refused("Уже зарегистрирована неисправность на это время.")
    ResourceOutage.objects.create(resource_id=pk, reported_by=user, starts_at=d["start"],
                                  ends_at=d["end"], reason=d["reason"])
    return "Период недоступности сохранён. Существующие брони сохранены."


def context():
    now = timezone.now()
    rows = list(Resource.objects.filter(archived_at=None).prefetch_related("outages").order_by("resource_code"))
    for r in rows:
        r.active = None
        r.planned, r.past = [], []
        for o in sorted(r.outages.all(), key=lambda o:o.starts_at, reverse=True):
            if o.ends_at <= now:
                r.past.append(o)
            elif o.starts_at > now:
                r.planned.append(o)
            else:
                r.active = o
    return dict(rows=rows, broken=sum(bool(r.active) for r in rows))
