"""Deterministic calendar interface and CSV holiday calendars."""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path
from typing import Protocol

from bond_engine.errors import ValidationError


class Calendar(Protocol):
    """Calendar protocol returning whether a date is a business day."""

    def is_business_day(self, value: date) -> bool:
        """Return True for a supported business day."""
        ...


class WeekendsOnly:
    """Calendar with no holidays: only Saturday and Sunday are closed."""

    def is_business_day(self, value: date) -> bool:
        """Return False on Saturday or Sunday, otherwise True."""
        return value.weekday() < 5


WEEKENDS_ONLY = WeekendsOnly()


def _parse_iso_yyyy_mm_dd(text: str) -> date:
    if len(text) != 10 or text[4] != "-" or text[7] != "-":
        raise ValueError(f"Expected YYYY-MM-DD, got {text!r}")
    return date.fromisoformat(text)


class CSVHolidayCalendar:
    """A CSV calendar requiring dates within an explicitly declared range."""

    def __init__(self, calendar_id: str, csv_path: str | Path) -> None:
        self.calendar_id = calendar_id
        path = Path(csv_path)
        if not path.is_file():
            raise ValidationError("calendar", f"Calendar file not found: {path}")

        holidays: set[date] = set()
        with path.open("r", encoding="utf-8", newline="") as handle:
            raw_lines = handle.readlines()
            range_marker = "# supported_range="
            supported_range: tuple[date, date] | None = None
            for raw_line in raw_lines:
                stripped = raw_line.strip()
                if stripped.startswith(range_marker):
                    if supported_range is not None:
                        raise ValidationError("calendar", f"Duplicate supported_range in {path}")
                    try:
                        start_text, end_text = stripped[len(range_marker) :].split(":", maxsplit=1)
                        supported_range = (
                            _parse_iso_yyyy_mm_dd(start_text),
                            _parse_iso_yyyy_mm_dd(end_text),
                        )
                    except ValueError as exc:
                        raise ValidationError(
                            "calendar", f"Malformed supported_range in {path}: {stripped}"
                        ) from exc
                    if supported_range[1] < supported_range[0]:
                        raise ValidationError("calendar", f"Reversed supported_range in {path}")

            if supported_range is None:
                raise ValidationError(
                    "calendar",
                    f"Calendar file missing '# supported_range=YYYY-MM-DD:YYYY-MM-DD': {path}",
                )

            lines = [line for line in raw_lines if not line.lstrip().startswith("#")]
        if not lines:
            raise ValidationError("calendar", f"Calendar file is empty: {path}")

        reader = csv.DictReader(lines)
        if reader.fieldnames is None:
            raise ValidationError("calendar", f"Calendar file has no header: {path}")
        fields = {name.strip() for name in reader.fieldnames}
        if "date" not in fields:
            raise ValidationError("calendar", f"Calendar file requires a date column: {path}")

        for row_number, row in enumerate(reader, start=2):
            raw_date = (row.get("date") or "").strip()
            if not raw_date:
                raise ValidationError("calendar", f"Blank date at row {row_number} in {path}")
            try:
                holiday = _parse_iso_yyyy_mm_dd(raw_date)
            except ValueError as exc:
                raise ValidationError(
                    "calendar", f"Invalid ISO date {raw_date!r} at row {row_number} in {path}"
                ) from exc
            if holiday in holidays:
                raise ValidationError(
                    "calendar", f"Duplicate holiday {raw_date} at row {row_number} in {path}"
                )
            if holiday < supported_range[0] or holiday > supported_range[1]:
                raise ValidationError(
                    "calendar",
                    f"Holiday {raw_date} at row {row_number} is outside supported_range in {path}",
                )
            holidays.add(holiday)

        if not holidays:
            raise ValidationError("calendar", f"Calendar file has no holiday rows: {path}")
        self._holidays = frozenset(holidays)
        self.start_date, self.end_date = supported_range

    def is_business_day(self, value: date) -> bool:
        """Return False in weekends or holidays, raising outside the declared holiday range."""
        if value < self.start_date or value > self.end_date:
            raise ValidationError(
                "calendar_date",
                f"Date {value.isoformat()} is outside calendar {self.calendar_id} range "
                f"{self.start_date.isoformat()} to {self.end_date.isoformat()}",
            )
        return value.weekday() < 5 and value not in self._holidays


def load_calendar(calendar_id: str, base_dir: str | Path = "data/calendars") -> Calendar:
    """Resolve a known calendar ID without a silent fallback."""
    if calendar_id == "WEEKENDS_ONLY":
        return WEEKENDS_ONLY
    path = Path(base_dir) / f"{calendar_id}.csv"
    return CSVHolidayCalendar(calendar_id, path)
