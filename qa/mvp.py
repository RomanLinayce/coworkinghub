"""Integration suite for a disposable database initialized by qa/run.sh."""
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from itertools import count
from threading import Barrier
from unittest.mock import patch

import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.auth', 'django.contrib.contenttypes',
                    'django.contrib.sessions', 'accounts', 'resources', 'tariffs', 'bookings'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.postgresql', 'NAME': 'hub_qa',
                           'USER': 'coworking_app', 'PASSWORD': 'qa-only', 'HOST': 'qa-db', 'PORT': 5432}},
    DEFAULT_AUTO_FIELD='django.db.models.BigAutoField', SECRET_KEY='isolated-tests-only',
    ROOT_URLCONF='config.urls', LOGIN_URL='/login/', LOGIN_REDIRECT_URL='/',
    ALLOWED_HOSTS=['testserver'], AUTH_USER_MODEL='accounts.Account',
    MIDDLEWARE=['django.contrib.sessions.middleware.SessionMiddleware',
                'django.middleware.csrf.CsrfViewMiddleware',
                'django.contrib.auth.middleware.AuthenticationMiddleware',
                'django.contrib.messages.middleware.MessageMiddleware'],
    TEMPLATES=[dict(BACKEND='django.template.backends.django.DjangoTemplates', APP_DIRS=True,
                    OPTIONS={'context_processors': ['django.contrib.auth.context_processors.auth',
                                                     'django.contrib.messages.context_processors.messages']})],
    TIME_ZONE='Europe/Moscow', USE_TZ=True,
    SESSION_ENGINE='django.contrib.sessions.backends.signed_cookies',
)
django.setup()
from django.db import connection, connections
from django.test import Client
from django.utils import timezone
from accounts.models import Account
from bookings.models import Booking
from bookings.service import reserve, Refused, deadline, expire_due
from resources.models import ResourceOutage
from tariffs.models import TariffVersion

hour = timedelta(hours=1)
minute = timedelta(minutes=1)
days = count(1)


def login(name):
    client = Client()
    client.force_login(Account.objects.get(email=name + '@qa.test'))
    return client


