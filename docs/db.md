# Модель данных: схема PostgreSQL

Проектный документ. Продуктовый код (Django-приложения, миграции, тесты) не
входит в сдачу — здесь только DDL, обоснования и маппинг на нормативные
обозначения.

Связанные документы:
- `docs/formulas.md` — формулы `F-01…F-33`, иерархия `RCC → PCC → BCC`, округление;
- `docs/variables.md` — реестр обозначений, единицы, дефолты, пробелы `G-01…G-22`;
- `docs/dictionaries.md` — таблицы Т1–Т5, ключи поиска, версионирование CSV;
- `docs/open_questions.md` — вопросы `Q-01…Q-12` и допущения по умолчанию.

Артефакты:
- `schema/schema.sql` — DDL, 18 таблиц, индексы, триггеры, комментарии;
- `schema/erd.mmd` — Mermaid ER-диаграмма;
- `schema/smoke_test.sql` — 21 проверка инвариантов, выполняются на живой БД.

Обозначения НПА в тексте сохранены как в `docs/variables.md`: `МР_Ч`, `Cf_удв`,
`Cf_усл.инфр`, `g_p min`. Имена полей — ASCII snake_case; соответствие
«обозначение → поле» — раздел 3.

---

## 1. Границы модели

| Входит | Не входит |
|---|---|
| Структура хранения входов, справочников и результатов расчёта | Реализация формул (это код, а не схема) |
| Ограничения целостности и диапазонов на уровне БД | UI, отчёты, экспорт |
| Версионирование нормативки и формул | Загрузка CSV (management-команда, раздел 9) |
| Неизменяемость утверждённых расчётов | Аутентификация (используется `django.contrib.auth`-механика) |
| Аудит изменений | Интеграции с внешними системами |

Ограничения проекта: не более ~18 таблиц, без микросервисов, авторизация
простая (сотрудник парка / администратор справочников / утверждающий).

### 1.1. Что проверяет БД, а что приложение

Разделение явное, потому что «ограничения целостности на уровне БД» без
границы читаются как обещание, которого DDL не даёт.

| Инвариант | Где проверяется | Чем |
|---|---|---|
| Диапазоны и взаимоисключение полей строки | БД | `CHECK` |
| Зона принадлежит тому же ООПТ, что и объект | БД | составной FK `tourist_object (zone_id, oopt_id)` |
| `zone_code` допустим для категории ООПТ | БД | `fn_oopt_zone_category_guard`, `ck_dict_zone_coef_pair` |
| Редакция акта в `formula_version` нужного вида | БД | `fn_formula_version_revisions` |
| Объект расчёта из того же ООПТ, что и расчёт | БД | `fn_calculation_object_oopt_guard` |
| Неизменяемость утверждённого расчёта, агрегат `RCC_ООПТ` | БД | триггеры § 8.2–8.4, 8.11 |
| `updated_at` | БД | `trg_touch_tourist_object` |
| Ссылочная целостность справочника: `dict_zone_coef` покрывает все зоны ООПТ | приложение | загрузчик + отчёт о пробелах; FK на `zone_code` невозможен — справочник версионируется, зона нет |
| Заполненность `input_snapshot` до утверждения | приложение | оркестрация расчёта (Э7) |
| `An` выбрана из применимой таблицы Т1/Т2/Т3 | приложение | ручной выбор с обоснованием (Q-09) |

Всё, что помечено «приложение», в DDL не выражено намеренно: либо проверка
требует внешних данных, либо мешает версионированию. Молчаливых пробелов нет —
непроверяемое перечислено здесь.

---

## 2. Состав: 18 таблиц

| № | Таблица | Группа | Обоснование (одна строка) |
|---|---|---|---|
| 1 | `app_user` | доступ | Пользователь с ролью и привязкой к ООПТ — П п. 4 различает считающее учреждение и утверждающий орган. |
| 2 | `npa_revision` | справочники | Версия нормативного артефакта (редакция 1811, редакция 688, набор CSV) с датами действия и контрольной суммой — G-20, `dictionaries.md` § 9. |
| 3 | `formula_version` | справочники | Версия расчётной цепочки: режимы округления, floor для `g_p`, состав произведения `Cf` — без них расчёт невоспроизводим через 5 лет (П п. 5, G-19). |
| 4 | `dict_norm_an` | справочники | Нормы `An` из Т1/Т2/Т3 в одной таблице с дискриминатором `table_no`: 20 + 11 + 40 = 71 строка (Т3 развёрнута в возраст × увлажнённость) — Пр3 пп. 3–5. |
| 5 | `dict_zone_coef` | справочники | Коэффициенты `Iz` (Т4) и `Is` (Т5) с категорией ООПТ, зоной и сезоном — Пр3 п. 2. |
| 6 | `oopt` | территория | ООПТ: категория, дата создания (дефолты «моложе года / 3 лет»), наличие населённых пунктов в 3 км — G-18. |
| 7 | `oopt_zone` | территория | Функциональная зона ООПТ — ключ подстановки `Iz`/`Is`. |
| 8 | `tourist_object` | территория | Туристский объект: площадной/линейный, вид для `An`, режим доступности, выбранная ветка `BCC`, `A`, `T`, `Td`, `Ts`, `GS` — П п. 2, 12–17. |
| 9 | `route_leg` | территория | Однодневный участок `p`: `DT_p`, `DG_p`, `Td_p`, `v_p`, `t_p` — без него V2/V3/V4 не считаются (П п. 14–17). |
| 10 | `evidence_document` | первичка | Документ-подтверждение: приказ, паспорт маршрута, протокол лаборатории, журнал обращений, табель — G-14, G-16. |
| 11 | `factor_measurement` | первичка | Годовые `Lm1…Lm8`, `Tm1…Tm8`, `Lm13/14`, `Tm13/14`, `N_разрешений` с обязательной ссылкой на документ — Пр2 п. 4–11, 20, 23–26. |
| 12 | `visitor_survey` | первичка | Кампания опроса посетителей: `Tm9…Tm12` и `Lm9…Lm12` одним блоком + проверка охвата — Пр2 п. 15–19. |
| 13 | `staff_snapshot` | первичка | `N_ЧФАКТ` и `N_ЧШТАТ` на 31.12 года, предшествующего расчёту — Пр1 п. 3. |
| 14 | `infrastructure_object` | первичка | Поштучный учёт `N_real` и `N_plan` с указанием источника — защита от двойного счёта (Q-12, G-17). |
| 15 | `calculation` | расчёт | Версия расчёта: период, `t`, `MC` и его входы, статус, JSONB-снимок входов, агрегат `RCC_ООПТ`. |
| 16 | `calculation_object` | расчёт | Результат по объекту: `BCC`, `PCC`, `RCC`, `Au`, `Rf`, `g_p min`, все `Cf_*`. |
| 17 | `calculation_leg` | расчёт | Зафиксированные входы по участкам и посчитанное `g_p` — трассировка V2/V3/V4. |
| 18 | `audit_log` | аудит | Append-only журнал: кто, когда, что было и стало (JSONB-дифф). |

Влезло в лимит за счёт двух слияний: Т1+Т2+Т3 → `dict_norm_an`,
Т4+Т5 → `dict_zone_coef`. Альтернатива из 20 таблиц (три отдельных
справочника `An`) отклонена: ключи Т1/Т2/Т3 различаются, но структура
«норма + источник» одна, а лимит — 18.

### 2.1. Почему не больше и не меньше

- Отдельная таблица под каждую таблицу НПА (Т1…Т5) дала бы 20 таблиц и три
  почти идентичных DDL.
- Событийный регистр (каждое закрытие, каждая проба, каждое обращение —
  отдельной строкой) дал бы ещё 3–4 таблицы. Отклонено: НПА оперирует
  средними за 3 года (Пр2 п. 4–11), а сами события остаются в
  документе-подтверждении. Помечено `ASSUMPTION` A-DB-01 (раздел 10).
- Справочник лимитирующих факторов отдельной таблицей не нужен: перечень
  фиксирован НПА (Пр2 п. 3, 14), а «перечень определяет учреждение»
  (Пр2 п. 12) выражается через `NULL` в неприменённых `Cf_*`, а не через
  строки справочника.

---

## 3. Маппинг «переменная НПА → поле»

Единицы измерения — по `docs/variables.md`. Где единица в НПА не указана,
она выведена из смысла величины и помечена `(анализ)`.

### 3.1. Верхний уровень (П п. 6–10)

