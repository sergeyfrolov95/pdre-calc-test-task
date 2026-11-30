#!/usr/bin/env python3
"""Проверочный расчёт ПДРЕ на вымышленных данных.

Сквозной прогон цепочки `docs/formulas.md`:

    Au -> BCC -> Cf_* -> PCC -> RCC -> RCC_ООПТ

Это арифметическая проверка связности модели, а не продуктовый код и не
норматив. Нормы и коэффициенты (`An`, `Iz`, `Is`) берутся ТОЛЬКО из
`data/*.csv`; первичные данные помечены `ASSUMPTION` (см. `_ASSUMPTIONS`).
Результат сверяется с `docs/worked_example.md`.

Запуск: python3 scripts/check_example.py
Код возврата: 0 — все проверки пройдены, 1 — есть расхождение.
"""

from __future__ import annotations

import csv
import sys
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal, getcontext
from pathlib import Path
from typing import Any

getcontext().prec = 50

DATA_DIR = Path(__file__).resolve().parent.parent / 'data'
ONE = Decimal(1)

# Эталон из docs/worked_example.md: расхождение = разъехались документ и скрипт.
EXPECTED_RCC_OOPT = 2703

# Допущения примера. Все обратимы: меняют только входные числа, не формулы.
_ASSUMPTIONS: list[tuple[str, str, str, str]] = [
    ('A-EX-01', 't — единица времени', '92 дня (июнь-август)', 'П п. 12; G-05; A-02, A-11'),
    ('A-EX-02', 'An для смотровой площадки', 'Т1 поз. 9 = 100 м²', 'Пр3 п. 3; GAP: строки для смотровой в Т1 нет'),
    ('A-EX-03', 'DG_p — расстояние между группами', '2,0 км на обоих участках', 'П п. 16; G-16, A-12'),
    ('A-EX-04', 't_p — дней пребывания на маршруте', '2 (по одному дню на участок)', 'П п. 15; G-15'),
    ('A-EX-05', 'Cf_neco3/Cf_neco4 — обе ветки (л и п)', 'произведение двух сомножителей', 'Пр2 п. 6, 7; G-07'),
    ('A-EX-06', 'Cf_neco5 — только площадной объект', 'маршрут считается по 7 факторам', 'Пр2 п. 8; G-06'),
    ('A-EX-07', 'Cf_socec вне произведения Π Cf_n', 'хранится, но не умножается', 'П п. 10; G-02, A-07'),
    ('A-EX-08', 'Округление BCC/PCC/RCC', 'ROUND_HALF_UP на каждом шаге', 'П п. 6, 9, 11; G-19, A-02'),
    (
        'A-EX-09',
        'Cf_soccult применяется',
        'населённые пункты в границах ООПТ или в 3 км есть',
        'Пр2 п. 27; G-18: способ измерения «до 3 км» не задан',
    ),
]


# ---------------------------------------------------------------------------
# Справочники: чтение и поиск. Отсутствие строки — ошибка, а не дефолт.
# ---------------------------------------------------------------------------


def _load(name: str) -> list[dict[str, str]]:
    path = DATA_DIR / name
    with path.open(newline='', encoding='utf-8') as handle:
        return list(csv.DictReader(handle, delimiter=';'))


def _pick(rows: list[dict[str, str]], label: str, **filters: str) -> dict[str, str]:
    found = [row for row in rows if all(row[key] == value for key, value in filters.items())]
    if len(found) != 1:
        raise LookupError(f'{label}: ожидалась одна строка по {filters}, найдено {len(found)}')
    return found[0]


def _pick_is(
    rows: list[dict[str, str]],
    category: str,
    zone: str,
    season: str,
) -> tuple[dict[str, str], str]:
    """Порядок матчинга из docs/dictionaries.md § 7: точный сезон -> «все сезоны»."""
    scoped = [row for row in rows if row['oopt_category'] == category and row['zone_name'] == zone]
    if not scoped:
        raise LookupError(f'Is: нет строк для категории {category!r} и зоны {zone!r}')

    exact = [
        row for row in scoped if season in row['season_codes'].split('|') and 'все сезоны' not in row['season_raw']
    ]
    if len(exact) > 1:
        raise LookupError(f'Is: сезон {season!r} попал в несколько строк')
    if exact:
        return exact[0], 'точный сезон'

    common = [row for row in scoped if 'все сезоны' in row['season_raw']]
    if len(common) != 1:
        raise LookupError(f'Is: нет ни сезона {season!r}, ни строки «все сезоны»')
    return common[0], 'строка «все сезоны»'


