from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import Account
from resources.models import Resource, ResourceEquipment
from tariffs.models import TariffVersion


def catalog():
    for prefix, count, label, zone, rate in (
        ("A", 20, "Рабочее место", "Открытый зал", 200),
        ("B", 10, "Место у окна", "Панорамная зона", 300),
        ("C", 5, "Кабинет", "Тихая зона", 500),
    ):
        for index in range(1, count + 1):
            code = f"{prefix}-{index:02}"
            yield code, f"{label} {code}", "desk", zone, 1, False, rate, ("display",) if prefix != "A" else ()

    for index, name in enumerate(("Север", "Осло", "Восток", "Маяк", "Панорама", "Горизонт", "Берлин", "Атриум", "Форум"), 1):
        capacity, rate = (4, 700) if index <= 4 else (10, 1200) if index <= 7 else (30, 2000)
        label = "Переговорная" if index <= 7 else "Конференц-зал"
        equipment = ("whiteboard", "projector" if index >= 5 else "display")
        yield f"M-{index:02}", f"{label} «{name}»", "meeting_room", "Второй этаж", capacity, index >= 5, rate, equipment

    for index in range(1, 7):
        name = "Мобильный проектор" if index <= 3 else "Переносной дисплей"
        yield f"E-{index:02}", f"{name} №{index}", "extra", "Пункт выдачи", 1, False, 150, ()


class Command(BaseCommand):
    help = "Добавить демонстрационный каталог без изменения существующих ресурсов"

    @transaction.atomic
    def handle(self, *args, **kwargs):
        owner = Account.objects.get(email="owner@coworkinghub.test", role_id="owner_admin", archived_at=None)
        manager = Account.objects.get(email="manager@coworkinghub.test", role_id="manager", archived_at=None)
        tz = ZoneInfo("Europe/Moscow")
        today = datetime.combine(timezone.localdate(timezone=tz), time.min, tz)
        split = today + timedelta(days=1, hours=13)
        end = today + timedelta(days=365)
        added = 0
        for code, name, kind, zone, capacity, approval, rate, equipment in catalog():
            item, created = Resource.objects.get_or_create(
                resource_code=code,
                defaults=dict(name=name, type_id=kind, zone=zone, capacity=capacity,
                              requires_approval=approval),
            )
            if not created:
                if item.name != name or item.type_id != kind:
                    raise CommandError(f"Код {code} уже занят другим ресурсом")
                continue
            added += 1
            for key in equipment:
                ResourceEquipment.objects.create(resource=item, equipment_id=key)
            # M-01 демонстрирует однократную смену ставки завтра в 13:00.
            windows = [(today, split, 600), (split, end, 900)] if code == "M-01" else [(today, end, rate)]
            for start, finish, price in windows:
                TariffVersion.objects.create(
                    resource=item, approved_by=owner, published_by=manager,
                    valid_from=start, valid_until=finish, hourly_rate=price,
                )
        self.stdout.write(f"Добавлено ресурсов: {added}")
        self.stdout.write(f"Всего ресурсов: {Resource.objects.count()}, версий тарифов: {TariffVersion.objects.count()}")
        for t in TariffVersion.objects.filter(resource__resource_code="M-01").order_by("valid_from"):
            self.stdout.write(f"Север с {t.valid_from.astimezone(tz):%d.%m.%Y %H:%M} МСК — {t.hourly_rate} руб./ч")
