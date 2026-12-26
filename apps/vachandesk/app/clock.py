"""The only module that reads the clock."""
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

_tz = ZoneInfo("Asia/Kolkata")


def configure(name):
    global _tz
    _tz = ZoneInfo(name)


def now():
    """Whole UTC epoch seconds."""
    return int(time.time())


def local(at):
    return datetime.fromtimestamp(at, _tz)


def today():
    """The calendar date in the service time zone."""
    return local(now()).date()


def day_after_start(day):
    """First second of the day after `day` (YYYY-MM-DD), as epoch seconds."""
    following = min(date.fromisoformat(day), date.max - timedelta(days=1)) + timedelta(days=1)
    return int(datetime(following.year, following.month, following.day, tzinfo=_tz).timestamp())
