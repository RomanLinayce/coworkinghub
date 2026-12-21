-- Функциональные проверки физической модели. Тестовые записи откатываются.
BEGIN;
SET LOCAL search_path TO coworking_hub, public;

DO $$
DECLARE
    test_day constant timestamptz := TIMESTAMPTZ '2035-09-10 00:00:00+03';
    client_one bigint;
    client_two bigint;
    owner_id bigint;
    manager_id bigint;
    technician_id bigint;
    room_id bigint;
    first_rate bigint;
    second_rate bigint;
    new_rate bigint;
    first_booking bigint;
    adjacent_booking bigint;
    new_booking bigint;
BEGIN
    IF (SELECT count(*) FROM roles) <> 4
       OR (SELECT count(*) FROM booking_statuses) <> 6 THEN
        RAISE EXCEPTION 'Справочники ролей или статусов заполнены неверно';
    END IF;

    INSERT INTO accounts (role_code, email, display_name, password_hash) VALUES
        ('client', 'lr4.client1@example.test', 'Клиент 1', 'test-hash')
        RETURNING account_id INTO client_one;
    INSERT INTO accounts (role_code, email, display_name, password_hash) VALUES
        ('client', 'lr4.client2@example.test', 'Клиент 2', 'test-hash')
        RETURNING account_id INTO client_two;
    INSERT INTO accounts (role_code, email, display_name, password_hash) VALUES
        ('owner_admin', 'lr4.owner@example.test', 'Владелец', 'test-hash')
        RETURNING account_id INTO owner_id;
    INSERT INTO accounts (role_code, email, display_name, password_hash) VALUES
        ('manager', 'lr4.manager@example.test', 'Менеджер', 'test-hash')
        RETURNING account_id INTO manager_id;
    INSERT INTO accounts (role_code, email, display_name, password_hash) VALUES
        ('technician', 'lr4.tech@example.test', 'Техник', 'test-hash')
        RETURNING account_id INTO technician_id;
    INSERT INTO resources (type_code, resource_code, name, zone, capacity) VALUES
        ('meeting_room', 'LR4-01', 'Переговорная 1', 'Первый этаж', 8)
        RETURNING resource_id INTO room_id;
    INSERT INTO resource_equipment VALUES (room_id, 'projector');
    RAISE NOTICE 'OK: справочники и связка ресурса с оборудованием';

    BEGIN
        INSERT INTO accounts (role_code, email, display_name, password_hash) VALUES
            ('client', 'LR4.CLIENT1@example.test', 'Дубликат', 'test-hash');
        RAISE EXCEPTION 'Допущен дубль email';
    EXCEPTION WHEN unique_violation THEN
        RAISE NOTICE 'OK: дубль адреса с другим регистром отклонён';
    END;
    BEGIN
        INSERT INTO resource_equipment VALUES (room_id, 'projector');
        RAISE EXCEPTION 'Допущено повторное оснащение';
    EXCEPTION WHEN unique_violation THEN
        RAISE NOTICE 'OK: составной PK отклоняет повторное оснащение';
    END;
    BEGIN
        INSERT INTO resource_equipment VALUES (room_id, 'missing_equipment');
        RAISE EXCEPTION 'Допущена ссылка на несуществующее оборудование';
    EXCEPTION WHEN foreign_key_violation THEN
        RAISE NOTICE 'OK: FK отклоняет неизвестное оборудование';
    END;

    INSERT INTO tariff_versions (resource_id, approved_by_id, published_by_id,
                                 valid_from, valid_until, published_at, hourly_rate)
        VALUES (room_id, owner_id, manager_id, test_day + interval '12 hours',
                test_day + interval '13 hours', test_day + interval '9 hours', 600)
        RETURNING tariff_id INTO first_rate;
    INSERT INTO tariff_versions (resource_id, approved_by_id, published_by_id,
                                 valid_from, valid_until, published_at, hourly_rate)
        VALUES (room_id, owner_id, manager_id, test_day + interval '13 hours',
                test_day + interval '15 hours', test_day + interval '9 hours', 900)
        RETURNING tariff_id INTO second_rate;

    INSERT INTO bookings (resource_id, client_id, status_code,
                          starts_at, ends_at, created_at, agreed_total)
        VALUES (room_id, client_one, 'confirmed', test_day + interval '12 hours',
                test_day + interval '14 hours', test_day + interval '9 hours 30 minutes', 1500)
        RETURNING booking_id INTO first_booking;
    INSERT INTO booking_price_segments VALUES
        (first_booking, test_day + interval '12 hours',
         test_day + interval '13 hours', first_rate),
        (first_booking, test_day + interval '13 hours',
         test_day + interval '14 hours', second_rate);
    INSERT INTO booking_events (booking_id, status_code, occurred_at) VALUES
        (first_booking, 'confirmed', test_day + interval '9 hours 30 minutes');
    SET CONSTRAINTS ALL IMMEDIATE;
    SET CONSTRAINTS ALL DEFERRED;
    RAISE NOTICE 'OK: два тарифных сегмента, 600 + 900 = 1500 рублей';

    BEGIN
        INSERT INTO bookings (resource_id, client_id, status_code,
                              starts_at, ends_at, created_at, agreed_total)
            VALUES (room_id, client_two, 'confirmed',
                    test_day + interval '13 hours', test_day + interval '14 hours',
                    test_day + interval '10 hours', 900);
        RAISE EXCEPTION 'Допущено пересечение броней ресурса';
    EXCEPTION WHEN exclusion_violation THEN
        RAISE NOTICE 'OK: пересечение активных броней отклонено';
    END;
    BEGIN
        INSERT INTO bookings (resource_id, client_id, status_code,
                              starts_at, ends_at, created_at, agreed_total)
            VALUES (room_id, client_two, 'confirmed',
                    test_day + interval '14 hours', test_day + interval '14 hours',
                    test_day + interval '10 hours', 0);
        RAISE EXCEPTION 'Допущен интервал нулевой длины';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'OK: CHECK отклоняет пустой интервал';
    END;

    INSERT INTO bookings (resource_id, client_id, status_code,
                          starts_at, ends_at, created_at, agreed_total)
        VALUES (room_id, client_two, 'confirmed',
                test_day + interval '14 hours', test_day + interval '15 hours',
                test_day + interval '10 hours', 900)
        RETURNING booking_id INTO adjacent_booking;
    INSERT INTO booking_price_segments VALUES
        (adjacent_booking, test_day + interval '14 hours',
         test_day + interval '15 hours', second_rate);
    INSERT INTO booking_events (booking_id, status_code, occurred_at) VALUES
        (adjacent_booking, 'confirmed', test_day + interval '10 hours');
    SET CONSTRAINTS ALL IMMEDIATE;
    SET CONSTRAINTS ALL DEFERRED;
    RAISE NOTICE 'OK: соседняя бронь на границе 14:00 допустима';

    BEGIN
        UPDATE bookings SET status_code = 'cancelled' WHERE booking_id = first_booking;
        SET CONSTRAINTS ALL IMMEDIATE;
        RAISE EXCEPTION 'Допущена смена статуса без события';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'OK: смена статуса без события отклонена';
    END;
    UPDATE bookings SET status_code = 'cancelled' WHERE booking_id = first_booking;
    INSERT INTO booking_events (booking_id, status_code, actor_id, occurred_at) VALUES
        (first_booking, 'cancelled', client_one, test_day + interval '10 hours 10 minutes');

    INSERT INTO tariff_versions (resource_id, approved_by_id, published_by_id,
                                 valid_from, valid_until, published_at, hourly_rate)
        VALUES (room_id, owner_id, manager_id, test_day + interval '12 hours',
                test_day + interval '13 hours', test_day + interval '10 hours 15 minutes', 700)
        RETURNING tariff_id INTO new_rate;
    BEGIN
        INSERT INTO tariff_versions (resource_id, approved_by_id, published_by_id,
                                     valid_from, valid_until, published_at, hourly_rate)
            VALUES (room_id, owner_id, manager_id, test_day + interval '12 hours 30 minutes',
                    test_day + interval '13 hours 30 minutes',
                    test_day + interval '10 hours 15 minutes', 750);
        RAISE EXCEPTION 'Допущены две ставки публикации в одном временном окне';
    EXCEPTION WHEN exclusion_violation THEN
        RAISE NOTICE 'OK: пересекающиеся ставки одной публикации отклонены';
    END;
    BEGIN
        UPDATE tariff_versions SET hourly_rate = 650 WHERE tariff_id = first_rate;
        RAISE EXCEPTION 'Допущена перезапись опубликованного тарифа';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'OK: опубликованный тариф нельзя перезаписать';
    END;
    BEGIN
        UPDATE bookings SET agreed_total = 1600 WHERE booking_id = first_booking;
        RAISE EXCEPTION 'Допущена перезапись цены брони';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'OK: сумма существующей брони защищена';
    END;
    BEGIN
        INSERT INTO bookings (resource_id, client_id, status_code,
                              starts_at, ends_at, created_at, agreed_total)
            VALUES (room_id, client_two, 'confirmed', test_day + interval '15 hours',
                    test_day + interval '16 hours', test_day + interval '10 hours', 0)
            RETURNING booking_id INTO new_booking;
        INSERT INTO booking_events (booking_id, status_code, occurred_at) VALUES
            (new_booking, 'confirmed', test_day + interval '10 hours');
        SET CONSTRAINTS ALL IMMEDIATE;
        RAISE EXCEPTION 'Допущена бронь без ценовых сегментов';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'OK: незаполненный тарифный интервал отклонён';
    END;
    BEGIN
        INSERT INTO bookings (resource_id, client_id, status_code,
                              starts_at, ends_at, created_at, agreed_total)
            VALUES (room_id, client_two, 'confirmed', test_day + interval '12 hours',
                    test_day + interval '13 hours', test_day + interval '10 hours 30 minutes', 600)
            RETURNING booking_id INTO new_booking;
        INSERT INTO booking_price_segments VALUES
            (new_booking, test_day + interval '12 hours',
             test_day + interval '13 hours', first_rate);
        INSERT INTO booking_events (booking_id, status_code, occurred_at) VALUES
            (new_booking, 'confirmed', test_day + interval '10 hours 30 minutes');
        SET CONSTRAINTS ALL IMMEDIATE;
        RAISE EXCEPTION 'Допущен устаревший тариф новой брони';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'OK: устаревшая ставка у новой брони отклонена';
    END;

    INSERT INTO bookings (resource_id, client_id, status_code,
                          starts_at, ends_at, created_at, agreed_total)
        VALUES (room_id, client_two, 'confirmed', test_day + interval '12 hours',
                test_day + interval '13 hours', test_day + interval '10 hours 30 minutes', 700)
        RETURNING booking_id INTO new_booking;
    INSERT INTO booking_price_segments VALUES
        (new_booking, test_day + interval '12 hours', test_day + interval '13 hours', new_rate);
    INSERT INTO booking_events (booking_id, status_code, occurred_at) VALUES
        (new_booking, 'confirmed', test_day + interval '10 hours 30 minutes');
    IF (SELECT agreed_total FROM bookings WHERE booking_id = first_booking) <> 1500 THEN
        RAISE EXCEPTION 'Цена старой брони изменилась';
    END IF;
    SET CONSTRAINTS ALL IMMEDIATE;
    SET CONSTRAINTS ALL DEFERRED;
    RAISE NOTICE 'OK: отмена освободила интервал, новая ставка применена к новой брони';

    UPDATE bookings SET status_code = 'access_granted' WHERE booking_id = adjacent_booking;
    INSERT INTO booking_events (booking_id, status_code, actor_id, occurred_at) VALUES
        (adjacent_booking, 'access_granted', owner_id, test_day + interval '14 hours 5 minutes');
    BEGIN
        INSERT INTO booking_events (booking_id, status_code, actor_id, occurred_at) VALUES
            (adjacent_booking, 'access_granted', owner_id, test_day + interval '14 hours 6 minutes');
        RAISE EXCEPTION 'Допущена повторная отметка доступа';
    EXCEPTION WHEN unique_violation THEN
        RAISE NOTICE 'OK: повторная отметка доступа отклонена';
    END;

    INSERT INTO resource_outages (resource_id, reported_by_id, starts_at, ends_at, reason)
        VALUES (room_id, technician_id, test_day + interval '12 hours 30 minutes',
                test_day + interval '13 hours', 'Тестовая неисправность');
    IF (SELECT status_code FROM bookings WHERE booking_id = new_booking) <> 'confirmed' THEN
        RAISE EXCEPTION 'Существующая бронь автоматически отменена';
    END IF;
    SET CONSTRAINTS ALL IMMEDIATE;
    RAISE NOTICE 'OK: отметка неисправности не отменяет подтверждённую бронь';
END;
$$;

ROLLBACK;
