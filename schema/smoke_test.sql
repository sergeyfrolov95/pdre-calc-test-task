-- Смоук-тест схемы: инварианты, которые нельзя проверить чтением DDL.
-- Запуск: psql -v ON_ERROR_STOP=1 -f schema/smoke_test.sql
-- Все проверки — в транзакции с ROLLBACK, данные не остаются.
--
-- Тест использует высокие ID (901+), чтобы не конфликтовать с боевыми
-- данными и загруженными справочниками, если они уже есть в БД.

BEGIN;

-- ---------------------------------------------------------------------------
-- Подготовка минимального набора данных
-- ---------------------------------------------------------------------------

INSERT INTO app_user (id, email, full_name, password, role)
VALUES (901, 'smoke-emp@example.ru', 'Тест', 'x', 'park_employee');
INSERT INTO app_user (id, email, full_name, password, role)
VALUES (902, 'smoke-appr@example.ru', 'Утверждающий', 'x', 'approver');

INSERT INTO npa_revision (id, kind, act_number, act_date, revision_no, effective_from, source_ref)
VALUES (901, 'pp1811', '1811-smoke', '2023-10-31', 1, '2023-11-02', 'ПП РФ 1811');
INSERT INTO npa_revision (id, kind, act_number, act_date, revision_no, effective_from, source_ref)
VALUES (902, 'prikaz688', '688-smoke', '2025-12-08', 1, NULL, 'приказ 688');
INSERT INTO npa_revision (id, kind, act_number, act_date, revision_no, effective_from, source_ref)
VALUES (903, 'csv_set', '688-csv-smoke', '2025-12-08', 1, NULL, 'data/*.csv');

INSERT INTO formula_version (id, code, npa_1811_revision_id, npa_688_revision_id,
    dict_revision_id, effective_from)
VALUES (901, 'v1-smoke', 901, 902, 903, '2026-01-01');

INSERT INTO oopt (id, name, category_code, category_name, founded_on, region)
VALUES (901, 'Тестовый нацпарк (smoke)', 'nacionalny_park', 'Национальный парк', '1990-01-01', 'Регион');

INSERT INTO oopt_zone (id, oopt_id, zone_code, zone_name)
VALUES (901, 901, 'np_recreational', 'Рекреационная зона');

INSERT INTO dict_norm_an (id, revision_id, table_no, row_no, item_no, item_name, an_m2, source_ref)
VALUES (901, 903, 1, 10, 10, 'Участки, не оборудованные настилами', 15000,
    'приказ 688, прил. 3, табл. 1, п. 3');

INSERT INTO evidence_document (id, oopt_id, doc_kind, title)
VALUES (901, 901, 'cadastre_extract', 'Выписка из кадастра');

INSERT INTO tourist_object (id, oopt_id, zone_id, name, object_kind, bcc_variant,
    area_m2, area_evidence_id, access_hours_per_day, avg_stay_hours, an_norm_id, an_choice_reason)
VALUES (901, 901, 901, 'Смотровая площадка (smoke)', 'areal', 'V1_AREAL',
    10000, 901, 9, 1.6, 901, 'Т1 поз. 10, настилов нет');

INSERT INTO tourist_object (id, oopt_id, zone_id, name, object_kind, bcc_variant,
    ts_hours, group_size, availability_justification)
VALUES (902, 901, 901, 'Маршрут (smoke)', 'linear', 'V3_LINEAR_FIXED', 10, 12,
    'Регламент: вход закрывается в 20:00');

INSERT INTO tourist_object (id, oopt_id, zone_id, name, object_kind, bcc_variant,
    ts_hours, group_size, availability_justification)
VALUES (903, 901, 901, 'Маршрут закрытый (smoke)', 'linear', 'V3_LINEAR_FIXED', 2, 12,
    'Зимний регламент');

INSERT INTO route_leg (object_id, leg_no, length_km, group_gap_km, dg_justification,
    leg_duration_hours, speed_kmh, stay_days)
VALUES (902, 1, 12, 2, 'Приказ по парку № 5', 3, 4, 1);

