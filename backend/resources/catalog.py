from collections import defaultdict
from datetime import timedelta
from pathlib import Path
from django import forms
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q, prefetch_related_objects
from django.http import FileResponse, Http404, HttpResponseForbidden
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import cache_control, never_cache
from django.views.decorators.http import require_safe
from bookings.models import Booking
from tariffs.models import TariffVersion
from tariffs.pricing import quote
from .models import Resource, ResourceOutage, EquipmentType

PHOTOS = Path(__file__).with_name("photos")
KINDS = [("", "Все"), ("desk", "Рабочие места"), ("meeting_room", "Переговорные"), ("extra", "Оборудование")]


@cache_control(public=True, max_age=86400)
def photo(request, number):
    path = PHOTOS / f"{number}.jpg"
    if not path.is_file():
        raise Http404
    return FileResponse(path.open("rb"), content_type="image/jpeg")


class Search(forms.Form):
    start = forms.DateTimeField(input_formats=["%Y-%m-%dT%H:%M"])
    end = forms.DateTimeField(input_formats=["%Y-%m-%dT%H:%M"])
    seats = forms.IntegerField(min_value=1, required=False)
    limit = forms.DecimalField(min_value=0, decimal_places=2, max_digits=12, required=False)
    zone = forms.CharField(max_length=100, required=False)
    kind = forms.ChoiceField(choices=KINDS, required=False)
    equipment = forms.MultipleChoiceField(required=False)
    auto = forms.BooleanField(required=False)
    q = forms.CharField(max_length=100, required=False)

    def clean(self):
        data = super().clean()
        if 'start' in data and 'end' in data:
            if data['start'] < timezone.now():
                raise forms.ValidationError("Выберите время начала в будущем.")
            if data['end'] <= data['start']:
                raise forms.ValidationError("Окончание должно быть позже начала.")
        return data


def available(data):
    now = timezone.now()
    start, end = data["start"], data["end"]
    overlap = dict(starts_at__lt=end, ends_at__gt=start)
    blocked = Booking.objects.filter(**overlap).filter(
        Q(status_id__in=["confirmed", "access_granted"]) |
        Q(status_id="pending", starts_at__gt=now, created_at__gt=now-timedelta(minutes=30)))
    outages = ResourceOutage.objects.filter(**overlap)
    query = Resource.objects.filter(archived_at=None, capacity__gte=data["seats"] or 1)
    query = query.exclude(pk__in=blocked.values("resource_id")).exclude(pk__in=outages.values("resource_id"))
    if data["kind"]:
        query = query.filter(type_id=data["kind"])
    if data["zone"]:
        query = query.filter(zone=data["zone"])
    if data["auto"]:
        query = query.filter(requires_approval=False)
    for code in data["equipment"]:
        query = query.filter(equipment__equipment_code=code)
    term = data["q"].casefold()
    candidates = [r for r in query.order_by("resource_code")
                  if term in f"{r.name} {r.resource_code}".casefold()]
    rates = defaultdict(list)
    versions = TariffVersion.objects.filter(
        resource_id__in=[r.pk for r in candidates], valid_from__lt=end,
        valid_until__gt=start, published_at__lte=now,
    ).values_list("pk", "resource_id", "valid_from", "valid_until",
                  "published_at", "hourly_rate", named=True)
    for rate in versions:
        rates[rate.resource_id].append(rate)
    cards, missing = [], 0
    # Price and tariff coverage affect membership, so they precede pagination.
    for r in candidates:
        r.parts = quote(start, end, rates[r.pk])
        if not r.parts:
            missing += 1
            continue
        r.total = sum(p["price"] for p in r.parts)
        if data["limit"] is not None and r.total > data["limit"]:
            continue
        cards.append(r)
    first = ["B-01","M-01","C-01","M-05","A-01","E-01","M-02","B-02","M-08"]
    cards.sort(key=lambda r: first.index(r.resource_code) if r.resource_code in first else len(first))
    return cards, missing


def prepare_page(cards):
    prefetch_related_objects(cards, "equipment")
    for r in cards:
        r.features = ", ".join(sorted(e.name for e in r.equipment.all()))
        key = r.resource_code
        r.photo = {"A":26,"B":9,"C":13,"E":16 if "проектор" in r.name else 14}.get(key[:1], 5)
        if key.startswith("M-"):
            r.photo = {"M-01":10,"M-02":3,"M-03":2,"M-04":1,"M-05":18,"M-06":10,
                       "M-07":3,"M-08":18,"M-09":2}.get(key, 1)


@never_cache
@login_required
@require_safe
def index(request):
    if request.user.role_id != "client":
        return HttpResponseForbidden("Каталог доступен клиентам.")
    start = (timezone.localtime()+timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
    fmt = "%Y-%m-%dT%H:%M"
    params = request.GET.copy()
    params.setdefault("start", start.strftime(fmt))
    params.setdefault("end", (start+timedelta(hours=2)).strftime(fmt))
    equipment = list(EquipmentType.objects.order_by("name"))
    form = Search(params)
    form.fields["equipment"].choices = [(e.pk,e.name) for e in equipment]
    cards, missing, error = [], 0, ""
    if form.is_valid():
        cards, missing = available(form.cleaned_data)
    else:
        error = next(iter(form.non_field_errors()), "Проверьте даты, количество мест и стоимость.")
    page = Paginator(cards, 12).get_page(params.get("page"))
    prepare_page(page.object_list)
    params.pop("page", None)
    zones = Resource.objects.filter(archived_at=None).values_list("zone", flat=True).distinct().order_by("zone")
    return render(request,"resources/catalog.html",dict(
        title="Найти место", cards=page.object_list, page=page, query=params.urlencode(),
        missing=missing, error=error, f=params,
        selected=params.getlist("equipment"), kinds=KINDS, equipment=equipment, zones=zones))
