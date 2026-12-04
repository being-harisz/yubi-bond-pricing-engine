"""QuantLib differential tests for P2 regular schedule generation."""

import calendar
import random
from datetime import date

import QuantLib as ql

from bond_engine.models import CouponScheduleSpec, DateGeneration
from bond_engine.schedule.generator import generate_coupon_schedule

SEED = 20260612
CASES = 1000


def _qd(value: date) -> ql.Date:
    return ql.Date(value.day, value.month, value.year)


def _py_date(value: ql.Date) -> date:
    return date(value.year(), value.month(), value.dayOfMonth())


def test_quantlib_regular_schedule_parity() -> None:
    rng = random.Random(SEED)
    mismatches = 0
    worst: tuple[date, date, list[date], list[date]] | None = None

    for _ in range(CASES):
        freq = rng.choice((1, 2, 4, 12))
        dated = date(2000 + rng.randint(0, 20), rng.choice((1, 2, 3, 6, 12)), 1)
        maturity_month = dated.month
        maturity_year = dated.year + rng.randint(2, 12)
        if rng.choice((False, True)):
            maturity_day = calendar.monthrange(maturity_year, maturity_month)[1]
            eom = True
        else:
            maturity_day = rng.choice((1, 28))
            eom = False
        maturity = date(maturity_year, maturity_month, maturity_day)

        spec = CouponScheduleSpec(
            bond_id="QL-P2",
            dated_date=dated,
            maturity_date=maturity,
            coupon_frequency=freq,
            coupon_rate=0.06,
            face_value=1000.0,
            redemption_per100=100.0,
            day_count="ACT_ACT_ICMA",
            business_day_convention="UNADJUSTED",
            calendar_id="WEEKENDS_ONLY",
            eom=eom,
            date_generation=DateGeneration.BACKWARD,
        )
        schedule = generate_coupon_schedule(spec)
        engine_dates = [schedule.periods[0].accrual_start]
        engine_dates.extend(period.accrual_end for period in schedule.periods)

        ql_schedule = ql.Schedule(
            _qd(dated),
            _qd(maturity),
            ql.Period(12 // freq, ql.Months),
            ql.WeekendsOnly(),
            ql.Unadjusted,
            ql.Unadjusted,
            ql.DateGeneration.Backward,
            eom,
        )
        ql_dates = [_py_date(ql_schedule[i]) for i in range(len(ql_schedule))]

        if engine_dates != ql_dates:
            mismatches += 1
            if worst is None:
                worst = (dated, maturity, engine_dates, ql_dates)

    print(f"P2 schedule parity: cases={CASES} mismatches={mismatches}")
    if worst:
        print(f"worst: dated={worst[0]} maturity={worst[1]} engine={worst[2]} quantlib={worst[3]}")
    assert mismatches == 0