| Обозначение | Смысл | Ед. изм. | Поле | Тип |
|---|---|---|---|---|
| `RCC_ООПТ` | ПДРЕ ООПТ в целом | человек в единицу времени, целое | `calculation.rcc_oopt` | `integer` |
| `RCC_qm` | ПДРЕ объекта `m` в сумме по ООПТ | человек в единицу времени, целое | `calculation_object.rcc` (агрегируется по `calculation_id`) | `integer` |
| `m` | Порядковый номер объекта | — | `tourist_object.id` / `calculation_object.object_id` | `bigint` |
| `RCC_q` | ПДРЕ туристского объекта | человек в единицу времени, целое | `calculation_object.rcc` | `integer` |
| `PCC_q` | Потенциальная рекреационная ёмкость | человек в единицу времени, целое | `calculation_object.pcc` | `integer` |
| `BCC_q` | Базовая рекреационная ёмкость | человек в единицу времени, целое | `calculation_object.bcc` + `bcc_variant` | `integer` + `varchar` |
| `MC` | Коэффициент управленческой ёмкости | доли от единицы | `calculation.mc` | `numeric(6,4)` |
| `Cf_n` | Поправочный коэффициент по фактору | доли от единицы | `calculation_object.cf_*` (набор колонок) | `numeric(6,4)` |
| `Π Cf_n` | Произведение применённых факторов | доли от единицы | `calculation_object.cf_product` | `numeric(10,8)` |
| `n` (П п. 10) | Количество применённых факторов | единиц | `count(cf_* IS NOT NULL)` — вычисляется, не хранится | — |

`q` и `m` в НПА обозначают один и тот же объект (G-13) — в модели одна
сущность `tourist_object`, два имени не размножаются.

### 3.2. Площадной объект (П п. 12–13)

| Обозначение | Смысл | Ед. изм. | Поле | Тип |
|---|---|---|---|---|
| `BCC_qs` | Базовая ёмкость площадного объекта | человек в единицу времени, целое | `calculation_object.bcc` при `bcc_variant='V1_AREAL'` | `integer` |
| — | Вид площадного объекта — ключ подбора `An` | — | `tourist_object.object_type_code` (`viewpoint`, `parking`, `museum_*`, `beach*`, `unequipped_area`, …) | `varchar(30)` |
| `A` | Площадь объекта, на которой осуществляется туризм | м² | `tourist_object.area_m2` | `numeric(14,2)` |
| — | Документ, подтверждающий `A` | — | `tourist_object.area_evidence_id` → `evidence_document` | `bigint` NOT NULL для V1 |
| `Au` | Площадь на одного посетителя | м²/чел | `calculation_object.au` | `numeric(12,2)` |
| `Rf` | Коэффициент возвращения | безразмерный | `calculation_object.rf` | `numeric(8,4)` |
| `t` | Дней в рассматриваемой единице времени | дней | `calculation.t_days` | `numeric(6,2)` |
| — | Единица времени результата | — | `calculation.time_unit` | `varchar(10)` |
| `T` | Часов в сутки, когда объект доступен | часов | `tourist_object.access_hours_per_day` | `numeric(5,2)` |
| `Td` | Среднее время пребывания посетителя | часов | `tourist_object.avg_stay_hours` | `numeric(5,2)` |

### 3.3. Линейный объект (П п. 14–17)

| Обозначение | Смысл | Ед. изм. | Поле | Тип |
|---|---|---|---|---|
| `BCC_qp1` | Ветка «без ограничения времени» | человек в единицу времени, целое | `calculation_object.bcc` при `V2_LINEAR_UNLIMITED` | `integer` |
| `BCC_qp2` | Ветка «фиксированные окна» | человек в единицу времени, целое | `calculation_object.bcc` при `V3_LINEAR_FIXED` | `integer` |
| `BCC_qp3` | Автономный многодневный маршрут | человек в единицу времени, целое | `calculation_object.bcc` при `V4_LINEAR_AUTONOMOUS` | `integer` |
| `DT_p` | Длина однодневного участка `p` | км | `route_leg.length_km`; снимок `calculation_leg.dt_km` | `numeric(8,3)` |
| `DG_p` | Оптимальное расстояние между группами | км | `route_leg.group_gap_km` + `dg_justification`; снимок `calculation_leg.dg_km` | `numeric(8,3)` |
| `Ts` | Световой день / время доступности маршрута | часов | `tourist_object.ts_hours`; снимок `calculation_leg.ts_hours` | `numeric(5,2)` |
| `Td_p` | Среднее время прохождения участка | часов | `route_leg.leg_duration_hours`; снимок `calculation_leg.td_h` | `numeric(5,2)` |
| `v_p` | Средняя скорость по участку | км/ч | `route_leg.speed_kmh`; снимок `calculation_leg.v_kmh` | `numeric(5,2)` |
| `t_p` | Дней пребывания на маршруте | дней | `route_leg.stay_days`; снимок `calculation_leg.stay_days` | `numeric(5,2)` |
| `GS` | Человек в группе, включая сопровождающих | человек | `tourist_object.group_size` | `numeric(5,2)` |
| `p` | Номер однодневного участка | — | `route_leg.leg_no` / `calculation_leg.leg_no` | `smallint` |
| `g_p` | Максимальное количество групп в сутки | единиц, целое | `calculation_leg.g_p` (generated) | `integer` |
| `g_p min` | Минимум `g_p` по участкам | единиц, целое | `calculation_object.gp_min` | `integer` |
| — | Вклад участка в сумму `BCC` | человек в единицу времени | `calculation_leg.bcc_term` | `numeric(14,4)` |

`Ts` дублируется в `calculation_leg`, потому что `g_p` — generated column:
формула П п. 16 требует `Ts` и `Td_p` в одной строке, а `calculation_leg`
не имеет FK на `tourist_object`. Дублирование — цена того, что floor-формула
проверяется БД, а не только кодом.

`calculation_leg.bcc_term` — слагаемое суммы по `p`, не результат:
V2 — `(DT_p/DG_p) × (Ts/Td_p)`, V3 — `g_p × GS`; умножение на `t/t_p`
и суммирование делает приложение. Хранится, чтобы дерево расчёта (экран 5)
показывало вклад каждого участка без пересчёта из входов.

### 3.4. Управленческая ёмкость (Пр1)

| Обозначение | Смысл | Ед. изм. | Поле | Тип |
|---|---|---|---|---|
| `МР_Ч` | Параметр по человеческим ресурсам | доли от единицы | `calculation.mp_ch` | `numeric(6,4)` |
| `МР_И` | Параметр по инфраструктуре | доли от единицы | `calculation.mp_i` | `numeric(6,4)` |
| `N_ЧФАКТ` | Фактически занятые штатные единицы на 31.12 | занятых штатных единиц | `staff_snapshot.n_chfakt`; снимок `calculation.n_chfakt` | `integer` |
| `N_ЧШТАТ` | Единиц по организационно-штатной структуре | единиц | `staff_snapshot.n_chshtat`; снимок `calculation.n_chshtat` | `integer` |
| `N_real` | Имеющийся объект инфраструктуры | единиц | строка `infrastructure_object` с `kind='real'` | — |
| `N_plan` | Планируемый объект инфраструктуры (3 года) | единиц | строка `infrastructure_object` с `kind='plan'` | — |
| `N_Иreal` | Сумма имеющихся объектов | единиц | `count(*) WHERE kind='real'`; снимок `calculation.n_i_real` | `integer` |
| `N_Иplan` | Сумма планируемых объектов | единиц | `count(*) WHERE kind='plan'`; снимок `calculation.n_i_plan` | `integer` |

`MC`, `МР_Ч`, `МР_И` — на уровне `calculation`, не объекта: коэффициент
управленческой ёмкости считается один раз на ООПТ и период, все объекты
умножаются на одно значение.

Строка `infrastructure_object` несёт не число, а факт существования объекта
(`N_Иreal = count(*)`), поэтому «сколько объектов» задаётся количеством строк.
Поля, различающие две ветки:

| Поле | `kind='real'` | `kind='plan'` | Основание |
|---|---|---|---|
| `source_kind` | `NULL` | `NOT NULL` (`institution_data` / `rec_plan` / `oez_planning`) | Пр1 п. 8 — три источника без приоритета (G-17, Q-12) |
| `planned_year` | `NULL` | `NOT NULL`, 2000–2100 | Пр1 п. 7 — горизонт 3 года |
| `evidence_id` | `NOT NULL` | `NOT NULL` | акт инвентаризации либо документ плана |

Взаимоисключение зафиксировано `ck_infrastructure_object_shape`: реальный
объект не может иметь план-атрибутов, плановый — не может их не иметь.
Без этого `N_plan` учитывал бы объекты без источника, что прямо запрещено
Пр1 п. 8.

### 3.5. Экологические факторы (Пр2 п. 2–12)