INSERT INTO calculation (id, oopt_id, formula_version_id, dict_revision_id, period_year, season,
    time_unit, t_days, version_no, status, input_snapshot, created_by)
VALUES (901, 901, 901, 903, 2026, 'summer', 'year', 365, 1, 'draft', '{}'::jsonb, 901);

-- ---------------------------------------------------------------------------
-- 1. g_p: floor по П п. 16. v=4, Ts=10, Td=3, DG=2 → 1 + floor(14) = 15.
-- ---------------------------------------------------------------------------

INSERT INTO calculation_object (id, calculation_id, object_id, bcc_variant, bcc, pcc, rcc, t_days)
VALUES (901, 901, 902, 'V3_LINEAR_FIXED', 109500, 91750, 46242, 365);

INSERT INTO calculation_leg (calculation_object_id, leg_no, dt_km, dg_km, td_h, ts_hours, v_kmh, stay_days)
VALUES (901, 1, 12, 2, 3, 10, 4, 1);

DO $$
DECLARE v_gp integer;
BEGIN
    SELECT g_p INTO v_gp FROM calculation_leg WHERE calculation_object_id = 901;
    IF v_gp <> 15 THEN
        RAISE EXCEPTION 'FAIL g_p: expected 15, got %', v_gp;
    END IF;
    RAISE NOTICE 'OK g_p floor = %', v_gp;
END $$;

-- ---------------------------------------------------------------------------
-- 2. Отрицательная скобка: v=4, Ts=2, Td=3 → 1 + floor(-2) = -1 → clamp 0 (A-08).
-- ---------------------------------------------------------------------------

INSERT INTO calculation_object (id, calculation_id, object_id, bcc_variant, bcc, pcc, rcc, t_days)
VALUES (902, 901, 903, 'V3_LINEAR_FIXED', 0, 0, 0, 365);

INSERT INTO calculation_leg (calculation_object_id, leg_no, dt_km, dg_km, td_h, ts_hours, v_kmh, stay_days)
VALUES (902, 1, 12, 2, 3, 2, 4, 1);

DO $$
DECLARE v_gp integer;
BEGIN
    SELECT g_p INTO v_gp FROM calculation_leg WHERE calculation_object_id = 902;
    IF v_gp <> 0 THEN
        RAISE EXCEPTION 'FAIL g_p clamp: expected 0, got %', v_gp;
    END IF;
    RAISE NOTICE 'OK g_p clamp at zero = %', v_gp;
END $$;

-- ---------------------------------------------------------------------------
-- 3. Агрегат: утверждение при rcc_oopt <> sum(rcc) должно упасть.
-- ---------------------------------------------------------------------------

UPDATE calculation SET rcc_oopt = 999 WHERE id = 901;

DO $$
BEGIN
    BEGIN
        UPDATE calculation SET status = 'on_approval', submitted_at = now() WHERE id = 901;
        UPDATE calculation SET status = 'approved', approved_at = now(), approved_by = 902 WHERE id = 901;
        SET CONSTRAINTS ALL IMMEDIATE;
        RAISE EXCEPTION 'FAIL aggregate: approved with wrong sum';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'OK aggregate mismatch rejected';
    END;
END $$;

-- ---------------------------------------------------------------------------
-- 4. Агрегат верный: 46242 + 0 = 46242 → утверждение проходит.
-- ---------------------------------------------------------------------------

UPDATE calculation SET rcc_oopt = 46242 WHERE id = 901;
UPDATE calculation SET status = 'on_approval', submitted_at = now() WHERE id = 901;
UPDATE calculation SET status = 'approved', approved_at = now(), approved_by = 902 WHERE id = 901;
SET CONSTRAINTS ALL IMMEDIATE;
DO $$ BEGIN RAISE NOTICE 'OK approved with correct aggregate'; END $$;

-- ---------------------------------------------------------------------------
-- 5. Утверждённый расчёт неизменяем.
-- ---------------------------------------------------------------------------

