from secrets import token_urlsafe

from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.models import Account, Role


class Command(BaseCommand):
    help = "Создание демонстрационных пользователей CoworkingHub"

    def handle(self, *args, **options):
        users = [
            ("client@coworkinghub.test", "Роман Линейцев", "client"),
            ("owner@coworkinghub.test", "Александр Волков", "owner_admin"),
            ("manager@coworkinghub.test", "Анна Смирнова", "manager"),
            ("tech@coworkinghub.test", "Дмитрий Орлов", "technician"),
        ]

        created = []

        with transaction.atomic():
            for email, name, role_code in users:
                if Account.objects.filter(email__iexact=email).exists():
                    self.stdout.write(f"Уже существует: {email}")
                    continue

                role = Role.objects.get(role_code=role_code)
                password = token_urlsafe(12)

                account = Account(
                    email=email,
                    display_name=name,
                    role=role,
                )

                account.set_password(password)
                account.save()

                created.append((email, password))

        for email, password in created:
            self.stdout.write(
                self.style.SUCCESS(f"{email} | {password}")
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Создано пользователей: {len(created)}"
            )
        )