| Обозначение | Ед. изм. | Поле | Тип |
|---|---|---|---|
| `Cf_eco` | доли от единицы | `calculation_object.cf_eco` | `numeric(6,4)` |
| `Cf_neco` | доли от единицы | общее обозначение для `cf_neco1…8`; отдельного поля нет | — |
| `Cf_neco1` | доли от единицы | `calculation_object.cf_neco1` | `numeric(6,4)` |
| `Cf_neco2` | доли от единицы | `calculation_object.cf_neco2` | `numeric(6,4)` |
| `Cf_neco3` | доли от единицы | `calculation_object.cf_neco3` | `numeric(6,4)` |
| `Cf_neco4` | доли от единицы | `calculation_object.cf_neco4` | `numeric(6,4)` |
| `Cf_neco5` | доли от единицы | `calculation_object.cf_neco5` | `numeric(6,4)` |
| `Cf_neco6` | доли от единицы | `calculation_object.cf_neco6` | `numeric(6,4)` |
| `Cf_neco7` | доли от единицы | `calculation_object.cf_neco7` | `numeric(6,4)` |
| `Cf_neco8` | доли от единицы | `calculation_object.cf_neco8` | `numeric(6,4)` |
| `Lm1` | суток | `factor_measurement.value` (`factor_code='lm1'`) | `numeric(14,2)` |
| `Tm1` | суток | `factor_measurement.value` (`'tm1'`) | `numeric(14,2)` |
| `Lm2` | суток | `factor_measurement.value` (`'lm2'`) | `numeric(14,2)` |
| `Tm2` | суток | `factor_measurement.value` (`'tm2'`) | `numeric(14,2)` |
| `Lm3л` | суток | `factor_measurement.value` (`'lm3_l'`) | `numeric(14,2)` |
| `Lm3п` | суток | `factor_measurement.value` (`'lm3_p'`) | `numeric(14,2)` |
| `Tm3` | суток | `factor_measurement.value` (`'tm3'`) | `numeric(14,2)` |
| `Lm4л` | метров | `factor_measurement.value` (`'lm4_l'`) | `numeric(14,2)` |
| `Tm4л` | метров | `factor_measurement.value` (`'tm4_l'`) | `numeric(14,2)` |
| `Lm4п` | м² | `factor_measurement.value` (`'lm4_p'`) | `numeric(14,2)` |
| `Tm4п` | м² | `factor_measurement.value` (`'tm4_p'`) | `numeric(14,2)` |
| `Lm5` | м² | `factor_measurement.value` (`'lm5'`) | `numeric(14,2)` |
| `Tm5` | м² | `factor_measurement.value` (`'tm5'`) | `numeric(14,2)` |
| `Lm6ч` | единиц (таксонов) | `factor_measurement.value` (`'lm6_ch'`) | `numeric(14,2)` |
| `Lm6м` | единиц (таксонов) | `factor_measurement.value` (`'lm6_m'`) | `numeric(14,2)` |
| `Tm6` | единиц (таксонов) | `factor_measurement.value` (`'tm6'`) | `numeric(14,2)` |
| `Lm7` | штук проб | `factor_measurement.value` (`'lm7'`) | `numeric(14,2)`, целое по CHECK |
| `Tm7` | штук проб | `factor_measurement.value` (`'tm7'`) | `numeric(14,2)`, целое по CHECK |
| `Lm8` | единиц (таксонов) | `factor_measurement.value` (`'lm8'`) | `numeric(14,2)` |
| `Tm8` | единиц (таксонов) | `factor_measurement.value` (`'tm8'`) | `numeric(14,2)` |

`Lm*`/`Tm*` — средние за 3 года либо годовой агрегат, поэтому `numeric`, а не
`integer`: `Lm6ч`, `Lm8` по определению средние по таксонам.

### 3.6. Социальные факторы (Пр2 п. 13–19)

| Обозначение | Ед. изм. | Поле | Тип |
|---|---|---|---|
| `Cf_soc` (групповой) | доли от единицы | `calculation_object.cf_soc_group` | `numeric(6,4)` |
| `Cf_удв` | доли от единицы | `calculation_object.cf_udv` | `numeric(6,4)` |
| `Cf_усл.инфр` | доли от единицы | `calculation_object.cf_usr_infr` | `numeric(6,4)` |
| `Cf_упр.действ` | доли от единицы | `calculation_object.cf_upr_deistv` | `numeric(6,4)` |
| `Cf_soc` (плотность контактов) | доли от единицы | `calculation_object.cf_soc_contacts` | `numeric(6,4)` |
| `Lm9` | человек | `visitor_survey.lm9` | `integer` |
| `Tm9` | человек | `visitor_survey.tm9` | `integer` |
| `Lm10` | человек | `visitor_survey.lm10` | `integer` |
| `Tm10` | человек | `visitor_survey.tm10` | `integer` |
| `Lm11` | человек | `visitor_survey.lm11` | `integer` |
| `Tm11` | человек | `visitor_survey.tm11` | `integer` |
| `Lm12` | человек | `visitor_survey.lm12` | `integer` |
| `Tm12` | человек | `visitor_survey.tm12` | `integer` |
| — | Посетителей за год (для охвата) | `visitor_survey.visitors_total` | `integer` |

Омоним `Cf_soc` разведён на два поля — `cf_soc_group` и `cf_soc_contacts`
(G-01, A-09). Это единственное место, где нормативная коллизия имён
зафиксирована структурно, а не комментарием.

### 3.7. Социально-экономический коэффициент (Пр2 п. 20–21)

| Обозначение | Ед. изм. | Поле | Тип |
|---|---|---|---|
| `Cf_socec` | доли от единицы (может быть > 1) | `calculation_object.cf_socec` | `numeric(8,4)` |
| `N_разрешений` | штук | `factor_measurement.value` (`'n_permits'`) | `numeric(14,2)`, целое по CHECK |
| `N_среднее_разрешений` | штук | `calculation.n_permits_avg_3y` | `numeric(10,2)` |

`Cf_socec` хранится всегда, даже когда не входит в произведение (A-07):
переключатель — `calculation.cf_socec_in_product`, значение по умолчанию
берётся из `formula_version.cf_socec_in_product`.

### 3.8. Социокультурные коэффициенты (Пр2 п. 22–27)

| Обозначение | Ед. изм. | Поле | Тип |
|---|---|---|---|
| `Cf_soccult` | доли от единицы | `calculation_object.cf_soccult` | `numeric(6,4)` |
| `Cf_soccult1` | доли от единицы | `calculation_object.cf_soccult1` | `numeric(6,4)` |
| `Cf_soccult2` | доли от единицы | `calculation_object.cf_soccult2` | `numeric(6,4)` |
| `Lm13` | штук | `factor_measurement.value` (`'lm13'`) | `numeric(14,2)`, целое по CHECK |
| `Tm13` | штук | `factor_measurement.value` (`'tm13'`) | `numeric(14,2)`, целое по CHECK |
| `Lm14` | штук | `factor_measurement.value` (`'lm14'`) | `numeric(14,2)`, целое по CHECK |
| `Tm14` | штук | `factor_measurement.value` (`'tm14'`) | `numeric(14,2)`, целое по CHECK |

Условие применения (Пр2 п. 27) — `oopt.has_nearby_settlements`. Если
`false`, `Cf_soccult = 1`, поля `cf_soccult1/2` остаются `NULL`.

### 3.9. Площадь на одного посетителя (Пр3)

| Обозначение | Ед. изм. | Поле | Тип |
|---|---|---|---|
| `An` | м²/чел | `dict_norm_an.an_m2`; выбранная строка — `tourist_object.an_norm_id`; снимок `calculation_object.an_m2` | `numeric(10,2)` |
| `Iz` | доли от единицы | `dict_zone_coef.value` (`coef_kind='iz'`); снимок `calculation_object.iz_share` | `numeric(4,2)` |
| `Is` | доли от единицы | `dict_zone_coef.value` (`coef_kind='is'`, по сезону); снимок `calculation_object.is_share` | `numeric(4,2)` |
| `Au` | м²/чел | `calculation_object.au` | `numeric(12,2)` |

Выбор таблицы `An` (Т1/Т2/Т3) — ручной, с обязательным обоснованием
(`tourist_object.an_choice_reason`, `dictionaries.md` § 8, Q-09). Калькулятор
показывает все применимые нормы и не выбирает сам.

### 3.10. Поля вне маппинга переменных

Разделы 3.1–3.9 маппят **обозначения НПА**. Остальные колонки DDL — реквизиты
сущностей, служебные и снимки. Они не выводятся из формул, поэтому в маппинг
не попали, но в модели нужны: без них нельзя ни выбрать норму, ни доказать,
откуда взято число.