DO $$
BEGIN
    BEGIN
        UPDATE calculation SET rcc_oopt = 1 WHERE id = 901;
        RAISE EXCEPTION 'FAIL immutability: approved row updated';
    EXCEPTION WHEN restrict_violation THEN
        RAISE NOTICE 'OK approved calculation immutable';
    END;
END $$;

-- ---------------------------------------------------------------------------
-- 6. Результаты утверждённого расчёта неизменяемы.
-- ---------------------------------------------------------------------------

DO $$
BEGIN
    BEGIN
        UPDATE calculation_object SET rcc = 1 WHERE id = 901;
        RAISE EXCEPTION 'FAIL immutability: object result updated';
    EXCEPTION WHEN restrict_violation THEN
        RAISE NOTICE 'OK approved object result frozen';
    END;
END $$;

-- ---------------------------------------------------------------------------
-- 7. Вторая утверждённая версия на тот же период запрещена.
-- Вставляется черновиком, затем проходит статусную машину до approved.
-- ---------------------------------------------------------------------------

INSERT INTO calculation (id, oopt_id, formula_version_id, dict_revision_id, period_year, season,
    time_unit, t_days, version_no, rcc_oopt, input_snapshot, created_by)
VALUES (902, 901, 901, 903, 2026, 'summer', 'year', 365, 2, 0, '{}'::jsonb, 901);

UPDATE calculation SET status = 'on_approval', submitted_at = now() WHERE id = 902;

DO $$
BEGIN
    BEGIN
        UPDATE calculation SET status = 'approved', approved_at = now(), approved_by = 902 WHERE id = 902;
        SET CONSTRAINTS ALL IMMEDIATE;
        RAISE EXCEPTION 'FAIL uniqueness: two approved versions';
    EXCEPTION WHEN unique_violation THEN
        RAISE NOTICE 'OK only one approved version per period';
    END;
END $$;

-- ---------------------------------------------------------------------------
-- 7a. Вставка сразу со статусом approved запрещена (обход статусной машины).
-- ---------------------------------------------------------------------------

DO $$
BEGIN
    BEGIN
        INSERT INTO calculation (oopt_id, formula_version_id, dict_revision_id, period_year, season,
            time_unit, t_days, version_no, status, rcc_oopt, input_snapshot, created_by,
            approved_at, approved_by)
        VALUES (901, 901, 903, 2026, 'autumn', 'year', 365, 1, 'approved', 0, '{}'::jsonb, 901, now(), 902);
        RAISE EXCEPTION 'FAIL status: insert as approved accepted';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'OK insert as approved rejected';
    END;
END $$;

-- ---------------------------------------------------------------------------
-- 8. Cf > 1 для экологического фактора запрещён, для Cf_socec разрешён (A-04).
-- ---------------------------------------------------------------------------

INSERT INTO calculation (id, oopt_id, formula_version_id, dict_revision_id, period_year, season,
    time_unit, t_days, version_no, input_snapshot, created_by)
VALUES (903, 901, 901, 903, 2026, 'year', 'year', 365, 1, '{}'::jsonb, 901);

DO $$
BEGIN
    BEGIN
        INSERT INTO calculation_object (calculation_id, object_id, bcc_variant, bcc, pcc, rcc, t_days, cf_neco1)
        VALUES (903, 901, 'V1_AREAL', 1, 1, 1, 365, 1.2);
        RAISE EXCEPTION 'FAIL cf: cf_neco1 > 1 accepted';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'OK cf_neco1 > 1 rejected';
    END;
END $$;

INSERT INTO calculation_object (calculation_id, object_id, bcc_variant, bcc, pcc, rcc, t_days, cf_socec)
VALUES (903, 901, 'V1_AREAL', 1, 1, 1, 365, 1.25);

DO $$ BEGIN RAISE NOTICE 'OK cf_socec > 1 accepted'; END $$;

-- ---------------------------------------------------------------------------
-- 9. Au = 0 допустим только с признаком закрытой зоны (A-03).
-- ---------------------------------------------------------------------------

