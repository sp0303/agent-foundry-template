"""Parsing and input limits. Errors are text keys; typed values are kept."""
import re
import unicodedata
from datetime import date, timedelta

from . import clock, money

NAME_MAX = 120
LONG_MAX = 3000
QUESTION_MAX = 1000
REASON_MAX = 500
EARLIEST = date(2000, 1, 1)
DELIVERY_AHEAD = timedelta(days=3653)  # ten years
_BLANK_CHARS = frozenset("\u115f\u1160\u3164\uffa0\u2800")


def _has_visible(text):
    return any(
        unicodedata.category(c) not in ("Cc", "Cf", "Co", "Cs")
        and unicodedata.category(c)[0] not in ("Z", "M")
        and c not in _BLANK_CHARS
        for c in text
    )


def clean(text, multiline=False):
    """Trim and drop control characters; newlines stay in long text."""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    keep = []
    for char in text:
        if char == "\n" and multiline:
            keep.append(char)
        elif char in "\n\t":
            keep.append(" ")
        elif unicodedata.category(char) not in ("Cc", "Cs"):
            keep.append(char)
    return "".join(keep).strip()


def name_of_approver(text):
    """1-80 characters with at least one letter in any script, or None."""
    value = clean(text)
    return value if 0 < len(value) <= 80 and any(c.isalpha() for c in value) else None


def phone(text):
    """'98000 00000' -> '919800000000'. None when not a phone number."""
    compact = re.sub(r"[ \-().]", "", text)
    match = re.fullmatch(r"(?:\+?91|0)?([6-9][0-9]{9})", compact)
    if match:
        return "91" + match.group(1)
    match = re.fullmatch(r"\+([0-9]{8,15})", compact)
    return match.group(1) if match else None


def phone_display(stored):
    if not stored:
        return ""
    if len(stored) == 12 and stored.startswith("91"):
        return f"{stored[2:7]}\u00a0{stored[7:]}"
    return "+" + stored


def email(text):
    if len(text) <= 200 and re.fullmatch(r"[^@\s?&,;]+@[^@\s?&,;]+", text):
        return text
    return None


class Form:
    def __init__(self, data):
        self.data = data
        self.errors = {}

    def error(self, name, key):
        self.errors.setdefault(name, key)

    def raw(self, name):
        return self.data.get(name, "")

    def text(self, name, required=None, limit=NAME_MAX, multiline=False):
        value = clean(self.raw(name), multiline)
        if len(value) > limit:
            self.error(name, "error.too_long")
        elif required and (not value or not _has_visible(value)):
            self.error(name, required)
        return value or None

    def long(self, name, limit=LONG_MAX):
        return self.text(name, limit=limit, multiline=True)

    def money(self, name, required=None, above_zero=False):
        value = clean(self.raw(name))
        if not value:
            if required:
                self.error(name, required)
            return None
        paise = money.parse(value)
        if paise is None or (above_zero and paise == 0):
            self.error(name, "error.money")
            return None
        return paise

    def days(self, name):
        value = clean(self.raw(name)) or "0"
        if not re.fullmatch(r"[0-9]{1,3}", value) or int(value) > 365:
            self.error(name, "error.days")
            return 0
        return int(value)

    def date(self, name, required=None, earliest=None, latest=None, out_of_range="error.date",
             too_early=None):
        value = clean(self.raw(name))
        if not value:
            if required:
                self.error(name, required)
            return None
        try:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                raise ValueError
            day = date.fromisoformat(value)
        except ValueError:
            self.error(name, "error.date")
            return None
        if earliest and day < earliest:
            self.error(name, too_early or out_of_range)
        elif latest and day > latest:
            self.error(name, out_of_range)
        return value

    def delivery_date(self, name="delivery_date"):
        return self.date(name, earliest=EARLIEST, latest=clock.today() + DELIVERY_AHEAD,
                         out_of_range="error.date.range")

    def valid_until(self, name="valid_until"):
        today = clock.today()
        value = self.date(name, earliest=today, latest=today + timedelta(days=365),
                          out_of_range="error.date.future")
        return value or (today + timedelta(days=7)).isoformat()

    def phone(self, name, required=None):
        value = clean(self.raw(name))
        if not value:
            if required:
                self.error(name, required)
            return None
        stored = phone(value)
        if stored is None:
            self.error(name, "error.phone")
        return stored

    def email(self, name):
        value = clean(self.raw(name))
        if not value:
            return None
        if email(value) is None:
            self.error(name, "error.email")
        return value

    def gstin(self, name):
        value = clean(self.raw(name)).upper()
        if not value:
            return None
        if not re.fullmatch(r"[0-9A-Z]{15}", value):
            self.error(name, "error.gstin")
        return value