| Таблица | Поле | Зачем |
|---|---|---|
| `oopt` | `category_code`, `category_name`, `region` | Категория — ключ подстановки `Iz`/`Is` (`dict_zone_coef.oopt_category_code`), Пр3 п. 2; регион — идентификация парка |
| `oopt` | `founded_on` | Дата создания: дефолты «моложе года» (Пр1 п. 4, 9) и «моложе 3 лет» (Пр2 п. 12) |
| `oopt` | `has_nearby_settlements`, `settlement_distance_measure` | Условие применения `Cf_soccult` (Пр2 п. 27) и G-18 |
| `oopt_zone` | `oopt_id`, `zone_code`, `zone_name`, `area_m2`, `created_at` | Зона ООПТ — ключ подстановки `Iz`/`Is`. `zone_code` — код формулировки Т4/Т5, соответствие задано в `dictionaries.md` § 6.1; `zone_name` дословно по положению об ООПТ и в поиск не входит. `not_applicable` — маркер «зон нет» для ООПТ иных категорий (`tourist_object.zone_id` — `NOT NULL`). Пара «категория × зона» проверяется `fn_oopt_zone_category_guard` (Пр3 п. 2) |
| `evidence_document` | `doc_kind`, `doc_number`, `doc_date`, `title`, `file_ref`, `created_by`, `checksum_sha256` | Реквизиты подтверждения: чем именно подтверждены `A`, `DG_p`, `Lm`/`Tm` (G-14, G-16) |
| `tourist_object` | `object_type_code`, `an_attrs`, `an_norm_id`, `area_evidence_id`, `an_choice_reason`, `availability_justification` | Подбор и обоснование нормы `An` (G-09, Q-09) и ветки `BCC` (G-21, Q-07) |
| `route_leg` | `leg_no`, `is_single_day` | Номер участка `p`; признак однодневного участка — ветки V2–V4 определены для участков в пределах суток (П п. 14) |
| `factor_measurement` | `factor_code`, `year`, `unit` | Ключ фактора (`lm1`…`tm14`, `n_permits`), год наблюдения, единица; `Lm`/`Tm` — один `numeric` на все факторы (§ 5.4) |
| `visitor_survey` | `period_start`, `period_end`, `visitors_total` | Период опроса и знаменатель проверки охвата ≥ 10 % (Пр2 п. 19) |
| `infrastructure_object` | `kind`, `source_kind`, `planned_year` | Разделение `N_real` / `N_plan`, источник плана и год ввода (Пр1 пп. 7–8, § 3.4) |
| `npa_revision` | `kind`, `act_number`, `act_date`, `revision_no`, `published_at`, `effective_to`, `checksum_sha256`, `source_ref`, `note` | Идентификация редакции акта и контрольная сумма набора CSV (`dictionaries.md` § 9) |
| `formula_version` | `code`, `npa_1811_revision_id`, `npa_688_revision_id`, `dict_revision_id`, `rounding_mode`, `gp_rounding`, `cf_eco_mode`, `cf_socec_in_product`, `cf_clamp_mode`, `default_t_days`, `effective_from`, `effective_to`, `note` | Режимы, которые НПА не задаёт: без них расчёт невоспроизводим (П п. 5, A-02, A-04, A-07, G-19) |
| `dict_norm_an` | `table_no`, `row_no`, `item_no`, `item_name`, `sub_item`, `zone_name`, `forest_group`, `soil_moisture`, `soil_types`, `age_group`, `drainage`, `an_basis`, `footnote_ref`, `source_ref` | Ключ поиска нормы и её след до строки таблицы НПА (Т1/Т2/Т3) |
| `dict_zone_coef` | `coef_kind`, `row_no`, `oopt_category_code`, `oopt_category_name`, `zone_code`, `zone_name`, `season`, `season_raw`, `source_ref` | Ключ поиска `Iz`/`Is`; `season_raw` хранит формулировку НПА рядом с кодом сезона |
| `calculation` | `version_no`, `supersedes_id`, `computed_at`, `submitted_at`, `approved_at`, `approved_by`, `created_by`, `note`, `cf_socec_in_product` | Версионирование и статусная машина (§ 8), след «кто считал и кто утверждал» (П п. 4) |
| `calculation_object` | `object_id`, `bcc_variant`, `t_days`, `exclusion_reason` | Привязка результата к объекту, зафиксированная ветка, снимок `t`, причина исключения при закрытой зоне (A-03) |
| `calculation_leg` | `leg_no`, `dt_km`…`stay_days`, `bcc_term` | Снимок входов участка: `g_p` — generated column, её входы должны лежать в той же строке (A-DB-02, § 3.3) |
| `audit_log` | `table_name`, `record_pk`, `action`, `actor_id`, `occurred_at`, `before`, `after`, `request_id` | Append-only журнал: кто, что, когда, с каким HTTP-запросом (§ 8.5) |
| `app_user` | `email`, `full_name`, `password`, `role`, `oopt_id`, `is_active`, `is_superuser`, `last_login` | `AUTH_USER_MODEL`; три роли (`park_employee`, `dict_admin`, `approver`) — `mockups/ui.md` § 0 |

Служебные поля без предметного смысла (`id`, `created_at`, `updated_at`)
не перечислены: они есть у всех таблиц и не участвуют ни в одной формуле.

---

## 4. Нормализация и JSONB: где что и почему

### 4.1. Три JSONB-поля

| Поле | Содержимое | Почему JSONB |
|---|---|---|
| `calculation.input_snapshot` | Полный снимок входов на момент расчёта: параметры объектов, участки, `Lm/Tm`, применённые строки справочников с `source_ref`, `t`, входы `MC` | Расчёт должен воспроизводиться через 5 лет (П п. 5). К тому времени первичка и справочники изменятся; снимок замораживает ровно то, что подставлялось, не требуя хранить историю каждой первичной записи |
| `audit_log.before` / `audit_log.after` | Дифф строки до и после изменения | Набор полей различается по 18 таблицам; отдельные колонки под каждую дали бы 18×N колонок при том, что аудит читают редко и целиком |
| `tourist_object.an_attrs` | Атрибуты подбора нормы: число мест в номере, звёздность, природная зона, группа пород, возрастная группа, дренированность | Ключи Т1/Т2/Т3 гетерогенны. Нормализация дала бы 8+ разреженных колонок и всё равно не покрыла бы все комбинации. В арифметике не участвует — только фильтр для показа применимых норм |

### 4.2. Что остаётся нормализованным

| Что | Почему не JSONB |
|---|---|
| `BCC`, `PCC`, `RCC`, `RCC_ООПТ` | По ним CHECK на неотрицательность, сравнения, `SUM` в триггере агрегата |
| `Cf_*`, `MC`, `МР_Ч`, `МР_И` | CHECK на диапазон `[0,1]` (A-04) — в JSONB CHECK по ключам неудобен и не индексируется |
| `Au`, `Rf`, `t_days` | Арифметика в `numeric`, проверка `au > 0 OR is_closed_zone` |
| `DT_p`, `DG_p`, `Td_p`, `v_p`, `t_p`, `g_p` | `g_p` — generated column с floor-формулой; в JSONB это невозможно |
| `Lm*`, `Tm*` | Связь «фактор → единица» проверяется CHECK; в JSONB единицы пришлось бы валидировать кодом |
| Справочники `An`, `Iz`, `Is` | Уникальные ключи, FK из `tourist_object`, триграммный поиск |

Правило: **JSONB — только там, где содержимое не участвует в арифметике и
не нуждается в ограничениях на уровне БД.** Всё, что входит в формулу,
нормализовано и типизировано.

### 4.3. Почему `input_snapshot` не заменяет нормализованные входы

Снимок — производная величина: он собирается из `tourist_object`,
`route_leg`, `factor_measurement`, `visitor_survey`, `staff_snapshot`,
`infrastructure_object`, `dict_norm_an`, `dict_zone_coef`. Если бы входы
хранились только в снимке, потерялись бы FK, CHECK и возможность
пересчитать по новым данным. Обратное тоже верно: нормализованные входы
меняются, поэтому для воспроизводимости нужен снимок. Дублирование
намеренное и одностороннее: снимок никогда не пишется обратно во входы.

---

## 5. Числовые типы

### 5.1. Целые

| Величины | Тип | Основание |
|---|---|---|
| `RCC_ООПТ`, `RCC_q`, `PCC_q`, `BCC_q`, `BCC_qs`, `BCC_qp1…3` | `integer` | П п. 6, 9, 11 — «выражается в целочисленных значениях» |
| `g_p`, `g_p min` | `integer` | П п. 16 — целое, округление вниз |
| `N_ЧФАКТ`, `N_ЧШТАТ`, `N_Иreal`, `N_Иplan` | `integer` | Единицы, штуки |
| `Lm9…Lm12`, `Tm9…Tm12`, `visitors_total` | `integer` | Человек, штуки |
| `leg_no`, `version_no`, `period_year`, `row_no`, `item_no`, `table_no` | `smallint` / `integer` | Счётчики и номера |

