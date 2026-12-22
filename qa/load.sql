BEGIN;
SET LOCAL search_path=coworking_hub,public;
INSERT INTO accounts(role_code,email,display_name,password_hash)
SELECT 'client','bench'||i||'@qa.test','Клиент '||i,'!disabled' FROM generate_series(1,50) i;
INSERT INTO resources(type_code,resource_code,name,zone,capacity,requires_approval)
SELECT CASE WHEN i%5=0 THEN 'meeting_room' ELSE 'desk' END,
       'L-'||i,'Ресурс '||i,'Зона '||(1+i%4),CASE WHEN i%5=0 THEN 8 ELSE 1 END,i%10=0
FROM generate_series(4,200) i;
INSERT INTO tariff_versions(resource_id,approved_by_id,published_by_id,valid_from,valid_until,hourly_rate)
SELECT resource_id,(SELECT account_id FROM accounts WHERE role_code='owner_admin'),
(SELECT account_id FROM accounts WHERE role_code='manager'),now()-interval '1 day',now()+interval '100 days',600
FROM resources WHERE resource_id >=3;
INSERT INTO bookings(resource_id,client_id,status_code,starts_at,ends_at,agreed_total)
SELECT r,account_id,'confirmed',ts,ts+interval '1 hour',600
FROM generate_series(1,200) r CROSS JOIN generate_series(0,49) n
JOIN accounts ON email='bench'||(n+1)||'@qa.test'
CROSS JOIN LATERAL (SELECT date_trunc('day',now() AT TIME ZONE 'Europe/Moscow') AT TIME ZONE 'Europe/Moscow'
  +interval '24 hours'+((r%24)+24*n)*interval '1 hour' AS ts) d;
INSERT INTO booking_price_segments SELECT booking_id,starts_at,ends_at,tariff_id FROM bookings JOIN tariff_versions USING(resource_id);
INSERT INTO booking_events(booking_id,status_code,actor_id,occurred_at) SELECT booking_id,status_code,client_id,created_at FROM bookings;
COMMIT;
ANALYZE coworking_hub.bookings;
