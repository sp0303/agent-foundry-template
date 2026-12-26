"""One-event .ics files, built by hand."""
from datetime import date, datetime, timedelta, timezone


def escape(value: str) -> str:
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    return (value.replace("\\", "\\\\").replace(";", "\\;")
            .replace(",", "\\,").replace("\n", "\\n"))


def fold(line: str) -> str:
    """Lines of at most 75 octets; continuation lines start with a space. A character
    is never split."""
    out, current, size = [], "", 0
    for char in line:
        width = len(char.encode("utf-8"))
        if size + width > 75:
            out.append(current)
            current, size = " ", 1
        current += char
        size += width
    out.append(current)
    return "\r\n".join(out)


def build_event(*, uid: str, summary: str, day: str, time: str | None, zone, stamp: int,
                location: str | None = None) -> str:
    """A timed event lasts an hour and is written in UTC; without a time it is all-day."""
    utc = "%Y%m%dT%H%M%SZ"
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//smriticare//EN", "BEGIN:VEVENT",
             f"UID:{uid}", f"DTSTAMP:{datetime.fromtimestamp(stamp, timezone.utc).strftime(utc)}"]
    first = date.fromisoformat(day)
    if time:
        hour, minute = map(int, time.split(":"))
        start = datetime(first.year, first.month, first.day, hour, minute, tzinfo=zone).astimezone(timezone.utc)
        lines += [f"DTSTART:{start.strftime(utc)}", f"DTEND:{(start + timedelta(hours=1)).strftime(utc)}"]
    else:
        lines += [f"DTSTART;VALUE=DATE:{first.strftime('%Y%m%d')}",
                  f"DTEND;VALUE=DATE:{(first + timedelta(days=1)).strftime('%Y%m%d')}"]
    lines.append(f"SUMMARY:{escape(summary)}")
    if location:
        lines.append(f"LOCATION:{escape(location)}")
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return "".join(fold(line) + "\r\n" for line in lines)