DO $$
BEGIN
    BEGIN
        UPDATE calculation_object SET au = 0 WHERE calculation_id = 903;
        RAISE EXCEPTION 'FAIL au: au=0 accepted without closed zone';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'OK au = 0 rejected without is_closed_zone';
    END;
END $$;

-- ---------------------------------------------------------------------------
-- 10. Пустая норма An (прочерк в Т3) не подставляется нулём.
-- ---------------------------------------------------------------------------

DO $$
BEGIN
    BEGIN
        INSERT INTO dict_norm_an (revision_id, table_no, row_no, forest_group, soil_moisture,
            age_group, drainage, an_m2, source_ref)
        VALUES (903, 3, 10, 'Липовые леса', 'на сырых почвах', 'mid', 'overwet', 0,
            'приказ 688, прил. 3, табл. 3, п. 5');
        RAISE EXCEPTION 'FAIL an_m2: zero norm accepted';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'OK zero An rejected';
    END;
END $$;

-- ---------------------------------------------------------------------------
-- 11. Аудит append-only.
-- ---------------------------------------------------------------------------

DO $$
BEGIN
    BEGIN
        DELETE FROM audit_log WHERE id = (SELECT min(id) FROM audit_log);
        RAISE EXCEPTION 'FAIL audit: delete allowed';
    EXCEPTION WHEN restrict_violation THEN
        RAISE NOTICE 'OK audit_log append-only';
    END;
END $$;

DO $$
DECLARE v_n bigint;
BEGIN
    SELECT count(*) INTO v_n FROM audit_log WHERE table_name IN (
        'app_user', 'npa_revision', 'formula_version', 'dict_norm_an', 'oopt',
        'oopt_zone', 'evidence_document', 'tourist_object', 'route_leg'
    ) AND record_pk IN ('901', '902', '903');
    IF v_n = 0 THEN
        RAISE EXCEPTION 'FAIL audit: no rows written by triggers';
    END IF;
    RAISE NOTICE 'OK audit rows written by triggers: %', v_n;
END $$;

-- ---------------------------------------------------------------------------
-- 12. Объект ООПТ A нельзя поставить в зону ООПТ B (составной FK).
-- ---------------------------------------------------------------------------

DO $$
DECLARE
    v_oopt_b  bigint;
    v_zone_b  bigint;
BEGIN
    INSERT INTO oopt (name, category_code, category_name, founded_on, region)
    VALUES ('Тестовый нацпарк B (smoke)', 'nacionalny_park', 'Национальный парк', '1990-01-01', 'Регион')
    RETURNING id INTO v_oopt_b;

    INSERT INTO oopt_zone (oopt_id, zone_code, zone_name)
    VALUES (v_oopt_b, 'np_recreational', 'Рекреационная зона B')
    RETURNING id INTO v_zone_b;

    BEGIN
        INSERT INTO tourist_object (oopt_id, zone_id, name, object_kind, bcc_variant,
            ts_hours, group_size, availability_justification)
        VALUES (901, v_zone_b, 'Чужой маршрут (smoke)', 'linear', 'V3_LINEAR_FIXED',
            10, 12, 'Регламент');

        RAISE EXCEPTION 'FAIL zone: object of oopt 901 accepted in zone of another oopt';
    EXCEPTION WHEN foreign_key_violation THEN
        RAISE NOTICE 'OK cross-oopt zone rejected';
    END;
END $$;

-- ---------------------------------------------------------------------------
-- 13. Зона не соответствует категории ООПТ (триггер oopt_zone).
-- ---------------------------------------------------------------------------

DO $$
DECLARE
    v_oopt_b bigint;
BEGIN
    SELECT id INTO v_oopt_b FROM oopt WHERE name = 'Тестовый нацпарк B (smoke)';

    BEGIN
        INSERT INTO oopt_zone (oopt_id, zone_code, zone_name)
        VALUES (v_oopt_b, 'strict_no_intervention', 'Чужая зона (smoke)');

        RAISE EXCEPTION 'FAIL zone: strict_no_intervention accepted for nacionalny_park';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'OK zone_code vs oopt category rejected';
    END;
