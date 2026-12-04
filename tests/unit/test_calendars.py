"""P1 calendar and business-day unit tests."""

from datetime import date

import pytest

from bond_engine.conventions.business_days import add_business_days, adjust
from bond_engine.conventions.calendars import WEEKENDS_ONLY, CSVHolidayCalendar, load_calendar
from bond_engine.errors import ValidationError


@pytest.fixture
def handmade_calendar(tmp_path):
    path = tmp_path / "HAND.csv"
    path.write_text(
        "# supported_range=2024-01-01:2024-12-31\ndate,description\n"
        "2024-01-02,Holiday\n2024-01-03,Holiday\n",
        encoding="utf-8",
    )
    return CSVHolidayCalendar("HAND", path)


def test_weekends_only() -> None:
    assert WEEKENDS_ONLY.is_business_day(date(2024, 1, 5))
    assert not WEEKENDS_ONLY.is_business_day(date(2024, 1, 6))
    assert not WEEKENDS_ONLY.is_business_day(date(2024, 1, 7))


def test_csv_holidays_consecutive(handmade_calendar) -> None:
    assert not handmade_calendar.is_business_day(date(2024, 1, 2))
    assert not handmade_calendar.is_business_day(date(2024, 1, 3))
    assert handmade_calendar.is_business_day(date(2024, 1, 4))


def test_csv_range_boundary_and_outside(handmade_calendar) -> None:
    assert handmade_calendar.is_business_day(date(2024, 1, 1))
    assert handmade_calendar.is_business_day(date(2024, 12, 31))
    with pytest.raises(ValidationError):
        handmade_calendar.is_business_day(date(2023, 12, 31))
    with pytest.raises(ValidationError):
        handmade_calendar.is_business_day(date(2025, 1, 1))


def test_following_preceding_unadjusted() -> None:
    saturday = date(2024, 1, 6)
    assert adjust(saturday, "UNADJUSTED", WEEKENDS_ONLY) == saturday
    assert adjust(saturday, "FOLLOWING", WEEKENDS_ONLY) == date(2024, 1, 8)
    assert adjust(saturday, "PRECEDING", WEEKENDS_ONLY) == date(2024, 1, 5)


def test_modified_following() -> None:
    assert adjust(date(2024, 5, 31), "MODIFIED_FOLLOWING", WEEKENDS_ONLY) == date(2024, 5, 31)
    assert adjust(date(2024, 6, 30), "MODIFIED_FOLLOWING", WEEKENDS_ONLY) == date(2024, 6, 28)


def test_modified_following_same_month() -> None:
    assert adjust(date(2024, 6, 28), "MODIFIED_FOLLOWING", WEEKENDS_ONLY) == date(2024, 6, 28)


def test_business_day_offsets(handmade_calendar) -> None:
    assert add_business_days(date(2024, 1, 1), 0, handmade_calendar) == date(2024, 1, 1)
    assert add_business_days(date(2024, 1, 1), 2, handmade_calendar) == date(2024, 1, 5)
    assert add_business_days(date(2024, 1, 5), -2, handmade_calendar) == date(2024, 1, 1)


@pytest.mark.parametrize("offset", [True, False, 1.0, "1", None])
def test_business_day_offset_rejects_invalid_types(handmade_calendar, offset) -> None:
    with pytest.raises(ValidationError) as exc:
        add_business_days(date(2024, 1, 1), offset, handmade_calendar)
    assert exc.value.code == "E_VALIDATION"


