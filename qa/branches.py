import os
import json
import unittest
from pathlib import Path
import coverage

modules = ['bookings/service.py','bookings/owner.py','bookings/client.py',
           'tariffs/pricing.py','tariffs/publication.py','resources/maintenance.py','resources/catalog.py']
cov = coverage.Coverage(branch=True, include=['*/'+m for m in modules], data_file='/tmp/.coverage')
cov.start()
import mvp
from mvp import MVP, Booking, ResourceOutage, hour, minute, patch, timezone


class Extra(unittest.TestCase):
    setUp = MVP.setUp
    action = MVP.action
    book = MVP.book
    state = MVP.state
    fault = MVP.fault

    def test_staff_invalid(self):
        for action in ('approve', 'reject', 'access'):
            self.action(self.owner, action, 99999)
        b = self.book()
        self.action(self.owner, 'approve', b.pk)
        self.action(self.owner, 'reject', b.pk, reason='Ошибка')
        self.state(b, 'confirmed')
        pending = self.book(2)
        self.action(self.owner, 'reject', pending.pk, reason=' ')
        self.action(self.owner, 'access', pending.pk)
        self.state(pending, 'pending')
        self.c.post('/reserve/1/', {})
        self.c.post('/cancel/99999/')
        self.c.post(f'/cancel/{b.pk}/')
        self.c.post(f'/cancel/{b.pk}/')
        self.state(b, 'cancelled')
        with patch('django.utils.timezone.now', return_value=mvp.deadline(pending)):
            self.c.post(f'/cancel/{pending.pk}/')
        self.state(pending, 'expired')

    def test_outage_errors(self):
        self.action(self.tech, 'restore', 99999)
        self.action(self.tech, 'fault', 1)
        self.action(self.tech, 'fault', 99999, **self.slot, reason='Ремонт')
        self.action(self.tech, 'fault', 1, start=self.end, end=self.start, reason='Ремонт')
        o = self.fault(1)
        self.action(self.tech, 'fault', 1, **self.slot, reason='Повтор')
        self.action(self.tech, 'restore', o.pk)
        self.assertEqual(ResourceOutage.objects.filter(starts_at=self.start).count(), 1)
        for when, label in [(self.start-minute,'Запланировано ·'), (self.start,'Восстановить'),
                            (self.end,'История неисправностей')]:
            with patch('django.utils.timezone.now', return_value=when):
                self.assertIn(label, self.tech.get('/cabinet/technician/').content.decode())

    def test_publication_validation(self):
        initial = mvp.TariffVersion.objects.count()
        for pk, price in [(1,0),(99999,600),(1,700),(1,700)]:
            self.action(self.manager,'publish',pk,**self.slot,amount=price,approved='on')
        self.assertEqual(mvp.TariffVersion.objects.count(), initial+1)
        self.assertIn('Есть будущая ставка',self.manager.get('/cabinet/manager/').content.decode())
        with self.assertRaises(mvp.Refused):
            self.book(99999)

    def test_catalog_filters(self):
        for query in [dict(auto='on'),dict(q='XYZ'),dict(limit=1),dict(end=self.slot['start']),
                      dict(start='2020-01-01T10:00'),dict(start='bad')]:
            html = self.c.get('/catalog/', {**self.slot, **query}).content.decode()
            self.assertNotIn('Переговорная Панорама', html)
        self.assertEqual(self.owner.get('/catalog/').status_code,403)
        self.assertEqual(self.c.get('/spaces/999999.jpg').status_code,404)


suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(t) for t in (MVP,Extra))
result = unittest.TextTestRunner(verbosity=1).run(suite)
cov.stop()
cov.save()
cov.json_report(outfile='/tmp/branches.json')
files = json.loads(Path('/tmp/branches.json').read_text())['files']
ok = result.wasSuccessful()
for name in modules:
    info = next(v for k,v in files.items() if k.endswith(name))
    s = info['summary']
    n, total = s['covered_branches'], s['num_branches']
    print(f'{name:30} {n:2}/{total:2}  {100*n/total:.1f}%')
    if n < total*.8:
        ok = False
        print('Пропущенные переходы', info['missing_branches'])
print('Порог 80% по каждому модулю и тесты:', 'OK' if ok else 'FAIL')
raise SystemExit(0 if ok else 1)