END $$;

-- ---------------------------------------------------------------------------
-- 14. Редакция не того вида в formula_version (триггер).
-- ---------------------------------------------------------------------------

DO $$
BEGIN
    BEGIN
        INSERT INTO formula_version (code, npa_1811_revision_id, npa_688_revision_id,
            dict_revision_id, effective_from)
        VALUES ('v-bad-smoke', 903, 902, 903, '2027-01-01');

        RAISE EXCEPTION 'FAIL revisions: csv_set accepted as npa_1811_revision_id';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'OK formula_version revision kind rejected';
    END;
END $$;

-- ---------------------------------------------------------------------------
-- 15. Объект из чужого ООПТ в расчёте (триггер calculation_object).
-- ---------------------------------------------------------------------------

DO $$
DECLARE
    v_calc_b bigint;
BEGIN
    INSERT INTO calculation (oopt_id, formula_version_id, dict_revision_id, period_year,
        season, time_unit, t_days, version_no, status, input_snapshot, created_by)
    SELECT b.id, 901, 903, 2027, 'summer', 'year', 365, 1, 'draft', '{}'::jsonb, 901
    FROM oopt b WHERE b.name = 'Тестовый нацпарк B (smoke)'
    RETURNING id INTO v_calc_b;

    BEGIN
        INSERT INTO calculation_object (calculation_id, object_id, bcc_variant,
            bcc, pcc, rcc, t_days)
        VALUES (v_calc_b, 901, 'V1_AREAL', 10, 10, 10, 365);

        RAISE EXCEPTION 'FAIL oopt: object of oopt 901 accepted into calculation of another oopt';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'OK cross-oopt calculation_object rejected';
    END;
END $$;

-- ---------------------------------------------------------------------------
-- 16. Однодневный участок не длится больше суток.
-- ---------------------------------------------------------------------------

DO $$
BEGIN
    BEGIN
        INSERT INTO route_leg (object_id, leg_no, length_km, group_gap_km, dg_justification,
            leg_duration_hours, speed_kmh, stay_days, is_single_day)
        VALUES (902, 90, 12, 2, 'Приказ', 3, 4, 5, true);

        RAISE EXCEPTION 'FAIL single_day: stay_days = 5 accepted with is_single_day = true';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'OK is_single_day vs stay_days rejected';
    END;
END $$;

-- ---------------------------------------------------------------------------
-- 17. Пара «категория × зона» в справочнике Iz/Is.
-- ---------------------------------------------------------------------------

DO $$
BEGIN
    BEGIN
        INSERT INTO dict_zone_coef (revision_id, coef_kind, row_no, oopt_category_code,
            oopt_category_name, zone_code, zone_name, value, source_ref)
        VALUES (903, 'iz', 90, 'zapovednik', 'Заповедник', 'np_recreational',
            'Рекреационная зона', 1, 'приказ 688, прил. 3, табл. 4, п. 2');

        RAISE EXCEPTION 'FAIL dict pair: np_recreational accepted for zapovednik';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'OK dict_zone_coef category/zone pair rejected';
    END;
END $$;

-- ---------------------------------------------------------------------------
-- 18. updated_at обновляется триггером, а не приложением.
-- ---------------------------------------------------------------------------

DO $$
DECLARE
    v_after timestamptz;
BEGIN
    -- now() внутри транзакции константен, поэтому сравниваем с тем значением,
    -- которое приложение попыталось записать: триггер обязан его перезаписать.
    UPDATE tourist_object SET updated_at = '2020-01-01' WHERE id = 902;

    SELECT updated_at INTO v_after FROM tourist_object WHERE id = 902;

    IF v_after = '2020-01-01' THEN
        RAISE EXCEPTION 'FAIL updated_at: trigger did not overwrite the value (%)', v_after;
    END IF;

    RAISE NOTICE 'OK updated_at maintained by trigger';
END $$;

ROLLBACK;