class MVP(unittest.TestCase):
    def setUp(self):
        # Separate dates allow actual commits, including deferred PostgreSQL triggers.
        self.start = (timezone.localtime() + timedelta(days=next(days))).replace(
            hour=12, minute=0, second=0, microsecond=0)
        self.end = self.start + 2 * hour
        self.slot = dict(start=self.start.strftime('%Y-%m-%dT%H:%M'),
                         end=self.end.strftime('%Y-%m-%dT%H:%M'))
        self.u = Account.objects.get(email='client@qa.test')
        self.c = login('client')
        self.owner = login('owner_admin')
        self.tech = login('technician')
        self.manager = login('manager')

    def book(self, pk=1, price=1200):
        return reserve(self.u, pk, self.start, self.end, price)

    def state(self, b, status):
        b.refresh_from_db()
        self.assertEqual(b.status_id, status)
        self.assertEqual(b.events.latest('pk').status_id, status)

    def action(self, client, name, pk, **data):
        response = client.post(f'/staff/{name}/{pk}/', data)
        self.assertEqual(response.status_code, 302)

    def fault(self, pk):
        self.action(self.tech, 'fault', pk, **self.slot, reason='Ремонт экрана')
        return ResourceOutage.objects.get(resource_id=pk, starts_at=self.start)

    def test_US01_search(self):
        response = self.c.get('/catalog/', dict(self.slot, seats=5, equipment='projector',
                                                kind='meeting_room', zone='Этаж 2'))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('Переговорная Панорама', html)
        self.assertNotIn('Стол у окна', html)

    def test_US01_busy_hidden(self):
        self.book()
        html = self.c.get('/catalog/', self.slot).content.decode()
        self.assertNotIn('Стол у окна', html)
        self.assertIn('Переговорная Панорама', html)

    def test_US02_auto(self):
        r = self.c.post('/reserve/1/', dict(self.slot, expected=1200), follow=True)
        self.assertEqual(r.status_code, 200)
        b = Booking.objects.get(starts_at=self.start)
        self.state(b, 'confirmed')
        self.assertEqual((b.agreed_total, b.segments.count(), b.events.count()), (1200, 1, 1))
        self.assertIn('Стол у окна', r.content.decode())

    def test_US02_intervals(self):
        for start, end in [(self.start, self.start), (self.end, self.start),
                           (timezone.now() - hour, timezone.now() + hour)]:
            with self.assertRaisesRegex(Refused, 'время начала'):
                reserve(self.u, 1, start, end, 1200)

    def test_US02_wrong_price(self):
        self.c.post('/reserve/1/', dict(self.slot, expected=1))
        self.assertFalse(Booking.objects.filter(starts_at=self.start).exists())

    def test_US02_no_tariff(self):
        with self.assertRaisesRegex(Refused, 'нет тарифа'):
            self.book(3)

    def test_US03_overlap(self):
        for pk in [1, 2]:
            self.book(pk)
            with self.assertRaisesRegex(Refused, 'занято'):
                reserve(self.u, pk, self.start + hour, self.end + hour, 1200)

    def test_US03_adjacent(self):
        self.book()
        self.state(reserve(self.u, 1, self.end, self.end + 2 * hour, 1200), 'confirmed')

    def test_US04_approve(self):
        b = self.book(2)
        self.state(b, 'pending')
        self.action(self.owner, 'approve', b.pk)
        self.state(b, 'confirmed')
        self.assertEqual(b.events.latest('pk').actor.role_id, 'owner_admin')

    def test_US04_reject(self):
        b = self.book(2)
        self.action(self.owner, 'reject', b.pk, reason='Закрыто')
        self.state(b, 'rejected')
        self.assertEqual(b.events.latest('pk').reason, 'Закрыто')
        self.state(self.book(2), 'pending')

    def test_US04_expire_30_min(self):
        b = self.book(2)
        self.assertEqual(deadline(b), b.created_at + 30 * minute)
        with patch('django.utils.timezone.now', return_value=deadline(b)):
            self.action(self.owner, 'approve', b.pk)
        self.state(b, 'expired')
        self.assertIsNone(b.events.latest('pk').actor_id)
        self.state(self.book(2), 'pending')

    def test_US04_expire_at_start(self):
        start = timezone.now() + 10 * minute
        b = reserve(self.u, 2, start, start + hour, 600)
        self.assertEqual(deadline(b), start)
        with patch('django.utils.timezone.now', return_value=start):
            expire_due()
        self.state(b, 'expired')

    def test_US05_access_once(self):
        b = self.book()
        with patch('django.utils.timezone.now', return_value=self.start):
            for _ in range(2):
                self.action(self.owner, 'access', b.pk)
        self.state(b, 'access_granted')
        self.assertEqual(b.events.filter(status_id='access_granted').count(), 1)

    def test_US05_outside(self):
        b = self.book()
        for when in (self.start - minute, self.end):
            with patch('django.utils.timezone.now', return_value=when):
                self.action(self.owner, 'access', b.pk)
            self.state(b, 'confirmed')

    def test_US06_cancel(self):
        for pk in [1, 2]:
            b = self.book(pk)
            self.c.post(f'/cancel/{b.pk}/')
            self.state(b, 'cancelled')
            self.assertNotEqual(self.book(pk).pk, b.pk)

    def test_US06_foreign(self):
        b = self.book()
        other = login('second')
        self.assertNotIn('Стол у окна', other.get('/cabinet/client/').content.decode())
        other.post(f'/cancel/{b.pk}/')
        self.state(b, 'confirmed')

    def test_US06_too_late(self):
        b = self.book()
        with patch('django.utils.timezone.now', return_value=self.start):
            self.c.post(f'/cancel/{b.pk}/')
        self.state(b, 'confirmed')

    def test_US08_block_and_restore(self):
        o = self.fault(1)
        with self.assertRaisesRegex(Refused, 'неисправен'):
            self.book()
        self.assertNotIn('Стол у окна', self.c.get('/catalog/', self.slot).content.decode())
        with patch('django.utils.timezone.now', return_value=self.start + minute):
            self.action(self.tech, 'restore', o.pk)
        o.refresh_from_db()
        self.assertEqual(o.ends_at, self.start + minute)
        self.state(reserve(self.u, 1, self.start + hour, self.end, 600), 'confirmed')

    def test_US08_pending(self):
        b = self.book(2)
        self.fault(2)
        self.action(self.owner, 'approve', b.pk)
        self.state(b, 'pending')
        html = self.owner.get('/cabinet/owner_admin/').content.decode()
        self.assertIn('Ремонт экрана', html)
        self.assertIn(self.u.email, html)

    def test_US08_confirmed(self):
        b = self.book()
        self.fault(1)
        with patch('django.utils.timezone.now', return_value=self.start):
            self.action(self.owner, 'access', b.pk)
        self.state(b, 'confirmed')

    def test_US09_two_segments(self):
        self.action(self.manager, 'publish', 1, start=(self.start + hour).isoformat(),
                    end=self.end.isoformat(), amount=900, approved='on')
        b = self.book(1, 1500)
        self.assertEqual(list(b.segments.order_by('starts_at').values_list(
            'tariff__hourly_rate', flat=True)), [600, 900])

    def test_US09_fixed_price(self):
        b = self.book()
        self.action(self.manager, 'publish', 1, **self.slot, amount=900, approved='on')
        b.refresh_from_db()
        self.assertEqual(b.agreed_total, 1200)
        self.assertEqual(b.segments.get().tariff.hourly_rate, 600)
        self.c.post(f'/cancel/{b.pk}/')
        self.state(self.book(1, 1800), 'confirmed')

    def test_US09_no_approval(self):
        before = TariffVersion.objects.count()
        self.action(self.manager, 'publish', 1, **self.slot, amount=900)
        self.assertEqual(TariffVersion.objects.count(), before)

    def test_BR08_roles(self):
        users = dict(client=self.c, owner_admin=self.owner, technician=self.tech, manager=self.manager)
        for role, client in users.items():
            for target in users:
                self.assertEqual(client.get(f'/cabinet/{target}/').status_code,
                                 200 if target == role else 403)
            if role != 'client':
                self.assertEqual(client.post('/reserve/1/', {}).status_code, 403)
                self.assertEqual(client.post('/cancel/1/', {}).status_code, 403)
            for target, actions in [('owner_admin', ['approve', 'reject', 'access']),
                                    ('technician', ['fault', 'restore']), ('manager', ['publish'])]:
                if role != target:
                    for action in actions:
                        self.assertEqual(client.post(f'/staff/{action}/1/').status_code, 403)
        self.assertEqual(Client().get('/catalog/').status_code, 302)

    def test_US03_race_100(self):
        barrier = Barrier(100, timeout=60)

        def attempt(_):
            try:
                connection.ensure_connection()
                barrier.wait()
                self.book()
                return 1
            except Refused as exc:
                if 'уже занято' not in str(exc):
                    raise
                return 0
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=100) as pool:
            wins = sum(pool.map(attempt, range(100)))
        print(f'\nUS-03: создано {wins}, отказов {100-wins}', flush=True)
        self.assertEqual(wins, 1)
        b = Booking.objects.get(starts_at=self.start, resource_id=1)
        self.state(b, 'confirmed')
        self.assertEqual((b.events.count(), b.segments.count()), (1, 1))


if __name__ == '__main__':
    unittest.main(verbosity=2)
