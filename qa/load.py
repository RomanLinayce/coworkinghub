import asyncio
import math
import sys
import time
from collections import Counter
from urllib.parse import urlencode

import mvp
from resources.models import Resource

host, port = 'qa-proxy', 80
warm, duration = (120, 900) if sys.argv[1] == 'full' else (3, 12)
filters = [{}, {'kind':'desk'}, {'kind':'meeting_room','seats':4}, {'zone':'Зона 1'}, {'auto':'on','limit':1200}]
counts = Resource.objects.count(), mvp.Booking.objects.count()
if counts != (200,10000):
    raise RuntimeError(counts)
cookies = [mvp.login(f'bench{i}').cookies['sessionid'].value for i in range(1,51)]
base = (mvp.timezone.localtime()+2*mvp.timedelta(days=1)).replace(hour=9,minute=0,second=0,microsecond=0)
print('50 пользователей, 200 ресурсов, 10000 броней. МСК',base.isoformat(),filters,flush=True)


async def request(user, step):
    dt = base + (step%8)*mvp.hour
    query = urlencode(dict(start=dt.strftime('%Y-%m-%dT%H:%M'),
                           end=(dt+2*mvp.hour).strftime('%Y-%m-%dT%H:%M'),**filters[step%5]))
    reader, writer = await asyncio.open_connection(host,port)
    try:
        # HTTP/1.0 forces a complete, non-chunked response, with the socket closed at EOF.
        writer.write((f'GET /catalog/?{query} HTTP/1.0\r\nHost: testserver\r\n'
                      f'Cookie: sessionid={cookies[user]}\r\nConnection: close\r\n\r\n').encode())
        await writer.drain()
        header, body = (await reader.read()).split(b'\r\n\r\n',1)
        code = header.split()[1]
        if code != b'200':
            return code.decode()
        if 'Доступно <span>'.encode() not in body or b'/reserve/' not in body or b'</html>' not in body:
            return 'invalid-body'
        return 'ok'
    finally:
        writer.close()


async def main():
    for _ in range(30):
        try:
            status = await asyncio.wait_for(request(0,0),10)
            if status == 'ok':
                break
        except (OSError,ValueError,TimeoutError) as exc:
            status = str(exc)
        await asyncio.sleep(1)
    else:
        raise RuntimeError(f'Проверка стенда не прошла: {status}')
    begin = time.monotonic()+warm
    finish = begin+duration
    results = Counter()
    timings = []

    async def worker(user):
        step = user
        while time.monotonic()<finish:
            started = time.monotonic()
            try:
                code = await asyncio.wait_for(request(user,step),timeout=10)
            except (OSError,TimeoutError,ValueError,IndexError) as exc:
                code = type(exc).__name__
            elapsed = time.monotonic()-started
            if started>=begin:
                results[code]+=1
                if code=='ok':
                    timings.append(elapsed)
            step+=1
            await asyncio.sleep(2)

    print(f'Прогрев {warm} с, измерение {duration} с',flush=True)
    jobs=[asyncio.create_task(worker(i)) for i in range(50)]
    while not all(job.done() for job in jobs):
        await asyncio.wait(jobs, timeout=min(30,max(1,finish-time.monotonic())))
        print('Осталось, с',max(0,int(finish-time.monotonic())),dict(results),flush=True)
        if time.monotonic()>=finish:
            break
    await asyncio.gather(*jobs)
    p95 = sorted(timings)[math.ceil(.95*len(timings))-1] if timings else math.inf
    errors = 100*(1-len(timings)/max(1,sum(results.values())))
    print(f'p95 = {p95:.4f} с, ошибки = {errors:.3f}%, запросов = {sum(results.values())}')
    if sys.argv[1]=='full':
        passed = p95<=2 and (sum(results.values())-len(timings))*100<=sum(results.values()) and bool(timings)
        print('NFR-01 на тестовом стенде:', 'OK' if passed else 'FAIL')
        return int(not passed)
    print('Короткий запуск. Итог NFR-01 не выставляется.')
    return int(not timings or errors>1)


sys.exit(asyncio.run(main()))
