"""Dates, times and doses as people read them. Month and day names live in text/."""
import re
from datetime import date

from markupsafe import Markup, escape

from . import clock
from .text import DAYS, MONTHS, t


def day(value: str | None, weekday: bool = False, year: bool = True) -> str:
    if not value:
        return ""
    when = date.fromisoformat(value)
    out = f"{when.day} {MONTHS[when.month - 1]}"
    if year:
        out = f"{out} {when.year}"
    return f"{DAYS[when.weekday()]} {out}" if weekday else out


def time_of_day(value: str | None) -> str:
    if not value:
        return ""
    hour, minute = map(int, value.split(":"))
    return f"{hour % 12 or 12}:{minute:02d} {t('time.am' if hour < 12 else 'time.pm')}"


def moment(at: int) -> str:
    when = clock.local(at)
    return f"{day(when.date().isoformat())}, {time_of_day(when.strftime('%H:%M'))}"


def milli(value: int | None) -> str:
    """500 -> '0.5'; 2000 -> '2'."""
    if value is None:
        return ""
    whole, part = divmod(value, 1000)
    return f"{whole}.{part:03d}".rstrip("0") if part else str(whole)


STATED_UNITS = re.compile(r"[0-9]+(\.[0-9]+)?(-[0-9]+(\.[0-9]+)?){2,3}")  # '1-0-1' says how many


def dose(values) -> str | None:
    """The pattern as written, else units per day, else nothing."""
    keys = values.keys()
    if "pattern" in keys and values["pattern"]:
        units = values["units_milli"] if "units_milli" in keys else None
        if units and not STATED_UNITS.fullmatch(values["pattern"]):
            return t("dose.with_units", pattern=values["pattern"], units=milli(units))
        return values["pattern"]
    if "units_milli" in keys and values["units_milli"]:
        return t("dose.per_day", units=milli(values["units_milli"]))
    return None


def join_names(items: list) -> str:
    if len(items) < 2:
        return "".join(items)
    return t("list.and", first=", ".join(items[:-1]), last=items[-1])


def file_size(size: int) -> str:
    if size < 1024 * 1024:
        return t("size.kb", n=max(1, round(size / 1024)))
    return t("size.mb", n=f"{size / 1024 / 1024:.1f}")


DOSE_PATTERN = re.compile(r"(?<![\w.])[0-9]+(?:\.[0-9]+)?(?:-[0-9]+(?:\.[0-9]+)?){2,3}(?![\w.]*[0-9])")


def keep_doses(text) -> Markup:
    """Escape `text` and stop '1-0-1' from breaking at its hyphens: a half-read dose misleads."""
    return Markup(DOSE_PATTERN.sub(lambda m: f'<span class="nowrap">{m[0]}</span>', str(escape(text))))


# Hidden fields and choices: not something a person typed.
NOT_TYPED = re.compile(r"(^|-)(csrf|page|base|form_key|seen|asked|offered|action|dup|doctor|report|merge|same_doctor|"
                       r"changed_any|back|draft|tick|choice|why|for|seen-[0-9]+)$|^replace-|^fu-as$")


def typed_words(form, prefix: str = "") -> list:
    return [value.strip() for name, value in form.items()
            if name.startswith(prefix) and not NOT_TYPED.search(name) and value.strip()]
