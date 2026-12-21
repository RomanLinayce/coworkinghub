import time
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from bookings.service import expire_due


class Command(BaseCommand):
    def add_arguments(self, parser):
        parser.add_argument("--loop", action="store_true")

    def handle(self, *args, **options):
        while True:
            close_old_connections()
            expire_due()
            if not options["loop"]:
                break
            time.sleep(5)