# ---------------------------------------------------------------------------
# Округление
# ---------------------------------------------------------------------------


def _half_up(value: Decimal, places: int = 0) -> Decimal:
    return value.quantize(ONE.scaleb(-places), rounding=ROUND_HALF_UP)


def _floor_int(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_FLOOR))


def _round(value: Decimal, mode: str) -> Decimal:
    if mode == 'FLOOR':
        return Decimal(_floor_int(value))
    return _half_up(value)


# ---------------------------------------------------------------------------
# Формулы. По одной функции на F-xx из docs/formulas.md.
# ---------------------------------------------------------------------------


def _au(an: Decimal, iz: Decimal, is_share: Decimal) -> Decimal:
    """F-10, Пр3 п. 2."""
    return an * iz * is_share


def _rf(access_hours: Decimal, stay_hours: Decimal) -> Decimal:
    """F-05, П п. 13."""
    return access_hours / stay_hours


def _bcc_areal(area: Decimal, au: Decimal, rf: Decimal, t: Decimal) -> Decimal:
    """F-04, П п. 12."""
    return area / au * rf * t


def _g_p(speed: Decimal, ts: Decimal, td: Decimal, gap: Decimal, floor: bool) -> int:
    """F-08, П п. 16. Единственное явное правило округления НПА — вниз."""
    raw = speed * (ts - td) / gap
    if not floor:
        return 1 + int(_half_up(raw))
    return 1 + _floor_int(raw)


def _bcc_linear_v3(
    g_values: list[int],
    group_size: Decimal,
    t: Decimal,
    t_p: Decimal,
) -> Decimal:
    """F-07, П п. 15."""
    return sum(g_values) * group_size * t / t_p


def _cf_neco1(lm1: Decimal, tm1: Decimal) -> Decimal:
    """F-17, Пр2 п. 4."""
    return 1 - lm1 / tm1


def _cf_neco2(lm2: Decimal, tm2: Decimal) -> Decimal:
    """F-18, Пр2 п. 5."""
    return 1 - lm2 / tm2


def _cf_neco3(lm3_l: Decimal, lm3_p: Decimal, tm3: Decimal) -> Decimal:
    """F-19, Пр2 п. 6. Один Tm3 на обе ветки — G-07."""
    return (1 - lm3_l / tm3) * (1 - lm3_p / tm3)


def _cf_neco4(lm4_l: Decimal, tm4_l: Decimal, lm4_p: Decimal, tm4_p: Decimal) -> Decimal:
    """F-20, Пр2 п. 7."""
    return (1 - lm4_l / tm4_l) * (1 - lm4_p / tm4_p)


def _cf_neco5(lm5: Decimal, tm5: Decimal) -> Decimal:
    """F-21, Пр2 п. 8. Только площадные объекты."""
    return 1 - lm5 / tm5


def _cf_neco6(lm6_ch: Decimal, lm6_m: Decimal, tm6: Decimal) -> Decimal:
    """F-22, Пр2 п. 9. Один Tm6 на оба числителя — G-08."""
    return (1 - lm6_ch / tm6) * (1 - lm6_m / tm6)


def _cf_neco7(lm7: Decimal, tm7: Decimal) -> Decimal:
    """F-23, Пр2 п. 10."""
    return 1 - lm7 / tm7


def _cf_neco8(lm8: Decimal, tm8: Decimal) -> Decimal:
    """F-24, Пр2 п. 11."""
    return 1 - lm8 / tm8


def _cf_ratio(negative: Decimal, total: Decimal) -> Decimal:
    """Общий вид `1 - Lm/Tm` для социальных и социокультурных факторов."""
    return 1 - negative / total


def _product(values: list[Decimal]) -> Decimal:
    result = ONE
    for value in values:
        result *= value
    return result


def _pcc(bcc: Decimal, cf_product: Decimal) -> Decimal:
    """F-03, П п. 10."""
    return bcc * cf_product


