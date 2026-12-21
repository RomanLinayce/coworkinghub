BEGIN;

-- Создание служебной роли приложения
CREATE ROLE coworking_app
    LOGIN
    NOSUPERUSER
    NOCREATEDB
    NOCREATEROLE
    NOREPLICATION
    NOBYPASSRLS;

-- Подключение к базе данных
GRANT CONNECT ON DATABASE coworkinghub
TO coworking_app;

-- Доступ к предметной схеме
GRANT USAGE ON SCHEMA coworking_hub
TO coworking_app;

-- Чтение всех предметных таблиц
GRANT SELECT ON ALL TABLES IN SCHEMA coworking_hub
TO coworking_app;

-- Создание бронирований
GRANT INSERT ON coworking_hub.bookings
TO coworking_app;

-- Изменение только статуса брони
GRANT UPDATE (status_code)
ON coworking_hub.bookings
TO coworking_app;

-- Добавление событий бронирования
GRANT INSERT ON coworking_hub.booking_events
TO coworking_app;

-- Добавление сегментов цены
GRANT INSERT ON coworking_hub.booking_price_segments
TO coworking_app;

-- Публикация новых тарифов
GRANT INSERT ON coworking_hub.tariff_versions
TO coworking_app;

-- Регистрация неисправностей
GRANT INSERT ON coworking_hub.resource_outages
TO coworking_app;

-- Фиксация восстановления ресурса
GRANT UPDATE (ends_at)
ON coworking_hub.resource_outages
TO coworking_app;

-- Доступ к последовательностям
GRANT USAGE ON ALL SEQUENCES IN SCHEMA coworking_hub
TO coworking_app;

-- Схема поиска таблиц по умолчанию
ALTER ROLE coworking_app IN DATABASE coworkinghub
SET search_path TO coworking_hub, public;

COMMIT;