`BCC/PCC/RCC` хранятся уже округлёнными: `ROUND_HALF_UP` делает приложение
(A-02, G-19), режим зафиксирован в `formula_version.rounding_mode`. В БД нет
`numeric` для результата, потому что НПА требует целое, а хранение дробного
результата позволило бы двум отчётам показать разные числа.

### 5.2. Floor

`g_p` — единственная величина с явным правилом округления в НПА (П п. 16).
Реализовано как `GENERATED ALWAYS AS ... STORED`:

```sql
g_p integer GENERATED ALWAYS AS (
    CASE
        WHEN dg_km > 0 THEN
            GREATEST(0, 1 + floor(v_kmh * (ts_hours - td_h) / dg_km))::integer
    END
) STORED
```

Причины:
- `CHECK` не может ссылаться на другие колонки в вычислении и не может
  выражать floor-формулу читаемо; generated column делает это декларативно;
- `GREATEST(0, ...)` реализует A-08: при `Ts − Td_p < 0` результат
  ограничивается нулём, а не уходит в минус;
- значение нельзя записать вручную — оно всегда выводится из входов строки.

Проверено в `schema/smoke_test.sql` (тесты 1 и 2): `v=4, Ts=10, Td=3, DG=2`
→ `1 + floor(14) = 15`; `Ts=2` → `GREATEST(0, -1) = 0`.

### 5.3. `numeric` и точность

| Группа | Тип | Основание |
|---|---|---|
| `Cf_*` (кроме `cf_socec`) | `numeric(6,4)` | `formulas.md` § 5.3: 4 знака при выводе |
| `cf_socec` | `numeric(8,4)` | может быть > 1 (G-04), нужен запас по целой части |
| `cf_product` | `numeric(10,8)` | произведение до 17 множителей, 8 знаков сохраняют точность |
| `MC`, `МР_Ч`, `МР_И` | `numeric(6,4)` | Пр1 не требует целого |
| `Au` | `numeric(12,2)` | м²/чел, значения до 50 000 (Т2) |
| `An` | `numeric(10,2)` | м²/чел; максимум по таблицам: Т1 — 20 000, Т2 — 50 000, Т3 — 25 000 |
| `Iz`, `Is` | `numeric(4,2)` | значения 0/1/1.5/2 |
| `Rf` | `numeric(8,4)` | `T/Td`, может быть ~5,6 и выше |
| `t_days`, `T`, `Td`, `Ts`, `Td_p`, `t_p`, `GS` | `numeric(5,2)` / `numeric(6,2)` | 2 знака по `formulas.md` § 5.3 |
| `A`, `area_m2` | `numeric(14,2)` | м², крупные площадные объекты |
| `DT_p`, `DG_p` | `numeric(8,3)` | км, 3 знака — GPS-трек |
| `Lm*`, `Tm*` | `numeric(14,2)` | средние за 3 года, м² и метры |

`float`/`double precision` не используются нигде: сравнение и
воспроизводимость расчёта через 5 лет (`formulas.md` § 5.3).

### 5.4. Целостность штучных величин в `factor_measurement`

`factor_measurement.value` — один `numeric(14,2)` на все факторы, потому что
`Lm1` (сутки, дробное среднее) и `Lm7` (штуки проб, целое) лежат в одной
таблице. Целостность штучных величин обеспечена CHECK:

```sql
CONSTRAINT ck_factor_measurement_integral CHECK (
    unit NOT IN ('sample', 'appeal', 'permit') OR value = trunc(value)
)
```

Альтернатива — отдельные колонки под каждый фактор — дала бы 26 разреженных
колонок в одной строке и не покрыла бы случай, когда по фактору нет данных.

---

## 6. Ограничения

### 6.0. Межтабличные инварианты

`CHECK` видит только одну строку. Всё, что связывает строки двух таблиц,
выражено либо составным FK, либо триггером — не оставлено приложению.

| Инвариант | Механизм | Почему не `CHECK` |
|---|---|---|
| Зона принадлежит тому же ООПТ, что и объект | `ux_oopt_zone_id_oopt (id, oopt_id)` + `fk_tourist_object_zone_oopt (zone_id, oopt_id)` | `CHECK` не видит `oopt_zone` |
| `zone_code` допустим для категории ООПТ | `fn_oopt_zone_category_guard` | `category_code` лежит в `oopt` |
| Пара «категория × зона» в справочнике | `ck_dict_zone_coef_pair` | Обе колонки в одной строке — хватает `CHECK` |
| `formula_version` ссылается на редакцию нужного вида | `fn_formula_version_revisions` | `kind` лежит в `npa_revision` |
| Объект расчёта из того же ООПТ, что и расчёт | `fn_calculation_object_oopt_guard` | `calculation.oopt_id` и `tourist_object.oopt_id` в разных таблицах |
| `route_leg` только у линейного объекта | `fn_route_leg_guard` | `object_kind` в `tourist_object` |

Составной FK предпочтён триггеру везде, где он возможен: он декларативен,
не требует сопровождения и работает при любом способе записи. Триггер
остаётся там, где проверяемое значение лежит в третьей таблице.

Цена составного FK: `tourist_object.oopt_id` входит в два FK
(`oopt` и `oopt_zone`) — при смене ООПТ у объекта обе ссылки проверяются
согласованно, что и требуется.

### 6.1. NOT NULL на входах формул

| Таблица | Обязательные поля | Почему |
|---|---|---|
| `tourist_object` (V1) | `area_m2`, `area_evidence_id`, `an_norm_id`, `an_choice_reason`, `access_hours_per_day`, `avg_stay_hours` | Без `A`, `An`, `T`, `Td` формула F-04 не считается |
| `tourist_object` (V2–V4) | `group_size`, `ts_hours`, `availability_justification` | Без `GS`, `Ts` не считаются F-06, F-07, F-09 |
| `route_leg` | `length_km`, `group_gap_km`, `dg_justification`, `leg_duration_hours`, `speed_kmh`, `stay_days` | Все входы V2/V3/V4 |
| `calculation` | `t_days`, `time_unit`, `formula_version_id`, `dict_revision_id` | Единица времени — обязательный атрибут (A-02) |
| `visitor_survey` | `tm9…tm12`, `lm9…lm12` | Все четыре фактора считаются одним блоком |
| `staff_snapshot` | `n_chfakt`, `n_chshtat` | Пр1 п. 3 |
| `infrastructure_object` | `kind`, `evidence_id` | `N_real`/`N_plan` без подтверждения не учитываются |

### 6.2. Дискриминирующий CHECK на `tourist_object`

Одна ветка `BCC` на объект (A-05). CHECK связывает `bcc_variant` с типом
объекта и с набором обязательных полей:

```sql
CHECK (
    (bcc_variant = 'V1_AREAL'
        AND object_kind = 'areal'
        AND area_m2 > 0 AND area_evidence_id IS NOT NULL
        AND an_norm_id IS NOT NULL AND an_choice_reason IS NOT NULL
        AND access_hours_per_day > 0 AND avg_stay_hours > 0
        AND ts_hours IS NULL AND group_size IS NULL)
    OR (bcc_variant IN ('V2_LINEAR_UNLIMITED','V3_LINEAR_FIXED','V4_LINEAR_AUTONOMOUS')
        AND object_kind = 'linear'
        AND group_size > 0 AND ts_hours > 0
        AND availability_justification IS NOT NULL
        AND area_m2 IS NULL AND an_norm_id IS NULL)
)
```

Это единственное место, где ветка выбирается структурно: объект не может
одновременно иметь `A` и `GS`, не может быть площадным с `bcc_variant='V3…'`
и не может быть линейным без обоснования доступности (A-01, A-06, G-21).

### 6.3. Диапазоны коэффициентов

| Поле | CHECK | Основание |
|---|---|---|
| `cf_eco`, `cf_neco1…8`, `cf_soc_group`, `cf_udv`, `cf_usr_infr`, `cf_upr_deistv`, `cf_soc_contacts`, `cf_soccult`, `cf_soccult1/2` | `>= 0 AND <= 1` | A-04: физический смысл — доля доступной ёмкости |
| `cf_socec` | `>= 0` | A-04: `> 1` допускается (G-04) |
| `cf_product` | `>= 0` | произведение неотрицательных |
| `mp_i` | `>= 0 AND <= 1` | `N_Иreal / (N_Иreal + N_Иplan)` |
| `mp_ch`, `mc` | `>= 0` | доли, но `N_ЧФАКТ` может превысить `N_ЧШТАТ` |
| `iz_share` | `IN (0, 1, 2)` | Т4 |
| `is_share` | `IN (0, 1, 1.5, 2)` | Т5 |