def _rcc(pcc: Decimal, mc: Decimal) -> Decimal:
    """F-02, П п. 8."""
    return pcc * mc


# ---------------------------------------------------------------------------
# Входные данные примера
# ---------------------------------------------------------------------------


def _base_params() -> dict[str, Any]:
    return {
        # Единица времени и период.
        't': Decimal(92),
        't_p': Decimal(2),
        # Площадной объект: смотровая площадка в рекреационной зоне.
        'area': Decimal(1150),
        'access_hours': Decimal(9),
        'stay_hours': Decimal('0.8'),
        # Линейный объект: маршрут из двух однодневных участков.
        'group_size': Decimal(12),
        'ts': Decimal(10),
        'legs': [
            {'no': 1, 'dt': Decimal('7.5'), 'speed': Decimal('2.5'), 'td': Decimal('3.0'), 'gap': Decimal(2)},
            {'no': 2, 'dt': Decimal('5.0'), 'speed': Decimal('2.0'), 'td': Decimal('2.5'), 'gap': Decimal(2)},
        ],
        # Экологические факторы: Lm/Tm за 3 года.
        'eco': {
            'lm1': Decimal(14),
            'tm1': Decimal(92),
            'lm2': Decimal(9),
            'tm2': Decimal(92),
            'lm3_l': Decimal(4),
            'lm3_p': Decimal(2),
            'tm3': Decimal(92),
            'lm4_l': Decimal(300),
            'tm4_l': Decimal(12500),
            'lm4_p': Decimal(60),
            'tm4_p': Decimal(2000),
            'lm5': Decimal(80),
            'tm5': Decimal(2000),
            'lm6_ch': Decimal(2),
            'lm6_m': Decimal(1),
            'tm6': Decimal(240),
            'lm7': Decimal(6),
            'tm7': Decimal(40),
            'lm8': Decimal(5),
            'tm8': Decimal(180),
        },
        # Опросы посетителей.
        'survey': {
            'lm9': Decimal(630),
            'tm9': Decimal(4200),
            'lm10': Decimal(920),
            'tm10': Decimal(4200),
            'lm11': Decimal(460),
            'tm11': Decimal(4200),
            'lm12': Decimal(550),
            'tm12': Decimal(4200),
        },
        # Обращения граждан и посетителей.
        'soccult': {
            'lm13': Decimal(12),
            'tm13': Decimal(80),
            'lm14': Decimal(18),
            'tm14': Decimal(120),
        },
        # Разрешения на посещение.
        'permits': {'n_permits': Decimal(2460), 'n_avg': Decimal(2150)},
        # Управленческие параметры.
        'staff': {'n_chfakt': Decimal(47), 'n_chshtat': Decimal(52)},
        'infra': {'n_real': Decimal(14), 'n_plan': Decimal(6)},
        # Переключатели формулы (formula_version).
        'rounding': 'HALF_UP',
        'gp_floor': True,
        'cf_socec_in_product': False,
        # A-EX-09: населённые пункты есть, Cf_soccult применяется (Пр2 п. 27).
        'cf_soccult_applies': True,
        'cf_neco5_on_linear': False,
    }


# ---------------------------------------------------------------------------
# Цепочка
# ---------------------------------------------------------------------------


