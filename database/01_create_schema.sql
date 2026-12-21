-- CoworkingHub. Начальная миграция для PostgreSQL 16+.
-- Запуск из psql: psql -X -v ON_ERROR_STOP=1 -d coworkinghub_lab -f 01_create_schema.sql
BEGIN;

CREATE EXTENSION IF NOT EXISTS btree_gist;
CREATE SCHEMA coworking_hub;
SET LOCAL search_path TO coworking_hub, public;

CREATE TABLE roles (
    role_code text PRIMARY KEY,
    name text NOT NULL UNIQUE CHECK (btrim(name) <> '')
);

CREATE TABLE accounts (
    account_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    role_code text NOT NULL REFERENCES roles (role_code) ON DELETE RESTRICT,
    email text NOT NULL,
    display_name text NOT NULL CHECK (btrim(display_name) <> ''),
    password_hash text NOT NULL CHECK (btrim(password_hash) <> ''),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    archived_at timestamptz,
    CONSTRAINT ck_account_email CHECK (
        char_length(email) BETWEEN 3 AND 254
        AND email = btrim(email) AND position('@' IN email) > 1
    ),
    CONSTRAINT ck_account_archive CHECK (archived_at >= created_at)
);

CREATE TABLE resource_types (
    type_code text PRIMARY KEY,
    name text NOT NULL UNIQUE CHECK (btrim(name) <> '')
);

CREATE TABLE resources (
    resource_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    type_code text NOT NULL REFERENCES resource_types (type_code) ON DELETE RESTRICT,
    resource_code text NOT NULL UNIQUE CHECK (btrim(resource_code) <> ''),
    name text NOT NULL CHECK (btrim(name) <> ''),
    zone text NOT NULL CHECK (btrim(zone) <> ''),
    capacity integer NOT NULL CHECK (capacity > 0),
    requires_approval boolean NOT NULL DEFAULT false,
    archived_at timestamptz
);

CREATE TABLE equipment_types (
    equipment_code text PRIMARY KEY,
    name text NOT NULL UNIQUE CHECK (btrim(name) <> '')
);

CREATE TABLE resource_equipment (
    resource_id bigint REFERENCES resources (resource_id) ON DELETE RESTRICT,
    equipment_code text REFERENCES equipment_types (equipment_code) ON DELETE RESTRICT,
    CONSTRAINT pk_resource_equipment PRIMARY KEY (resource_id, equipment_code)
);

CREATE TABLE booking_statuses (
    status_code text PRIMARY KEY,
    name text NOT NULL UNIQUE CHECK (btrim(name) <> ''),
    CONSTRAINT ck_booking_status_code CHECK (status_code IN (
        'pending', 'confirmed', 'access_granted',
        'rejected', 'expired', 'cancelled'
    ))
);

CREATE TABLE bookings (
    booking_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    resource_id bigint NOT NULL REFERENCES resources (resource_id) ON DELETE RESTRICT,
    client_id bigint NOT NULL REFERENCES accounts (account_id) ON DELETE RESTRICT,
    status_code text NOT NULL REFERENCES booking_statuses (status_code) ON DELETE RESTRICT,
    starts_at timestamptz NOT NULL,
    ends_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    agreed_total numeric(12,2) NOT NULL
        CHECK (agreed_total >= 0 AND agreed_total <> 'NaN'::numeric),
    CONSTRAINT ck_booking_interval CHECK (
        isfinite(created_at) AND isfinite(starts_at) AND isfinite(ends_at)
        AND created_at <= starts_at AND starts_at < ends_at
    ),
    -- BR-01, BR-02: один ресурс и пересечение двух удерживающих интервалов.
    CONSTRAINT ex_booking_active_overlap EXCLUDE USING gist (
        resource_id WITH =,
        tstzrange(starts_at, ends_at, '[)') WITH &&
    ) WHERE (status_code IN ('pending', 'confirmed', 'access_granted'))
);

CREATE TABLE resource_outages (
    outage_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    resource_id bigint NOT NULL REFERENCES resources (resource_id) ON DELETE RESTRICT,
    reported_by_id bigint NOT NULL REFERENCES accounts (account_id) ON DELETE RESTRICT,
    starts_at timestamptz NOT NULL,
    ends_at timestamptz NOT NULL,
    reason text NOT NULL CHECK (btrim(reason) <> ''),
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT ck_outage_interval CHECK (
        isfinite(starts_at) AND isfinite(ends_at) AND starts_at < ends_at
    )
);

