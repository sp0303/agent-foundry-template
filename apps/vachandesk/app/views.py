"""Formatting and small helpers shared by the pages."""
from datetime import date

from . import clock
from .text import t


def date_text(value, year=True):
    """'2026-06-24' -> '24 June 2026'"""
    if not value:
        return ""
    day = date.fromisoformat(value)
    month = t(f"month.{day.month}")
    return f"{day.day} {month} {day.year}" if year else f"{day.day} {month}"


def year_needed(*days):
    """True when any of these dates is outside the current year, so the year must be shown."""
    return any(date.fromisoformat(d).year != clock.today().year for d in days if d)


def day_of(at):
    """The service-zone date of an instant."""
    return date_text(clock.local(at).date().isoformat())


def moment(at):
    """'24 June 2026, 4:12 pm IST'"""
    when = clock.local(at)
    hour = when.hour % 12 or 12
    half = t("time.pm" if when.hour >= 12 else "time.am")
    return f"{day_of(at)}, {hour}:{when.minute:02d} {half} {when.tzname()}"


def days_ago(at):
    return (clock.today() - clock.local(at).date()).days


def days_left(day):
    return (date.fromisoformat(day) - clock.today()).days


def step(paise):
    """Block height class ('step-0' to 'step-5') from integer paise or None."""
    if not paise or paise <= 0:
        return "step-0"
    if paise < 20_000 * 100:
        return "step-1"
    if paise < 100_000 * 100:
        return "step-2"
    if paise < 500_000 * 100:
        return "step-3"
    if paise < 2_500_000 * 100:
        return "step-4"
    return "step-5"