def _compute(params: dict[str, Any], dicts: dict[str, Any]) -> dict[str, Any]:
    eco = params['eco']
    survey = params['survey']
    soccult = params['soccult']

    # --- Au
    au = _au(dicts['an'], dicts['iz'], dicts['is'])

    # --- Площадной объект
    rf = _rf(params['access_hours'], params['stay_hours'])
    bcc_areal_raw = _bcc_areal(params['area'], au, rf, params['t'])
    bcc_areal = _round(bcc_areal_raw, params['rounding'])

    # --- Линейный объект, ветка V3
    g_rows = [
        {
            'no': leg['no'],
            'raw': leg['speed'] * (params['ts'] - leg['td']) / leg['gap'],
            'g_p': _g_p(leg['speed'], params['ts'], leg['td'], leg['gap'], params['gp_floor']),
            'dt': leg['dt'],
            'td': leg['td'],
            'speed': leg['speed'],
            'gap': leg['gap'],
        }
        for leg in params['legs']
    ]
    g_values = [row['g_p'] for row in g_rows]
    bcc_linear_raw = _bcc_linear_v3(g_values, params['group_size'], params['t'], params['t_p'])
    bcc_linear = _round(bcc_linear_raw, params['rounding'])

    # --- Cf_neco1…8
    cf_neco: dict[str, Decimal] = {
        'cf_neco1': _cf_neco1(eco['lm1'], eco['tm1']),
        'cf_neco2': _cf_neco2(eco['lm2'], eco['tm2']),
        'cf_neco3': _cf_neco3(eco['lm3_l'], eco['lm3_p'], eco['tm3']),
        'cf_neco4': _cf_neco4(eco['lm4_l'], eco['tm4_l'], eco['lm4_p'], eco['tm4_p']),
        'cf_neco5': _cf_neco5(eco['lm5'], eco['tm5']),
        'cf_neco6': _cf_neco6(eco['lm6_ch'], eco['lm6_m'], eco['tm6']),
        'cf_neco7': _cf_neco7(eco['lm7'], eco['tm7']),
        'cf_neco8': _cf_neco8(eco['lm8'], eco['tm8']),
    }

    # --- Cf социальные
    cf_udv = _cf_ratio(survey['lm9'], survey['tm9'])
    cf_usr_infr = _cf_ratio(survey['lm10'], survey['tm10'])
    cf_upr_deistv = _cf_ratio(survey['lm11'], survey['tm11'])
    cf_soc_contacts = _cf_ratio(survey['lm12'], survey['tm12'])
    cf_soc_group = _product([cf_udv, cf_usr_infr, cf_upr_deistv, cf_soc_contacts])

    # --- Cf социокультурные и социально-экономический
    cf_soccult1 = _cf_ratio(soccult['lm13'], soccult['tm13'])
    cf_soccult2 = _cf_ratio(soccult['lm14'], soccult['tm14'])
    cf_soccult = cf_soccult1 * cf_soccult2
    cf_socec = params['permits']['n_permits'] / params['permits']['n_avg']

    # --- MC
    mp_ch = params['staff']['n_chfakt'] / params['staff']['n_chshtat']
    mp_i = params['infra']['n_real'] / (params['infra']['n_real'] + params['infra']['n_plan'])
    mc = mp_ch * mp_i

    # --- Произведение Cf по объектам
    eco_keys_areal = list(cf_neco)
    eco_keys_linear = [key for key in eco_keys_areal if key != 'cf_neco5' or params['cf_neco5_on_linear']]

    def _cf_block(keys: list[str]) -> dict[str, Decimal]:
        eco_values = [cf_neco[key] for key in keys]
        cf_eco = _product(eco_values)
        # A-EX-09: без населённых пунктов в 3 км Cf_soccult = 1 (Пр2 п. 27).
        soccult_applied = cf_soccult if params['cf_soccult_applies'] else ONE
        factors = [cf_eco, cf_soc_group, soccult_applied]
        if params['cf_socec_in_product']:
            factors.append(cf_socec)
        return {
            'keys': keys,
            'cf_eco': cf_eco,
            'cf_soc_group': cf_soc_group,
            'cf_soccult': cf_soccult,
            'cf_soccult_applied': soccult_applied,
            'cf_product': _product(factors),
        }

    areal_cf = _cf_block(eco_keys_areal)
    linear_cf = _cf_block(eco_keys_linear)

    # --- PCC / RCC
    pcc_areal_raw = _pcc(bcc_areal, areal_cf['cf_product'])
    pcc_areal = _round(pcc_areal_raw, params['rounding'])
    rcc_areal_raw = _rcc(pcc_areal, mc)
    rcc_areal = _round(rcc_areal_raw, params['rounding'])

    pcc_linear_raw = _pcc(bcc_linear, linear_cf['cf_product'])
    pcc_linear = _round(pcc_linear_raw, params['rounding'])
    rcc_linear_raw = _rcc(pcc_linear, mc)
    rcc_linear = _round(rcc_linear_raw, params['rounding'])

    return {
        'au': au,
        'rf': rf,
        'areal': {
            'bcc_raw': bcc_areal_raw,
            'bcc': bcc_areal,
            'pcc_raw': pcc_areal_raw,
            'pcc': pcc_areal,
            'rcc_raw': rcc_areal_raw,
            'rcc': rcc_areal,
            **areal_cf,
        },
        'linear': {
            'g_rows': g_rows,
            'g_values': g_values,
            'bcc_raw': bcc_linear_raw,
            'bcc': bcc_linear,
            'pcc_raw': pcc_linear_raw,
            'pcc': pcc_linear,
            'rcc_raw': rcc_linear_raw,
            'rcc': rcc_linear,
            **linear_cf,
        },
        'cf_neco': cf_neco,
        'cf_soc': {
            'cf_udv': cf_udv,
            'cf_usr_infr': cf_usr_infr,
            'cf_upr_deistv': cf_upr_deistv,
            'cf_soc_contacts': cf_soc_contacts,
            'cf_soc_group': cf_soc_group,
        },
        'cf_soccult': {'cf_soccult1': cf_soccult1, 'cf_soccult2': cf_soccult2, 'cf_soccult': cf_soccult},
        'cf_socec': cf_socec,
        'mc': {'mp_ch': mp_ch, 'mp_i': mp_i, 'mc': mc},
        'rcc_oopt': rcc_areal + rcc_linear,
    }


