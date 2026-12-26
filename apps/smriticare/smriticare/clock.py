"""The only module that reads the clock. Instants are UTC epoch seconds; dates are
local to APP_TZ, which one service shares."""
import time
from datetime import date, datetime
from zoneinfo import ZoneInfo

_zone = ZoneInfo("Asia/Kolkata")


def configure(name: str) -> None:
    global _zone
    _zone = ZoneInfo(name)


def zone() -> ZoneInfo:
    return _zone


def now() -> int:
    return int(time.time())


def local(at: int) -> datetime:
    return datetime.fromtimestamp(at, _zone)


def today() -> date:
    return local(now()).date()


def start_of_day(day: date) -> int:
    return int(datetime(day.year, day.month, day.day, tzinfo=_zone).timestamp())


def parse_day(value: str) -> date:
    return date.fromisoformat(value)