CREATE TABLE tariff_versions (
    tariff_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    resource_id bigint NOT NULL REFERENCES resources (resource_id) ON DELETE RESTRICT,
    approved_by_id bigint NOT NULL REFERENCES accounts (account_id) ON DELETE RESTRICT,
    published_by_id bigint NOT NULL REFERENCES accounts (account_id) ON DELETE RESTRICT,
    valid_from timestamptz NOT NULL,
    valid_until timestamptz NOT NULL,
    published_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    hourly_rate numeric(12,2) NOT NULL
        CHECK (hourly_rate > 0 AND hourly_rate <> 'NaN'::numeric),
    CONSTRAINT ck_tariff_validity CHECK (
        isfinite(valid_from) AND isfinite(valid_until) AND isfinite(published_at)
        AND valid_from < valid_until
    ),
    -- Поздняя публикация замещает старую в пределах своего окна.
    -- В один момент публикации у ресурса нет двух ставок на одно время.
    CONSTRAINT ex_tariff_same_publication_overlap EXCLUDE USING gist (
        resource_id WITH =,
        published_at WITH =,
        tstzrange(valid_from, valid_until, '[)') WITH &&
    )
);

CREATE TABLE booking_price_segments (
    booking_id bigint REFERENCES bookings (booking_id) ON DELETE RESTRICT,
    starts_at timestamptz,
    ends_at timestamptz NOT NULL,
    tariff_id bigint NOT NULL REFERENCES tariff_versions (tariff_id) ON DELETE RESTRICT,
    CONSTRAINT pk_booking_price_segments PRIMARY KEY (booking_id, starts_at),
    CONSTRAINT ck_price_segment_interval CHECK (
        isfinite(starts_at) AND isfinite(ends_at) AND starts_at < ends_at
    ),
    CONSTRAINT ex_price_segment_overlap EXCLUDE USING gist (
        booking_id WITH =,
        tstzrange(starts_at, ends_at, '[)') WITH &&
    )
);

CREATE TABLE booking_events (
    event_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    booking_id bigint NOT NULL REFERENCES bookings (booking_id) ON DELETE RESTRICT,
    status_code text NOT NULL REFERENCES booking_statuses (status_code) ON DELETE RESTRICT,
    actor_id bigint REFERENCES accounts (account_id) ON DELETE RESTRICT,
    occurred_at timestamptz NOT NULL DEFAULT clock_timestamp()
        CHECK (isfinite(occurred_at)),
    reason text,
    CONSTRAINT ck_event_reason CHECK (
        (reason IS NULL OR btrim(reason) <> '')
        AND (status_code <> 'rejected' OR reason IS NOT NULL)
    ),
    CONSTRAINT ck_event_actor CHECK (
        status_code NOT IN ('access_granted', 'rejected', 'cancelled')
        OR actor_id IS NOT NULL
    )
);

-- Выборки личного кабинета, каталога, очереди, тарифов и истории.
CREATE UNIQUE INDEX uq_accounts_email_ci ON accounts (lower(email));
CREATE INDEX ix_resources_catalog ON resources (type_code, zone, capacity)
    WHERE archived_at IS NULL;
CREATE INDEX ix_resource_equipment_filter
    ON resource_equipment (equipment_code, resource_id);
CREATE INDEX ix_bookings_client_recent ON bookings (client_id, starts_at DESC);
CREATE INDEX ix_bookings_pending ON bookings (created_at, starts_at)
    WHERE status_code = 'pending';
CREATE INDEX ix_outages_resource_period ON resource_outages USING gist (
    resource_id, tstzrange(starts_at, ends_at, '[)')
);
CREATE INDEX ix_tariff_versions_latest
    ON tariff_versions (resource_id, published_at DESC);
CREATE INDEX ix_booking_events_recent
    ON booking_events (booking_id, occurred_at DESC, event_id DESC);
CREATE UNIQUE INDEX uq_booking_one_access ON booking_events (booking_id)
    WHERE status_code = 'access_granted';

