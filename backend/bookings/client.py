from datetime import datetime
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from . import service
from .models import Booking


class Reservation(forms.Form):
    start = forms.DateTimeField()
    end = forms.DateTimeField()
    expected = forms.DecimalField(max_digits=12, decimal_places=2, min_value=0)


def mine():
    return redirect("dashboard", role="client")


@login_required
@require_POST
def create(request, pk):
    if request.user.role_id != "client":
        return HttpResponseForbidden()
    form = Reservation(request.POST)
    if not form.is_valid() or pk > 9223372036854775807:
        messages.error(request, "Проверьте выбранное время и стоимость.")
        return redirect("catalog")
    try:
        b = service.reserve(request.user, pk, **form.cleaned_data)
    except service.Refused as exc:
        messages.error(request, str(exc))
    except IntegrityError as exc:
        if getattr(exc.__cause__, "sqlstate", None) != "23P01":
            raise
        messages.error(request, "Интервал уже занят. Выберите другое время.")
    else:
        messages.success(request, f"Заявка № {b.pk} отправлена." if b.status_id=="pending"
                         else f"Бронь № {b.pk} подтверждена.")
        return mine()
    return redirect("catalog")


@login_required
@require_POST
def cancel(request, pk):
    if request.user.role_id != "client" or pk > 9223372036854775807:
        return HttpResponseForbidden()
    try:
        messages.info(request, service.cancel(request.user, pk))
    except service.Refused as exc:
        messages.error(request, str(exc))
    return mine()


def history(request):
    service.expire_due()
    now = timezone.now()
    rows = list(Booking.objects.filter(client=request.user).select_related("resource","status")
                .prefetch_related("events__status","events__actor").order_by("-created_at"))
    for b in rows:
        b.pending = b.status_id == "pending"
        b.due = service.deadline(b) if b.pending else None
        b.can_cancel = b.starts_at > now and b.status_id in ("pending","confirmed")
        b.log = sorted(b.events.all(), key=lambda e:(e.occurred_at,e.pk))
    return render(request,"bookings/history.html",dict(title="Мои бронирования",rows=rows))
