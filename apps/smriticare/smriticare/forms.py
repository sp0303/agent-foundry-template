"""Parsing and limits for submitted values. Errors are collected per field as messages."""
import re
import secrets
import unicodedata
from datetime import date
from decimal import Decimal

from .text import t

NAME = 120
LONG = 500
NOTES = 1000
TELL = 2000
SAID = 5000
MAX_ROWS = 20

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


class Stale(Exception):
    """Someone else changed the record since this form was shown (HTTP 409)."""

    def __init__(self, medicine_id: int | None = None):
        super().__init__("stale")
        self.medicine_id = medicine_id


class FormError(Exception):
    def __init__(self, errors: dict):
        super().__init__("invalid form")
        self.errors = errors


def clean(value: str | None, multiline: bool = False) -> str | None:
    value = (value or "").replace("\r\n", "\n").replace("\r", "\n")
    if not multiline:
        value = value.replace("\n", " ").replace("\t", " ")
    value = _CONTROL.sub("", value).strip()
    return value or None


def parse_date(value: str | None) -> date | None:
    if not value or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return None
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return None
    return day if 1900 <= day.year <= 2199 else None


def row_id(value: str | None) -> int:
    """A record number from a form, or 0. Only plain digits that fit the database."""
    return int(value) if value and re.fullmatch(r"[0-9]{1,18}", value) else 0


def parse_milli(value: str) -> int | None:
    """'0.5' -> 500. At most three decimals."""
    if not re.fullmatch(r"(\d{1,6}(\.\d{0,3})?|\.\d{1,3})", value):
        return None
    return int(Decimal(value) * 1000)


class Form:
    def __init__(self, data):
        self.data = data
        self.errors: dict[str, str] = {}

    def fail(self, name: str, key: str, **values) -> None:
        self.errors.setdefault(name, t(key, **values))

    def check(self) -> None:
        if self.errors:
            raise FormError(self.errors)

    def text(self, name: str, limit: int = NAME, required: bool = False, multiline: bool = False):
        value = clean(self.data.get(name), multiline)
        if value is None:
            if required:
                self.fail(name, "error.required")
        elif len(value) > limit:
            self.fail(name, "error.too_long", limit=limit)
        return value

    def name(self, field: str):
        """A doctor's or medicine's name: needs something to tell it apart from another."""
        value = self.text(field, required=True)
        if value and all(unicodedata.category(c)[0] in "PSZC" for c in value):
            self.fail(field, "error.name_letters")
        return value

    def long(self, name: str, limit: int, required: bool = False):
        return self.text(name, limit, required, multiline=True)

    def day(self, name: str, required: bool = False, latest: date | None = None,
            earliest: date | None = None) -> str | None:
        raw = clean(self.data.get(name))
        if raw is None:
            if required:
                self.fail(name, "error.required")
            return None
        day = parse_date(raw)
        if day is None:
            self.fail(name, "error.date")
            return None
        if latest and day > latest:
            self.fail(name, "error.date_future")
        if earliest and day < earliest:
            self.fail(name, "error.date_past")
        return day.isoformat()

    def clock_time(self, name: str) -> str | None:
        raw = clean(self.data.get(name))
        if raw is None:
            return None
        match = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)(:\d\d(\.\d+)?)?", raw)
        if not match:
            self.fail(name, "error.time")
            return None
        return f"{match[1]}:{match[2]}"

    def choice(self, name: str, options, required: bool = False):
        value = clean(self.data.get(name))
        if value is None:
            if required:
                self.fail(name, "error.choose")
            return None
        if value not in options:
            self.fail(name, "error.choose")
            return None
        return value

    def whole(self, name: str, low: int, high: int) -> int | None:
        raw = clean(self.data.get(name))
        if raw is None:
            return None
        if not re.fullmatch(r"\d{1,6}", raw) or not low <= int(raw) <= high:
            self.fail(name, "error.number_range", low=low, high=high)
            return None
        return int(raw)

    def milli(self, name: str, low: str, high: str, required: bool = False) -> int | None:
        raw = clean(self.data.get(name))
        if raw is None:
            if required:
                self.fail(name, "error.required")
            return None
        value = parse_milli(raw)
        if value is None or not parse_milli(low) <= value <= parse_milli(high):
            self.fail(name, "error.number_range", low=low, high=high)
            return None
        return value

    def ticked(self, name: str, key: str = "error.tick") -> bool:
        if not self.data.get(name):
            self.fail(name, key)
            return False
        return True


def new_form_key() -> str:
    return secrets.token_hex(16)


def form_key(data) -> str:
    """The key a creating form carries; a missing or odd one gets a fresh value."""
    value = data.get("form_key", "")
    return value if re.fullmatch(r"[0-9a-f]{32}", value) else new_form_key()


def row_indexes(data, prefix: str) -> list[int]:
    """Indexes of repeated rows named prefix-N-field that were submitted."""
    found = set()
    pattern = re.compile(rf"{re.escape(prefix)}-(\d{{1,2}})-[a-z_]+")
    for name in data:
        match = pattern.fullmatch(name)
        if match and int(match[1]) < MAX_ROWS:
            found.add(int(match[1]))
    return sorted(found)
