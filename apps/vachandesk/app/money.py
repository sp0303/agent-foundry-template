"""Money is whole paise. No floats anywhere."""
import re

MAX_PAISE = 999_999_999_99  # ₹99,99,99,999.99


def parse(text):
    """'₹1,25,000.50' -> 12500050. None when it is not an amount we accept."""
    cleaned = re.sub(r"[ ,₹\u00a0]", "", text or "")
    match = re.fullmatch(r"([0-9]+)(?:\.([0-9]{1,2}))?", cleaned)
    if not match or len(match.group(1).lstrip("0")) > 11:  # before int(), which has its own limit
        return None
    paise = int(match.group(1).lstrip("0") or "0") * 100 + int((match.group(2) or "").ljust(2, "0"))
    return paise if paise <= MAX_PAISE else None


def _group(rupees):
    text = str(rupees)
    head, tail = text[:-3], text[-3:]
    if not head:
        return tail
    pairs = []
    while head:
        pairs.insert(0, head[-2:])
        head = head[:-2]
    return ",".join(pairs + [tail])


def fmt(paise):
    """Indian grouping; paise only when not zero."""
    sign = "-" if paise < 0 else ""
    rupees, rest = divmod(abs(paise), 100)
    return f"{sign}₹{_group(rupees)}" + (f".{rest:02d}" if rest else "")


def plain(paise):
    """For CSV and form fields: 4000.00"""
    rupees, rest = divmod(paise, 100)
    return f"{rupees}.{rest:02d}"


def field(paise):
    """For prefilling an input: 4000 or 4000.50"""
    if paise is None:
        return ""
    return str(paise // 100) if paise % 100 == 0 else plain(paise)
