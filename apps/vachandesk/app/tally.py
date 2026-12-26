"""Which extras count, and what they add up to. Pure functions over item rows."""
from datetime import date, timedelta

ANSWERED = ("approved", "declined")


def answered_notes(items):
    """Ids of noted extras the client has since answered."""
    return {i["confirms_id"] for i in items if i["confirms_id"] and i["status"] in ANSWERED}


def counted(items):
    answered = answered_notes(items)
    return [i for i in items
            if (i["kind"] == "extra" and i["status"] == "approved")
            or (i["kind"] == "noted" and i["status"] == "noted" and i["id"] not in answered)]


def total(agreed_paise, counted_items):
    return agreed_paise + sum(i["price_paise"] for i in counted_items)


def goodwill(counted_items):
    return sum(i["value_paise"] for i in counted_items if i["no_charge"])


def delivery(delivery_date, counted_items):
    """Calendar days; weekends are not skipped. None without a delivery date."""
    if not delivery_date:
        return None
    days = sum(i["extra_days"] for i in counted_items)
    try:
        return (date.fromisoformat(delivery_date) + timedelta(days=days)).isoformat()
    except (OverflowError, ValueError):  # past the calendar; never take a page down
        return date.max.isoformat()


def unbilled(counted_items, billed_ids):
    """The counted items that still need billing."""
    return [i for i in counted_items if i["price_paise"] > 0 and i["id"] not in billed_ids]


def amount(items):
    return sum(i["price_paise"] for i in items)


def noted_amount(items):
    return sum(i["price_paise"] for i in items if i["kind"] == "noted")


def project(agreed_paise, delivery_date, items, billed_ids):
    """All the figures one project shows, computed once."""
    live = counted(items)
    approved = [i for i in live if i["kind"] == "extra"]
    noted = [i for i in live if i["kind"] == "noted"]
    owed = unbilled(live, billed_ids)
    return {
        "agreed": agreed_paise,
        "approved": amount(approved),
        "approved_count": len(approved),
        "noted": amount(noted),
        "noted_count": len(noted),
        "total": total(agreed_paise, live),
        "goodwill": goodwill(live),
        "delivery": delivery(delivery_date, live),
        "unbilled": amount(owed),
        "unbilled_noted": noted_amount(owed),
        "unbilled_items": owed,
        "counted_ids": {i["id"] for i in live},
    }