`Cf_socec > 1` проверено тестом 8: `cf_neco1 = 1.2` отклоняется,
`cf_socec = 1.25` принимается.

### 6.4. Нулевые знаменатели (G-15)

| Знаменатель | CHECK | Где |
|---|---|---|
| `N_ЧШТАТ` | `n_chshtat > 0` | `staff_snapshot`, `calculation` |
| `Td` | `avg_stay_hours > 0` | `tourist_object` |
| `Td_p` | `td_h > 0` | `route_leg`, `calculation_leg` |
| `DG_p` | `dg_km > 0` | `route_leg`, `calculation_leg` |
| `t_p` | `stay_days > 0` | `route_leg`, `calculation_leg` |
| `Tm9…Tm12` | `tm9 > 0 AND … tm12 > 0` | `visitor_survey` |
| `t` | `t_days > 0` | `calculation` |
| `Au` | `au > 0 OR is_closed_zone` | `calculation_object` |
| `Tm1…Tm8`, `Tm13/14` | `value >= 0` + проверка в приложении | `factor_measurement` |

`Tm1…Tm8` и `Tm13/14` не получили `> 0` в CHECK намеренно: для части
факторов ноль — легитимное «данных нет» (A-10, Q-11), и запрет на уровне
БД не дал бы зафиксировать такое состояние. Обработка — в приложении по
`formula_version` и флагам `cf_*` = `NULL`.

### 6.5. `Au = 0` и закрытая зона (A-03)

```sql
CONSTRAINT ck_calculation_object_closed CHECK (
    au IS NULL OR au > 0 OR is_closed_zone = true
),
CONSTRAINT ck_calculation_object_closed_reason CHECK (
    is_closed_zone = false OR exclusion_reason IS NOT NULL
)
```

`Iz = 0` или `Is = 0` даёт `Au = 0` → деление на ноль в F-04 (G-11).
Решение: `RCC_q = 0` с явной причиной, а не `Infinity` и не исключение
объекта из отчёта. Тест 9: `au = 0` без `is_closed_zone` отклоняется.

### 6.6. Справочники

| Ограничение | Основание |
|---|---|
| `dict_norm_an.an_m2 > 0` | Прочерк «—» в Т3 = норма отсутствует, а не ноль (`dictionaries.md` § 5) |
| `ck_dict_zone_coef_zone_name` | Строка «иные категории ООПТ» в Т4/Т5 не имеет зоны (`zone_name IS NULL`), у остальных зона обязательна |
| `ck_dict_zone_coef_pair` | Пары «категория × зона» ограничены составом Т4/Т5: заповедник — только `strict_no_intervention` / `partial_economic_biosphere`, нацпарк — шесть `np_*`, иные — `not_applicable` (`dictionaries.md` § 6.1) |
| `ck_dict_norm_an_shape` | Форма ключа зависит от `table_no`: Т1 — вид объекта, Т2 — зона, Т3 — порода × возраст × увлажнённость |
| `ck_dict_zone_coef_value` | `Iz` — без сезона, `{0,1,2}`; `Is` — с сезоном, `{0,1,1.5,2}` |
| `npa_revision.checksum_sha256 ~ '^[0-9a-f]{64}$'` | Контрольная сумма набора CSV (`dictionaries.md` § 9) |

### 6.7. Уникальность версий

| Ограничение | Смысл |
|---|---|
| `npa_revision (kind, act_number, revision_no)` | Одна редакция акта — одна строка |
| `formula_version.code` | Одна версия цепочки — один код |
| `dict_norm_an` — уникальный индекс по `(revision_id, table_no, coalesce(item_no,0), coalesce(sub_item,''), coalesce(zone_name,''), coalesce(forest_group,''), coalesce(soil_moisture,''), coalesce(age_group,''), coalesce(drainage,''))` | Ключ поиска возвращает ровно одно значение. `soil_moisture` обязателен в ключе Т3: строки 9 и 10 различаются только условиями увлажнения (`dictionaries.md` § 1, § 5) |
| `dict_zone_coef` — уникальный индекс по `(revision_id, coef_kind, oopt_category_code, zone_code, coalesce(season,''))` | Одна зона × сезон — одно значение |
| `calculation (oopt_id, period_year, season, version_no)` | Номер версии уникален в рамках периода |
| `ux_calculation_approved` (частичный, `WHERE status='approved'`) | Ровно одна утверждённая версия на период |

Частичный уникальный индекс — ключевой элемент: без него можно было бы
утвердить две версии одного периода, и отчёт не знал бы, какую брать.

---

## 7. Индексы под основные запросы

| Запрос | Индекс | Почему такой |
|---|---|---|
| Список объектов парка | `ix_tourist_object_oopt (oopt_id, object_kind) WHERE is_active` | Частичный: неактивные объекты в списке не нужны |
| Объекты в зоне | `ix_tourist_object_zone (zone_id)` | FK-навигация |
| Зоны парка | `ix_oopt_zone_oopt (oopt_id)` | FK-навигация |
| Участки маршрута | `ix_route_leg_object (object_id, leg_no)` | Порядок участков |
| История расчётов | `ix_calculation_history (oopt_id, period_year DESC, version_no DESC)` | Сортировка «свежие сверху» |
| Очередь на утверждение | `ix_calculation_queue (status, created_at DESC) WHERE status='on_approval'` | Частичный: очередь мала, полный индекс по статусу бесполезен |
| Результаты расчёта | `ix_calculation_object_calc (calculation_id)` | `SUM(rcc)` в триггере |
| Расчёты объекта | `ix_calculation_object_object (object_id)` | История по объекту |
| Участки в расчёте | `ix_calculation_leg_object (calculation_object_id)` | Трассировка |
| Поиск норм по ключу | `ux_dict_norm_an_key` (уникальный) | Точный матчинг Т1/Т2/Т3 |
| Поиск норм по значению | `ix_dict_norm_an_lookup (revision_id, table_no, an_m2)` | Сравнение норм при выборе (Q-09) |
| Текстовый поиск норм | `ix_dict_norm_an_search` GIN `gin_trgm_ops` по `lower(item_name‖zone_name‖forest_group)` | Пользователь ищет «пляж», «тайга», «сосновые» |
| Подстановка `Iz`/`Is` | `ix_dict_zone_coef_lookup (coef_kind, oopt_category_code, zone_code)` | Расчёт `Au` |
| Первичка по фактору | `ix_factor_measurement_lookup (oopt_id, factor_code, year)` | Средние за 3 года |
| Фактор по объекту | `ix_factor_measurement_object (object_id) WHERE object_id IS NOT NULL` | Частичный: большинство факторов уровня ООПТ |
| Опросы | `ix_visitor_survey_oopt (oopt_id, survey_year)` | Выбор актуальной кампании |
| Инфраструктура | `ix_infrastructure_object_oopt (oopt_id, kind)` | `count(*)` по `kind` |
| Штат | `ix_staff_snapshot_oopt (oopt_id, as_of_date DESC)` | Последний снимок |
| Аудит по записи | `ix_audit_log_record (table_name, record_pk, occurred_at DESC)` | История конкретной строки |
| Аудит по автору | `ix_audit_log_actor (actor_id, occurred_at DESC)` | Активность пользователя |
| Аудит по времени | `ix_audit_log_occurred (occurred_at DESC)` | Лента |

Единственное расширение — `pg_trgm`, только для текстового поиска норм.

---

## 8. Неизменяемость расчёта

### 8.1. Правило

Пересчёт = новая версия, не `UPDATE`. Старый расчёт остаётся читаемым
навсегда: через 5 лет проверяющий должен увидеть, что именно считалось и
по какой редакции НПА (П п. 5).

### 8.2. Статусная машина

```
draft ──► on_approval ──► approved
  │            │
  └────────────┴──► (новая версия: INSERT version_no + 1, supersedes_id)
```

Переходы назад и в стороны запрещены триггером `trg_calculation_guard`.

Строка рождается только черновиком: `INSERT` со статусом `on_approval` или
`approved` отклоняется. Иначе можно было бы вставить готовый расчёт в обход
проверки агрегата и статусной машины — триггер на `UPDATE` такую вставку не
видит. Проверено тестом 7a.

### 8.3. Что блокируется

| Объект | `draft` | `on_approval` | `approved` |
|---|---|---|---|
| `calculation` — INSERT | только `status='draft'` | — | — |
| `calculation` — числовые поля | изменяемы | заморожены (`rcc_oopt`, `mc`, `t_days`, `input_snapshot`, `formula_version_id`) | полностью неизменяем |
| `calculation` — статус | → `on_approval` | → `approved` | — |
| `calculation` — DELETE | разрешён | запрещён | запрещён |
| `calculation_object` | изменяемы | запрещены | запрещены |
| `calculation_leg` | изменяемы | запрещены | запрещены |
| `audit_log` | append-only | append-only | append-only |