-- Неизменяемые факты истории. Корректировки тарифов оформляются новой версией.
CREATE FUNCTION forbid_fact_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Историческая запись в % неизменяема', TG_TABLE_NAME
        USING ERRCODE = '23514';
END;
$$;

CREATE TRIGGER tr_tariff_immutable BEFORE UPDATE OR DELETE ON tariff_versions
    FOR EACH ROW EXECUTE FUNCTION forbid_fact_change();
CREATE TRIGGER tr_price_segment_immutable
    BEFORE UPDATE OR DELETE ON booking_price_segments
    FOR EACH ROW EXECUTE FUNCTION forbid_fact_change();
CREATE TRIGGER tr_booking_event_immutable BEFORE UPDATE OR DELETE ON booking_events
    FOR EACH ROW EXECUTE FUNCTION forbid_fact_change();

CREATE FUNCTION protect_booking_snapshot() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF ROW(NEW.booking_id, NEW.resource_id, NEW.client_id, NEW.starts_at,
           NEW.ends_at, NEW.created_at, NEW.agreed_total)
       IS DISTINCT FROM
       ROW(OLD.booking_id, OLD.resource_id, OLD.client_id, OLD.starts_at,
           OLD.ends_at, OLD.created_at, OLD.agreed_total) THEN
        RAISE EXCEPTION 'Интервал и цена брони MVP фиксируются при создании'
            USING ERRCODE = '23514';
    END IF;

    IF NEW.status_code <> OLD.status_code AND NOT (
        (OLD.status_code = 'pending'
         AND NEW.status_code IN ('confirmed', 'rejected', 'expired', 'cancelled'))
        OR (OLD.status_code = 'confirmed'
            AND NEW.status_code IN ('access_granted', 'cancelled'))
    ) THEN
        RAISE EXCEPTION 'Недопустимый переход из % в %',
            OLD.status_code, NEW.status_code USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER tr_booking_snapshot BEFORE UPDATE ON bookings
    FOR EACH ROW EXECUTE FUNCTION protect_booking_snapshot();

-- Перед фиксацией БД проверяет, что сегменты точно покрывают интервал,
-- ссылки ведут к актуальным на момент создания ставкам этого ресурса,
-- а их стоимость совпадает с зафиксированной суммой.
CREATE FUNCTION check_booking_price() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, coworking_hub AS $$
DECLARE
    target bookings%ROWTYPE;
    coverage tstzmultirange;
    total numeric;
    rates_valid boolean;
BEGIN
    SELECT * INTO STRICT target FROM bookings WHERE booking_id = NEW.booking_id;

    SELECT range_agg(tstzrange(s.starts_at, s.ends_at, '[)')),
           sum(round(t.hourly_rate
               * extract(epoch FROM s.ends_at - s.starts_at) / 3600, 2)),
           bool_and(
               t.resource_id = target.resource_id
               AND t.published_at <= target.created_at
               AND tstzrange(s.starts_at, s.ends_at, '[)')
                   <@ tstzrange(t.valid_from, t.valid_until, '[)')
               AND NOT EXISTS (
                   SELECT 1 FROM tariff_versions AS newer
                   WHERE newer.resource_id = target.resource_id
                     AND newer.published_at > t.published_at
                     AND newer.published_at <= target.created_at
                     AND tstzrange(newer.valid_from, newer.valid_until, '[)')
                         && tstzrange(s.starts_at, s.ends_at, '[)')
               )
           )
      INTO coverage, total, rates_valid
      FROM booking_price_segments AS s
      JOIN tariff_versions AS t USING (tariff_id)
      WHERE s.booking_id = target.booking_id;

    IF coverage IS DISTINCT FROM tstzmultirange(
            tstzrange(target.starts_at, target.ends_at, '[)'))
       OR total IS DISTINCT FROM target.agreed_total
       OR rates_valid IS DISTINCT FROM true THEN
        RAISE EXCEPTION 'Неполный или некорректный расчёт цены брони %',
            target.booking_id USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER ct_booking_price AFTER INSERT ON bookings
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_booking_price();
CREATE CONSTRAINT TRIGGER ct_price_segment AFTER INSERT ON booking_price_segments
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_booking_price();

CREATE FUNCTION check_booking_history() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, coworking_hub AS $$
DECLARE
    current_status text;
    last_status text;