@pytest.mark.parametrize(
    ("value", "bdc", "holidays", "expected"),
    (
        (date(2024, 1, 6), "FOLLOWING", (), date(2024, 1, 8)),
        (date(2024, 1, 7), "PRECEDING", (), date(2024, 1, 5)),
        (date(2024, 5, 31), "MODIFIED_FOLLOWING", (), date(2024, 5, 31)),
        (date(2024, 6, 30), "MODIFIED_FOLLOWING", (), date(2024, 6, 28)),
        (
            date(2024, 7, 31),
            "FOLLOWING",
            (date(2024, 7, 31), date(2024, 8, 1), date(2024, 8, 2)),
            date(2024, 8, 5),
        ),
        (
            date(2024, 8, 1),
            "MODIFIED_FOLLOWING",
            (date(2024, 8, 1), date(2024, 8, 2)),
            date(2024, 8, 5),
        ),
        (
            date(2024, 7, 31),
            "PRECEDING",
            (date(2024, 7, 31), date(2024, 7, 30)),
            date(2024, 7, 29),
        ),
    ),
)
def test_business_day_adjustment_matches_quantlib(value, bdc, holidays, expected) -> None:
    import QuantLib as ql

    calendar = ql.BespokeCalendar("P1_AUDIT")
    calendar.addWeekend(ql.Saturday)
    calendar.addWeekend(ql.Sunday)
    for holiday in holidays:
        calendar.addHoliday(ql.Date(holiday.day, holiday.month, holiday.year))

    ql_bdc = {
        "FOLLOWING": ql.Following,
        "PRECEDING": ql.Preceding,
        "MODIFIED_FOLLOWING": ql.ModifiedFollowing,
    }[bdc]
    ql_value = ql.Date(value.day, value.month, value.year)
    ql_expected = calendar.adjust(ql_value, ql_bdc)

    class PythonParityCalendar:
        def is_business_day(self, check_date: date) -> bool:
            return calendar.isBusinessDay(
                ql.Date(check_date.day, check_date.month, check_date.year)
            )

    parity_calendar = PythonParityCalendar()
    assert adjust(value, bdc, parity_calendar) == expected
    assert ql_expected.year() == expected.year
    assert ql_expected.month() == expected.month
    assert ql_expected.dayOfMonth() == expected.day


def test_weekend_only_matches_quantlib() -> None:
    import QuantLib as ql

    for value in (
        date(2024, 1, 5),
        date(2024, 1, 6),
        date(2024, 1, 7),
        date(2024, 1, 8),
        date(2024, 2, 29),
    ):
        ql_date = ql.Date(value.day, value.month, value.year)
        assert WEEKENDS_ONLY.is_business_day(value) == ql.WeekendsOnly().isBusinessDay(ql_date)


def test_in_calendar_is_loaded_and_marked_illustrative() -> None:
    calendar = CSVHolidayCalendar("IN", "data/calendars/IN.csv")
    assert not calendar.is_business_day(date(2026, 1, 26))
    assert calendar.is_business_day(date(2026, 1, 27))
    with pytest.raises(ValidationError):
        calendar.is_business_day(date(2023, 12, 31))


def test_csv_requires_explicit_valid_supported_range(tmp_path) -> None:
    missing_range = tmp_path / "NO_RANGE.csv"
    missing_range.write_text("date,description\n2024-01-02,Holiday\n", encoding="utf-8")
    with pytest.raises(ValidationError) as exc:
        CSVHolidayCalendar("NO_RANGE", missing_range)
    assert exc.value.code == "E_VALIDATION"

    bad_range = tmp_path / "BAD_RANGE.csv"
    bad_range.write_text(
        "# supported_range=20240101:20241231\ndate,description\n2024-01-02,Holiday\n",
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        CSVHolidayCalendar("BAD_RANGE", bad_range)

    reversed_range = tmp_path / "REV_RANGE.csv"
    reversed_range.write_text(
        "# supported_range=2024-12-31:2024-01-01\ndate,description\n2024-01-02,Holiday\n",
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        CSVHolidayCalendar("REV_RANGE", reversed_range)


def test_malformed_and_duplicate_csv(tmp_path) -> None:
    invalid = tmp_path / "BAD.csv"
    invalid.write_text(
        "# supported_range=2024-01-01:2024-12-31\ndate,description\n2024-02-30,bad\n",
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        CSVHolidayCalendar("BAD", invalid)

    duplicate = tmp_path / "DUP.csv"
    duplicate.write_text(
        "# supported_range=2024-01-01:2024-12-31\ndate,description\n2024-01-02,x\n2024-01-02,y\n",
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        CSVHolidayCalendar("DUP", duplicate)

    out_of_range_holiday = tmp_path / "OOR.csv"
    out_of_range_holiday.write_text(
        "# supported_range=2024-01-01:2024-12-31\ndate,description\n2025-01-01,outside\n",
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        CSVHolidayCalendar("OOR", out_of_range_holiday)


def test_load_calendar_and_missing_file(tmp_path) -> None:
    assert load_calendar("WEEKENDS_ONLY") is WEEKENDS_ONLY
    assert not load_calendar("IN").is_business_day(date(2026, 1, 26))
    with pytest.raises(ValidationError):
        load_calendar("MISSING", base_dir=tmp_path)