### 8.4. Агрегат при утверждении

`CONSTRAINT TRIGGER ctr_calculation_aggregate` (deferrable, initially
deferred) при переходе в `approved` проверяет:

```
rcc_oopt = SUM(calculation_object.rcc)
```

Отложенность нужна, потому что `rcc_oopt` и строки результатов пишутся
в одной транзакции, и порядок записи не важен.

Исключение: строка с `season='year'` агрегирует сезонные и проверяется
management-командой `calc_verify_annual`, а не триггером. Причина: сумма
четырёх сезонных расчётов — это другая операция (агрегация A-11), и
смешивать её с построчной проверкой в одном триггере значило бы усложнить
его до нечитаемости.

### 8.5. Две линии защиты

1. **Триггеры** — не зависят от прав и работают всегда.
2. **Гранты** — `REVOKE UPDATE, DELETE` на `calculation*` и `audit_log`
   для роли приложения (раздел 9 `schema.sql`, закомментирован: выполняется
   администратором БД, не миграцией).

Триггеры важнее: гранты можно выдать по ошибке, триггер — нет.

### 8.6. Что проверено

`schema/smoke_test.sql`, 21 проверка. Расчётные инварианты (тесты 3–7):

| Тест | Проверка |
|---|---|
| 3 | Утверждение с `rcc_oopt ≠ SUM(rcc)` отклоняется |
| 4 | Утверждение с верной суммой проходит |
| 5 | `UPDATE` утверждённого расчёта отклоняется |
| 6 | `UPDATE` результата утверждённого расчёта отклоняется |
| 7 | Вторая утверждённая версия того же периода отклоняется |
| 7a | `INSERT` расчёта сразу со статусом `approved` отклоняется |

Межтабличные инварианты (тесты 12–18):

| Тест | Проверка | Чем |
|---|---|---|
| 12 | Объект ООПТ A в зоне ООПТ B отклоняется | составной FK |
| 13 | Зона не соответствует категории ООПТ | `fn_oopt_zone_category_guard` |
| 14 | `formula_version` ссылается на редакцию не того вида | `fn_formula_version_revisions` |
| 15 | Объект чужого ООПТ в расчёте отклоняется | `fn_calculation_object_oopt_guard` |
| 16 | `is_single_day = true` при `stay_days = 5` отклоняется | `ck_route_leg_single_day` |
| 17 | Пара «категория × зона» в `dict_zone_coef` вне Т4/Т5 отклоняется | `ck_dict_zone_coef_pair` |
| 18 | `updated_at` перезаписывается триггером | `trg_touch_tourist_object` |

---

## 9. Django-модели и порядок миграций

### 9.1. Соответствие «таблица → модель»

| Таблица | Модель | Приложение |
|---|---|---|
| `app_user` | `AppUser` (`AUTH_USER_MODEL`) | `accounts` |
| `npa_revision` | `NpaRevision` | `dictionaries` |
| `formula_version` | `FormulaVersion` | `dictionaries` |
| `dict_norm_an` | `NormAn` | `dictionaries` |
| `dict_zone_coef` | `ZoneCoef` | `dictionaries` |
| `oopt` | `Oopt` | `core` |
| `oopt_zone` | `OoptZone` | `core` |
| `tourist_object` | `TouristObject` | `core` |
| `route_leg` | `RouteLeg` | `core` |
| `evidence_document` | `EvidenceDocument` | `evidence` |
| `factor_measurement` | `FactorMeasurement` | `evidence` |
| `visitor_survey` | `VisitorSurvey` | `evidence` |
| `staff_snapshot` | `StaffSnapshot` | `evidence` |
| `infrastructure_object` | `InfrastructureObject` | `evidence` |
| `calculation` | `Calculation` | `calc` |
| `calculation_object` | `CalculationObject` | `calc` |
| `calculation_leg` | `CalculationLeg` | `calc` |
| `audit_log` | `AuditLog` | `audit` |

`Meta.db_table` задаётся явно для всех моделей — имена в `schema.sql` и в
Django совпадают, расхождений при ревью нет.

### 9.2. Согласование CHECK

CHECK-и дублируются в `Meta.constraints` (`CheckConstraint`), чтобы
`makemigrations` не расходился с DDL. `schema.sql` — эталон для ревью;
в рантайме схему держат миграции, сверка — `sqlmigrate`.

Исключение: `calculation_leg.g_p` — generated column. Django не умеет
`GENERATED ALWAYS AS ... STORED` в `models.py`, поэтому колонка создаётся
через `RunSQL` в миграции `calc.0003_legs`, а модель объявляет поле как
`IntegerField` с `db_column='g_p'` и не пишет в него.

### 9.3. Порядок миграций

| № | Миграция | Что создаёт | Почему здесь |
|---|---|---|---|
| 1 | `accounts.0001_initial` | `app_user` | Обязательно первой: `AUTH_USER_MODEL` нельзя менять после первых миграций |
| 2 | `dictionaries.0001_initial` | `npa_revision`, `formula_version`, `dict_norm_an`, `dict_zone_coef` | Справочники нужны до объектов (FK `an_norm_id`) |
| 3 | `core.0001_initial` | `oopt`, `oopt_zone` | Территория до объектов |
| 4 | `evidence.0001_initial` | `evidence_document` | Документы нужны до объектов (FK `area_evidence_id`) |
| 5 | `core.0002_objects` | `tourist_object`, `route_leg` | После `oopt`, `oopt_zone`, `dict_norm_an`, `evidence_document` |
| 6 | `evidence.0002_primary_data` | `factor_measurement`, `visitor_survey`, `staff_snapshot`, `infrastructure_object` | После `tourist_object` (FK `object_id`) |
| 7 | `calc.0001_initial` | `calculation` | После `oopt`, `formula_version`, `npa_revision`, `app_user` |
| 8 | `calc.0002_results` | `calculation_object` | После `calculation` и `tourist_object` |
| 9 | `calc.0003_legs` | `calculation_leg` + `RunSQL` для `g_p` | После `calculation_object` |
| 10 | `calc.0004_invariants` | `RunSQL`: триггеры 8.2–8.4, 8.8, 8.11 | После всех таблиц расчёта |
| 11 | `audit.0001_initial` | `audit_log` + триггер append-only | Последним: триггеры аудита навешиваются на уже существующие таблицы |
| 12 | `dictionaries.0002_seed` | `RunPython`: `npa_revision` (1811, 688, CSV), `formula_version` v1 | После схемы справочников |
| 13 | `core.0003_triggers` | `RunSQL`: триггеры `route_leg` (8.5), `oopt_zone` (8.6), `formula_version` (8.7), `updated_at` (8.9), аудита | После всех таблиц, к которым привязан аудит |

### 9.4. Загрузка CSV — не миграция

`load_dictionaries --revision <id>` — management-команда, а не `RunPython`.
Причина: миграция не должна зависеть от файлов на диске, иначе деплой
ломается на окружении без `data/`.

Команда:
1. читает `data/norms_area.csv`, `norms_zones.csv`, `norms_forest.csv`,
   `coef_zonal.csv`, `coef_seasonal.csv`;
2. сверяет счётчики строк `20 / 11 / 13 / 9 / 13` и SHA-256 конкатенации
   файлов с `npa_revision.checksum_sha256` (`dictionaries.md` § 11);
3. разворачивает Т3 в строки `age_group × drainage`; пустая ячейка = нет
   строки, не ноль;
4. при расхождении падает, не подставляя значения.

---

## 10. Трассировка GAP и ASSUMPTION → схема