# ---------------------------------------------------------------------------
# Печать
# ---------------------------------------------------------------------------


def _fmt(value: Decimal, places: int = 6) -> str:
    return str(value.quantize(ONE.scaleb(-places), rounding=ROUND_HALF_UP))


def _section(title: str) -> None:
    print()
    print('=' * 78)
    print(title)
    print('=' * 78)


def _step(number: int, title: str, formula: str, result: str, field: str) -> None:
    print(f'\n[{number:02d}] {title}')
    print(f'     {formula}')
    print(f'     = {result}')
    print(f'     поле БД: {field}')


def _report(
    params: dict[str, Any],
    dicts: dict[str, Any],
    result: dict[str, Any],
) -> None:
    _section('0. Допущения примера (ASSUMPTION)')
    for code, what, value, basis in _ASSUMPTIONS:
        print(f'  {code}: {what} = {value}  [{basis}]')

    _section('1. Справочные значения из data/*.csv')
    print(f'  An  = {_fmt(dicts["an"], 2)} м²/чел   [{dicts["an_ref"]}]')
    print(f'  Iz  = {_fmt(dicts["iz"], 2)}          [{dicts["iz_ref"]}]')
    print(f'  Is  = {_fmt(dicts["is"], 2)}          [{dicts["is_ref"]}] ({dicts["is_how"]})')

    _section('2. Площадной объект: смотровая площадка (V1)')
    _step(
        1,
        'Au — площадь на одного посетителя (F-10)',
        f'Au = An × Iz × Is = {_fmt(dicts["an"], 2)} × {_fmt(dicts["iz"], 2)} × {_fmt(dicts["is"], 2)}',
        f'{_fmt(result["au"], 2)} м²/чел',
        'calculation_object.au (numeric(12,2))',
    )
    _step(
        2,
        'Rf — коэффициент возвращения (F-05)',
        f'Rf = T / Td = {_fmt(params["access_hours"], 2)} / {_fmt(params["stay_hours"], 2)}',
        f'{_fmt(result["rf"], 4)}',
        'calculation_object.rf (numeric(8,4))',
    )
    areal = result['areal']
    _step(
        3,
        'BCC_qs — базовая ёмкость площадного объекта (F-04)',
        f'BCC = A / Au × Rf × t = {_fmt(params["area"], 2)} / {_fmt(result["au"], 2)}'
        f' × {_fmt(result["rf"], 4)} × {_fmt(params["t"], 2)}',
        f'{_fmt(areal["bcc_raw"], 4)} → {areal["bcc"]} (ROUND_HALF_UP, A-02)',
        'calculation_object.bcc, bcc_variant=V1_AREAL (integer)',
    )

    _section('3. Линейный объект: маршрут с фиксированными окнами (V3)')
    for row in result['linear']['g_rows']:
        _step(
            4,
            f'g_p для участка p={row["no"]} (F-08)',
            f'g = 1 + floor(v × (Ts − Td) / DG) = 1 + floor('
            f'{_fmt(row["speed"], 2)} × ({_fmt(params["ts"], 2)} − {_fmt(row["td"], 2)}) / {_fmt(row["gap"], 2)})',
            f'1 + floor({_fmt(row["raw"], 4)}) = {row["g_p"]} (FLOOR, П п. 16)',
            'calculation_leg.g_p (generated column, integer)',
        )
    linear = result['linear']
    _step(
        5,
        'BCC_qp2 — базовая ёмкость маршрута (F-07)',
        f'BCC = Σ(g_p × GS) × t / t_p = ({" + ".join(str(g) for g in linear["g_values"])})'
        f' × {_fmt(params["group_size"], 2)} × {_fmt(params["t"], 2)} / {_fmt(params["t_p"], 2)}',
        f'{_fmt(linear["bcc_raw"], 4)} → {linear["bcc"]} (ROUND_HALF_UP, A-02)',
        'calculation_object.bcc, bcc_variant=V3_LINEAR_FIXED (integer)',
    )

    _section('4. Экологические коэффициенты (Пр2 п. 4–11)')
    for key, value in result['cf_neco'].items():
        _step(
            6,
            f'{key}',
            'см. docs/worked_example.md, шаг 6',
            f'{_fmt(value, 12)} → {_fmt(value, 4)}',
            f'calculation_object.{key} (numeric(6,4))',
        )
    print(
        f'\n  Cf_eco (площадной, {len(areal["keys"])} множителей) = {_fmt(areal["cf_eco"], 12)}'
        f' → {_fmt(areal["cf_eco"], 4)}'
    )
    print(
        f'  Cf_eco (линейный,  {len(linear["keys"])} множителей) = {_fmt(linear["cf_eco"], 12)}'
        f' → {_fmt(linear["cf_eco"], 4)}'
    )

    _section('5. Социальные, социокультурные и социально-экономический')
    for key, value in result['cf_soc'].items():
        print(f'  {key:18s} = {_fmt(value, 12):>18} → {_fmt(value, 4)}')
    for key, value in result['cf_soccult'].items():
        print(f'  {key:18s} = {_fmt(value, 12):>18} → {_fmt(value, 4)}')
    print(
        f'  {"cf_socec":18s} = {_fmt(result["cf_socec"], 12):>18} → {_fmt(result["cf_socec"], 4)}'
        '   (> 1 — G-04; вне произведения — A-07)'
    )

    _section('6. Коэффициент управленческой ёмкости (Пр1)')
    mc = result['mc']
    _step(
        7,
        'МР_Ч, МР_И, MC (F-12, F-13, F-11)',
        f'МР_Ч = {params["staff"]["n_chfakt"]} / {params["staff"]["n_chshtat"]} = {_fmt(mc["mp_ch"], 12)};'
        f' МР_И = {params["infra"]["n_real"]} / ({params["infra"]["n_real"]} + {params["infra"]["n_plan"]})'
        f' = {_fmt(mc["mp_i"], 12)}',
        f'MC = {_fmt(mc["mc"], 12)} → {_fmt(mc["mc"], 4)}',
        'calculation.mp_ch, mp_i, mc (numeric(6,4))',
    )

    _section('7. PCC и RCC по объектам')
    for name, block in (('Смотровая площадка', areal), ('Маршрут', linear)):
        print(f'\n  {name}:')
        print('    cf_product = Cf_eco × Cf_soc_group × Cf_soccult')
        print(
            f'               = {_fmt(block["cf_eco"], 12)} × {_fmt(block["cf_soc_group"], 12)}'
            f' × {_fmt(block["cf_soccult_applied"], 6)}'
        )
        print(f'               = {_fmt(block["cf_product"], 12)} → {_fmt(block["cf_product"], 8)}')
        print(
            f'    PCC = BCC × cf_product = {block["bcc"]} × {_fmt(block["cf_product"], 12)}'
            f' = {_fmt(block["pcc_raw"], 6)} → {block["pcc"]}'
        )
        print(
            f'    RCC = PCC × MC = {block["pcc"]} × {_fmt(mc["mc"], 12)} = {_fmt(block["rcc_raw"], 6)} → {block["rcc"]}'
        )

    _section('8. Свёртка по ООПТ (F-01, П п. 7)')
    print(f'  RCC_ООПТ = {areal["rcc"]} + {linear["rcc"]} = {result["rcc_oopt"]}')


