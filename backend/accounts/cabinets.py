from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from bookings.models import Booking
from resources.models import Resource, ResourceOutage
from tariffs.models import TariffVersion

TITLES = {
    "client": "Мои бронирования",
    "owner_admin": "Бронирования площадки",
    "manager": "Тарифы",
    "technician": "Состояние ресурсов",
}


@never_cache
@login_required
def home(request):
    if request.user.role_id == "client":
        return redirect("catalog")
    return redirect("dashboard", role=request.user.role_id)


@never_cache
@login_required
def dashboard(request, role):
    if role not in TITLES or request.user.role_id != role:
        return HttpResponseForbidden("У вас нет доступа к этому кабинету.")
    if role == "client":
        from bookings.client import history
        return history(request)
    if role == "owner_admin":
        from bookings.service import expire_due
        expire_due()
    now = timezone.now()
    rows = []
    if role in ("client", "owner_admin"):
        owner = role == "owner_admin"
        query = Booking.objects.select_related("resource", "status", "client")
        if not owner:
            query = query.filter(client=request.user)
        columns = ["Ресурс", "Клиент" if owner else "Номер", "Время", "Стоимость", "Статус"]
        for b in query.order_by("-created_at"):
            interval = " — ".join(timezone.localtime(t).strftime("%d.%m.%Y %H:%M")
                                  for t in (b.starts_at, b.ends_at))
            rows.append([b.resource.name, b.client.display_name if owner else f"№ {b.pk}",
                         interval, f"{b.agreed_total:.2f} ₽", b.status.name])
    else:
        items = Resource.objects.filter(archived_at=None).order_by("resource_code")
        if role == "manager":
            columns = ["Ресурс", "Код", "Ставка в час", "Действует с"]
            rates = {}
            for t in TariffVersion.objects.filter(valid_from__lte=now, valid_until__gt=now,
                                                   published_at__lte=now).order_by("-published_at"):
                rates.setdefault(t.resource_id, t)
            for item in items:
                rate = rates.get(item.pk)
                rows.append([item.name, item.resource_code,
                             f"{rate.hourly_rate:.2f} ₽" if rate else "Нет тарифа",
                             timezone.localtime(rate.valid_from).strftime("%d.%m.%Y %H:%M") if rate else "—"])
        else:
            columns = ["Ресурс", "Код", "Зона", "Состояние"]
            broken = set(ResourceOutage.objects.filter(starts_at__lte=now, ends_at__gt=now)
                         .values_list("resource_id", flat=True))
            for item in items:
                rows.append([item.name, item.resource_code, item.zone,
                             "Неисправен" if item.pk in broken else "Исправен"])
    return render(request, "accounts/dashboard.html", dict(
        title=TITLES[role], role=role, columns=columns, rows=rows, now=now))
