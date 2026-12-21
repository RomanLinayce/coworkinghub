from django import forms
from django.db import transaction
from django.utils import timezone
from accounts.models import Account
from resources.models import Resource
from bookings.service import lock_resource, Refused
from .models import TariffVersion


class Rate(forms.Form):
    start = forms.DateTimeField()
    end = forms.DateTimeField()
    amount = forms.DecimalField(max_digits=12, decimal_places=2)
    approved = forms.BooleanField()


@transaction.atomic
def process(user, pk, action, data):
    if user.role_id != "manager":
        raise Refused("Нет доступа.")
    form = Rate(data)
    if action != "publish" or not form.is_valid():
        raise Refused("Проверьте период, ставку и отметку о согласовании.")
    d = form.cleaned_data
    lock_resource(pk)
    now = timezone.now()
    if d["amount"] <= 0 or d["end"] <= max(now, d["start"]):
        raise Refused("Нужна положительная ставка и корректная дата окончания в будущем.")
    if not Resource.objects.filter(pk=pk, archived_at=None).exists():
        raise Refused("Ресурс не найден.")
    owners = list(Account.objects.filter(role_id="owner_admin", archived_at=None)[:2])
    if len(owners) != 1:
        raise Refused("Для публикации нужен один действующий владелец площадки.")
    last = TariffVersion.objects.filter(resource_id=pk).order_by("-published_at").first()
    if last and (last.valid_from,last.valid_until,last.hourly_rate)==(d["start"],d["end"],d["amount"]):
        return "Эта версия уже опубликована."
    TariffVersion.objects.create(resource_id=pk, approved_by=owners[0], published_by=user,
                                 valid_from=d["start"],valid_until=d["end"],
                                 published_at=now,hourly_rate=d["amount"])
    return "Тариф опубликован. Стоимость оформленных броней сохранена."


def context():
    now = timezone.now()
    rows = list(Resource.objects.filter(archived_at=None).order_by("resource_code"))
    mapping = {r.pk:r for r in rows}
    for r in rows:
        r.current, r.versions, r.future = None, [], False
    for t in TariffVersion.objects.select_related("published_by","approved_by").order_by("-published_at"):
        r = mapping.get(t.resource_id)
        if r is None or t.published_at > now:
            continue
        r.versions.append(t)
        if t.valid_from > now:
            r.future = True
        if not r.current and t.valid_from <= now < t.valid_until:
            r.current = t
    return dict(rows=rows)