# ---------------------------------------------------------------------------
# Проверки
# ---------------------------------------------------------------------------


def _check(condition: bool, message: str, failures: list[str]) -> None:
    if not condition:
        failures.append(message)


def _verify(
    params: dict[str, Any],
    result: dict[str, Any],
    failures: list[str],
) -> None:
    areal = result['areal']
    linear = result['linear']

    # g_p: floor, ограничение снизу (A-08).
    _check(
        all(row['g_p'] == 1 + _floor_int(row['raw']) for row in linear['g_rows']),
        'g_p не равен 1 + floor(...)',
        failures,
    )
    _check(all(row['g_p'] >= 0 for row in linear['g_rows']), 'g_p отрицателен', failures)

    # BCC маршрута собирается из тех же слагаемых, что даёт сумма по участкам.
    recomputed = _round(
        sum(linear['g_values']) * params['group_size'] * params['t'] / params['t_p'], params['rounding']
    )
    _check(recomputed == linear['bcc'], 'BCC маршрута не собирается из Σ(g_p × GS)', failures)

    # Cf в [0, 1] (A-04); Cf_socec — только снизу (G-04).
    for key, value in {**result['cf_neco'], **result['cf_soc'], **result['cf_soccult']}.items():
        if key == 'cf_soc_group':
            continue
        _check(0 <= value <= 1, f'{key} вне [0, 1]: {value}', failures)
    _check(0 <= result['cf_soc']['cf_soc_group'] <= 1, 'cf_soc_group вне [0, 1]', failures)
    _check(result['cf_socec'] >= 0, 'cf_socec отрицателен', failures)

    # Воспроизводимость из хранимых полей: Cf 4 знака, cf_product 8, MC 4.
    for name, block in (('площадной', areal), ('линейный', linear)):
        stored_eco = _product([_half_up(result['cf_neco'][key], 4) for key in block['keys']])
        stored_product = _half_up(
            _half_up(stored_eco, 4)
            * _half_up(result['cf_soc']['cf_soc_group'], 4)
            * _half_up(block['cf_soccult_applied'], 4),
            8,
        )
        stored_pcc = _round(block['bcc'] * stored_product, params['rounding'])
        stored_rcc = _round(stored_pcc * _half_up(result['mc']['mc'], 4), params['rounding'])
        _check(
            stored_pcc == block['pcc'],
            f'{name}: PCC не воспроизводится из 4-знаковых Cf ({stored_pcc} != {block["pcc"]})',
            failures,
        )
        _check(
            stored_rcc == block['rcc'],
            f'{name}: RCC не воспроизводится из хранимых полей ({stored_rcc} != {block["rcc"]})',
            failures,
        )

    # Агрегат ООПТ равен сумме RCC (триггер ctr_calculation_aggregate).
    _check(result['rcc_oopt'] == areal['rcc'] + linear['rcc'], 'RCC_ООПТ не равен сумме RCC по объектам', failures)
    _check(
        result['rcc_oopt'] == EXPECTED_RCC_OOPT,
        f'RCC_ООПТ не совпал с docs/worked_example.md: {result["rcc_oopt"]}',
        failures,
    )