| ID | Пробел / допущение | Решение в схеме |
|---|---|---|
| G-01 | Омоним `Cf_soc` | Два поля: `cf_soc_group`, `cf_soc_contacts` (A-09) |
| G-02 | `Cf_socec` в произведении | `calculation.cf_socec_in_product` (A-07), значение всегда хранится |
| G-03 | `Cf_eco` — один или восемь | `formula_version.cf_eco_mode` (`EACH_FACTOR`/`GROUP`) |
| G-04 | `Cf_socec > 1` | `cf_socec >= 0` без верхней границы, остальные `Cf` в `[0,1]` |
| G-05 | Единица времени `t` | `calculation.time_unit` + `t_days` (A-02) |
| G-06 | Факторы вне перечня учреждения | `NULL` в `cf_*` = не применялся |
| G-07 | Один `Tm3` на две ветки | `factor_measurement` (`'tm3'`), `lm3_l`/`lm3_p` отдельно |
| G-08 | Сумма числителей > `Tm6` | `cf_neco6 >= 0` (clamp), формула в коде |
| G-09 | Приоритет Т1/Т2/Т3 | `tourist_object.an_norm_id` + `an_choice_reason` NOT NULL |
| G-10 | Нет нормы `An` для 3–4★ и 5★ многоместных | Строки в `dict_norm_an` отсутствуют, FK выбрать нечего |
| G-11 | `Au = 0` | `au > 0 OR is_closed_zone` (A-03) |
| G-12 | `Tm7 = 0` | `value >= 0`, `cf_neco7 = NULL` (A-10) |
| G-13 | Переиспользование `n`, `q`/`m`, `Cf_n` | Пространства имён: `tourist_object` одна сущность, `cf_*` разные поля |
| G-14 | Чем подтверждается `A` | `tourist_object.area_evidence_id` NOT NULL для V1 |
| G-15 | Нулевые знаменатели | CHECK `> 0` на `n_chshtat`, `td_h`, `dg_km`, `stay_days`, `tm9…tm12` |
| G-16 | `DT_p`, `DG_p` | `route_leg.group_gap_km` NOT NULL + `dg_justification` NOT NULL (A-12) |
| G-17 | Источники `N_plan` | `infrastructure_object.source_kind` NOT NULL для `kind='plan'` (Q-12) |
| G-18 | «До 3 км» | `oopt.has_nearby_settlements` + `settlement_distance_measure` |
| G-19 | Округление `BCC`/`PCC`/`RCC` | `formula_version.rounding_mode`, `gp_rounding` |
| G-20 | Дата вступления в силу приказа 688 не подтверждена | `npa_revision.effective_from` = `NULL` до подтверждения; бейдж `GAP` в UI; расчёт по такой редакции — только с явным подтверждением |
| G-21 | Критерий V2/V3 | `bcc_variant` + `availability_justification` NOT NULL |
| G-22 | Нет дефолтов `Cf_socec`/`Cf_soccult` | `cf_socec`/`cf_soccult` nullable, дефолт — в `formula_version` |
| A-11 | Сезоны | `calculation.season` (`winter…autumn`, `year`) |

### 10.1. Собственные допущения схемы

| ID | Допущение | Причина | Обратимость |
|---|---|---|---|
| A-DB-01 | `Lm*`/`Tm*` хранятся годовыми агрегатами, а не событийным регистром | НПА требует средние за 3 года (Пр2 п. 4–11); сами события — в документе-подтверждении | Добавление регистра событий не меняет существующие таблицы: `factor_measurement` остаётся агрегатом |
| A-DB-02 | `Ts` дублируется в `calculation_leg` | `g_p` — generated column, формула требует `Ts` и `Td_p` в одной строке | Дублирование производное, при отказе от generated column убирается |
| A-DB-03 | Годовая строка `season='year'` агрегирует сезонные и проверяется командой, не триггером | Сумма четырёх сезонных — другая операция (A-11), триггер стал бы нечитаемым | Проверка переносится в триггер без миграции данных |
| A-DB-04 | `audit_log` пишет `to_jsonb(OLD/NEW)` целиком, без проекции полей | 18 таблиц с разными наборами полей; проекция потребовала бы 18 функций | Фильтрация при чтении, не при записи |
| A-DB-05 | `object_type_code` содержит коды `viewpoint` и `parking`, у которых нет строки нормы в Т1 | П п. 2 прямо называет смотровые площадки и стоянки площадными объектами, но Т1 (Пр3 п. 3) не даёт для них отдельной позиции. Без кода объект нельзя завести иначе как `other`, теряя вид | `an_norm_id` всё равно NOT NULL и выбирается вручную с обоснованием (G-09), поэтому норма подставляется не из кода, а из явного выбора. Добавление строк в Т1 — новая версия справочника, схема не меняется |

---

## 11. Проверка согласованности артефактов

Ручная верификация (build/test/lint в проекте отсутствуют). Все строки ниже
прогнаны фактически на PostgreSQL 16 в Docker; цифры — из `pg_constraint`,
`pg_trigger` и `pg_description`, а не из ожиданий.

| Проверка | Как | Результат |
|---|---|---|
| `schema.sql` выполняется на чистой БД | `psql -v ON_ERROR_STOP=1 -f schema/schema.sql` на PostgreSQL 16 | exit 0 |
| Число таблиц | `SELECT count(*) ... relkind='r'` | 18 |
| Колонок / CHECK / FK / триггеров | `information_schema`, `pg_constraint`, `pg_trigger` | 252 колонки, 97 CHECK (95 именованных `ck_*` + 2 системных доменных), 34 FK, 24 не-внутренних триггера |
| Таблицы в `erd.mmd` = таблицы в `schema.sql` | Сверка по именам | 18 = 18 |
| Связи в `erd.mmd` = FK в БД | Сверка пар `(parent, child)` с `pg_constraint` | 31 = 31, расхождений нет |
| Поля в `db.md` = поля в `schema.sql` | § 3 (73 колонки, названные в ячейках «Поле») + § 3.10 | Все 73 прокомментированы; расхождений нет |
| Ссылки на НПА в комментариях | `COMMENT ON COLUMN` | 107 комментариев; все 73 колонки § 3.1–3.9 покрыты, ещё 34 — к полям вне § 3 |
| Инварианты работают | `psql -f schema/smoke_test.sql` | 21/21 `NOTICE: OK`, финальный `ROLLBACK` |
| Mermaid рендерится | `npx @mermaid-js/mermaid-cli -i schema/erd.mmd -o erd.svg` | exit 0: 18 сущностей, 31 связь, без `error`-группы |
| Диаграммы в документах | те же команды для `docs/formulas.md` (2), `docs/plan.md` (1), `mockups/ui.md` (1) | 4/4 exit 0 |
| Загрузка всех 5 CSV проходит | `dict_norm_an`: 20 + 11 + 40 = 71 строка; `dict_zone_coef`: 9 `Iz` + 36 `Is` (13 строк × сезоны после развёртки `season_codes`) = 45 записей | Счётчики и развёртки сходятся |
| Сквозной расчёт сходится с документом | `python3 scripts/check_example.py` → `RCC_ООПТ = 2703`, код возврата 0 | Пройдено |

Цифры выше не переписываются вручную при каждой правке схемы — они
воспроизводятся этими запросами:

```sql
-- колонки, CHECK, FK, не-внутренние триггеры
SELECT
  (SELECT count(*) FROM information_schema.columns WHERE table_schema = 'public') AS columns,
  (SELECT count(*) FROM pg_constraint WHERE contype = 'c')                          AS checks,
  (SELECT count(*) FROM pg_constraint WHERE contype = 'f')                          AS fks,
  (SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal)                          AS triggers;

-- комментарии к колонкам: всего и по таблицам
SELECT count(*) FROM pg_description d
JOIN pg_class c ON c.oid = d.objoid
WHERE c.relkind = 'r' AND d.objsubid > 0;

SELECT c.relname, count(*) FROM pg_description d
JOIN pg_class c ON c.oid = d.objoid
WHERE c.relkind = 'r' AND d.objsubid > 0
GROUP BY 1 ORDER BY 1;

-- число OK-проверок смоук-теста
-- (запуск: psql -f schema/smoke_test.sql 2>&1 | grep -c 'NOTICE:  OK')
```

Команда проверки (Docker, без локального PostgreSQL):

```bash
docker run -d --rm --name pdre_pg -e POSTGRES_PASSWORD=test -e POSTGRES_DB=pdre postgres:16-alpine
docker cp schema/schema.sql pdre_pg:/tmp/schema.sql
docker exec pdre_pg psql -U postgres -d pdre -v ON_ERROR_STOP=1 -f /tmp/schema.sql
docker cp schema/smoke_test.sql pdre_pg:/tmp/smoke_test.sql
docker exec pdre_pg psql -U postgres -d pdre -v ON_ERROR_STOP=1 -f /tmp/smoke_test.sql
```

---

## 12. Что сознательно не вошло

| Что | Почему |
|---|---|
| Таблица лимитирующих факторов | Перечень фиксирован НПА (Пр2 п. 3, 14); «перечень определяет учреждение» (п. 12) выражено через `NULL` в `cf_*` |
| Событийный регистр закрытий, проб, обращений | НПА работает со средними за 3 года; события — в документе-подтверждении (A-DB-01) |
| Отдельные таблицы Т1/Т2/Т3 | Лимит 18 таблиц; структура «норма + источник» одна |
| Таблица сезонов | Четыре значения (`winter…autumn`) — CHECK, а не справочник |
| Хранение формул в БД | Формулы — код; в БД только `formula_version` с режимами |
| История изменений справочников отдельной таблицей | `audit_log` + `effective_from/to` в `npa_revision` |
| Геометрия объектов (PostGIS) | Не требуется формулами; `area_m2` и `length_km` достаточно |
| Мягкое удаление (`deleted_at`) | Объекты деактивируются (`is_active`), расчёты не удаляются после утверждения |
