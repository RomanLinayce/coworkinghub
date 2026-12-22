BEGIN;
CREATE ROLE coworking_app LOGIN PASSWORD 'qa-only';
ALTER ROLE coworking_app SET search_path=coworking_hub,public;
SET LOCAL search_path=coworking_hub,public;
GRANT USAGE ON SCHEMA coworking_hub TO coworking_app;
GRANT SELECT ON ALL TABLES IN SCHEMA coworking_hub TO coworking_app;
GRANT INSERT ON bookings,booking_events,booking_price_segments TO coworking_app;
GRANT UPDATE(status_code) ON bookings TO coworking_app;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA coworking_hub TO coworking_app;
INSERT INTO accounts(role_code,email,display_name,password_hash)
SELECT role_code,role_code||'@qa.test',name,'!disabled' FROM roles;
INSERT INTO accounts(role_code,email,display_name,password_hash)
VALUES ('client','second@qa.test','Другой клиент','!disabled');
INSERT INTO resources(type_code,resource_code,name,zone,capacity,requires_approval) VALUES
('desk','B-01','Стол у окна','Зал',1,false),
('meeting_room','M-05','Переговорная Панорама','Этаж 2',10,true),
('desk','B-02','Без ставки','Зал',1,false);
INSERT INTO resource_equipment VALUES (2,'projector');
INSERT INTO tariff_versions(resource_id,approved_by_id,published_by_id,valid_from,valid_until,hourly_rate)
SELECT resource_id,(SELECT account_id FROM accounts WHERE role_code='owner_admin'),
(SELECT account_id FROM accounts WHERE role_code='manager'),now()-interval '1 day',now()+interval '100 days',600
FROM resources WHERE resource_id IN (1,2);
COMMIT;