# ---------------------------------------------------------------------------
# Чувствительность: как меняется итог при отмене допущения
# ---------------------------------------------------------------------------


def _sensitivity(
    params: dict[str, Any],
    dicts: dict[str, Any],
) -> list[tuple[str, str, int, int, int]]:
    rows: list[tuple[str, str, int, int, int]] = []

    def _add(
        label: str,
        note: str,
        override: dict[str, Any],
        dict_override: dict[str, Any] | None = None,
    ) -> None:
        variant = {**params, **override}
        merged = {**dicts, **(dict_override or {})}
        res = _compute(variant, merged)
        rows.append(
            (
                label,
                note,
                int(res['areal']['rcc']),
                int(res['linear']['rcc']),
                int(res['rcc_oopt']),
            )
        )

    base = _compute(params, dicts)
    rows.append(
        (
            'базовый',
            'A-EX-01…09 как приняты',
            int(base['areal']['rcc']),
            int(base['linear']['rcc']),
            int(base['rcc_oopt']),
        )
    )

    _add('An = 15 000 (Т1 поз. 10)', 'GAP: оборудованность настилом', {}, {'an': Decimal('15000')})
    _add('An = 15 000 (Т2, южная тайга)', 'G-09: приоритет Т1/Т2', {}, {'an': dicts['an_t2']})
    _add(
        'DG_p = 1,5 км', 'G-16: норматив не задан', {'legs': [{**leg, 'gap': Decimal('1.5')} for leg in params['legs']]}
    )
    _add('t_p = 1', 'A-EX-04', {'t_p': Decimal(1)})
    _add('t = 365 (год, A-02)', 'G-05: единица времени', {'t': Decimal(365)})
    _add('Cf_socec в произведении', 'G-02, A-07', {'cf_socec_in_product': True})
    _add('Cf_neco5 и для линейного', 'G-06', {'cf_neco5_on_linear': True})
    _add('нет населённых пунктов в 3 км', 'A-EX-09, Пр2 п. 27', {'cf_soccult_applies': False})
    _add('BCC/PCC/RCC по FLOOR', 'G-19: способ округления', {'rounding': 'FLOOR'})
    _add('g_p по ROUND_HALF_UP', 'G-19', {'gp_floor': False})
    return rows