BEGIN
    SELECT status_code INTO STRICT current_status
      FROM bookings WHERE booking_id = NEW.booking_id;
    SELECT status_code INTO last_status FROM booking_events
      WHERE booking_id = NEW.booking_id
      ORDER BY occurred_at DESC, event_id DESC LIMIT 1;
    IF last_status IS DISTINCT FROM current_status THEN
        RAISE EXCEPTION 'Статус брони % должен совпадать с последним событием',
            NEW.booking_id USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER ct_booking_history AFTER INSERT OR UPDATE OF status_code ON bookings
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_booking_history();
CREATE CONSTRAINT TRIGGER ct_booking_event AFTER INSERT ON booking_events
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_booking_history();

INSERT INTO roles (role_code, name) VALUES
    ('client', 'Клиент'), ('owner_admin', 'Владелец-администратор'),
    ('manager', 'Менеджер'), ('technician', 'Технический сотрудник');
INSERT INTO resource_types (type_code, name) VALUES
    ('desk', 'Рабочее место'), ('meeting_room', 'Переговорная'),
    ('extra', 'Дополнительный ресурс');
INSERT INTO equipment_types (equipment_code, name) VALUES
    ('display', 'Дисплей'), ('whiteboard', 'Доска'), ('projector', 'Проектор');
INSERT INTO booking_statuses (status_code, name) VALUES
    ('pending', 'Ожидает подтверждения'), ('confirmed', 'Подтверждена'),
    ('access_granted', 'Доступ предоставлен'), ('rejected', 'Отклонена'),
    ('expired', 'Истекла'), ('cancelled', 'Отменена');

COMMENT ON SCHEMA coworking_hub IS 'Предметная модель бронирования CoworkingHub';
COMMENT ON TABLE roles IS 'Разрешённые прикладные роли';
COMMENT ON TABLE accounts IS 'Учётные записи клиентов и персонала';
COMMENT ON TABLE resource_types IS 'Виды бронируемых ресурсов';
COMMENT ON TABLE resources IS 'Каталог единиц, которые можно забронировать';
COMMENT ON TABLE equipment_types IS 'Виды оборудования для фильтра каталога';
COMMENT ON TABLE resource_equipment IS 'Связь ресурса с видом оборудования';
COMMENT ON TABLE booking_statuses IS 'Справочник состояний брони';
COMMENT ON TABLE bookings IS 'Текущая бронь со снимком согласованной цены';
COMMENT ON TABLE resource_outages IS 'Временные интервалы неисправности ресурсов';
COMMENT ON TABLE tariff_versions IS 'Неизменяемые опубликованные версии временных ставок';
COMMENT ON TABLE booking_price_segments IS 'Интервалы брони с зафиксированными версиями ставок';
COMMENT ON TABLE booking_events IS 'Неизменяемая история статусов и отметок доступа';
COMMENT ON COLUMN accounts.email IS 'Логин, уникальный без учёта регистра';
COMMENT ON COLUMN accounts.password_hash IS 'Хеш пароля в формате прикладного фреймворка';
COMMENT ON COLUMN resources.requires_approval IS 'Истина для ресурсов с ручным подтверждением';
COMMENT ON COLUMN bookings.client_id IS 'Клиент, которому принадлежит бронь';
COMMENT ON COLUMN bookings.starts_at IS 'Включённая нижняя граница брони';
COMMENT ON COLUMN bookings.ends_at IS 'Исключённая верхняя граница брони';
COMMENT ON COLUMN bookings.agreed_total IS 'Согласованная стоимость в рублях на момент создания';
COMMENT ON COLUMN resource_outages.ends_at IS 'Конец недоступности, уточняется при восстановлении';
COMMENT ON COLUMN tariff_versions.valid_from IS 'Начало окна применения по времени пользования';
COMMENT ON COLUMN tariff_versions.published_at IS 'Момент публикации версии, выбранный сервером';
COMMENT ON COLUMN tariff_versions.hourly_rate IS 'Ставка в рублях за час';
COMMENT ON COLUMN booking_price_segments.tariff_id IS 'Версия ставки, выбранная при оформлении';
COMMENT ON COLUMN booking_events.actor_id IS 'Исполнитель, NULL для системного события';
COMMENT ON COLUMN booking_events.occurred_at IS 'Момент события, включая отметку входа';

COMMIT;
