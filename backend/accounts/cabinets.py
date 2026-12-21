from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache

from django.contrib import messages
from django.views.decorators.http import require_POST
from bookings import owner
from bookings.service import Refused
from resources import maintenance
from tariffs import publication

MODULES = {"owner_admin": owner, "technician": maintenance, "manager": publication}
ACTIONS = {"approve": "owner_admin", "reject": "owner_admin", "access": "owner_admin",
           "fault": "technician", "restore": "technician", "publish": "manager"}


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
    now = timezone.localtime()
    return render(request, "accounts/staff.html", dict(
        title=TITLES[role], role=role, now=now, **MODULES[role].context()))


@login_required
@require_POST
def action(request, name, pk):
    role = request.user.role_id
    if role != ACTIONS.get(name) or not 0 < pk < 2**63:
        return HttpResponseForbidden("Недостаточно прав.")
    try:
        result = MODULES[role].process(request.user, pk, name, request.POST)
    except Refused as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, result)
    return redirect("dashboard", role=role)