def _print_sensitivity(rows: list[tuple[str, str, int, int, int]]) -> None:
    _section('9. Чувствительность к отмене допущения')
    header = f'  {"вариант":32s} {"площадной":>10s} {"маршрут":>9s} {"ООПТ":>7s}  основание'
    print(header)
    print('  ' + '-' * (len(header) - 2))
    for label, note, rcc_areal, rcc_linear, total in rows:
        print(f'  {label:32s} {rcc_areal:>10d} {rcc_linear:>9d} {total:>7d}  {note}')


# ---------------------------------------------------------------------------
# Точка входа
# ---------------------------------------------------------------------------


def main() -> int:
    area_rows = _load('norms_area.csv')
    zone_rows = _load('norms_zones.csv')
    zonal_rows = _load('coef_zonal.csv')
    seasonal_rows = _load('coef_seasonal.csv')

    category = 'Национальный парк'
    zone = 'рекреационная зона'
    season = 'summer'

    # Нормы и коэффициенты — только из CSV. A-EX-02: строки для смотровой
    # площадки в Т1 нет, берётся поз. 9 как наиболее близкая по смыслу.
    an_row = _pick(area_rows, 'An Т1 поз. 9', table_no='1', item_no='9')
    an_t1_10 = _pick(area_rows, 'An Т1 поз. 10', table_no='1', item_no='10')
    an_t2 = _pick(zone_rows, 'An Т2 южная тайга', zone_name='Южная тайга')
    iz_row = _pick(zonal_rows, 'Iz', oopt_category=category, zone_name=zone)
    is_row, is_how = _pick_is(seasonal_rows, category, zone, season)

    dicts: dict[str, Any] = {
        'an': Decimal(an_row['an_m2_per_person']),
        'an_ref': f'{an_row["source_ref"]}, поз. {an_row["item_no"]}',
        'an_t1_10': Decimal(an_t1_10['an_m2_per_person']),
        'an_t2': Decimal(an_t2['an_m2_per_person']),
        'iz': Decimal(iz_row['iz_share']),
        'iz_ref': f'{iz_row["source_ref"]}, стр. {iz_row["row_no"]}',
        'is': Decimal(is_row['is_share']),
        'is_ref': f'{is_row["source_ref"]}, стр. {is_row["row_no"]}',
        'is_how': is_how,
    }

    params = _base_params()
    result = _compute(params, dicts)

    _report(params, dicts, result)

    failures: list[str] = []
    _verify(params, result, failures)

    _print_sensitivity(_sensitivity(params, dicts))

    _section('10. Проверки')
    if failures:
        for message in failures:
            print(f'  FAIL  {message}')
        return 1
    print('  OK: g_p, BCC, Cf в [0,1], воспроизводимость из хранимых полей,')
    print('      RCC_ООПТ = Σ RCC и совпадает с docs/worked_example.md')
    return 0


if __name__ == '__main__':
    sys.exit(main())
