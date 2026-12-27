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


def lines(items):
    """{item id: the piece of work it belongs to}: a note with everything asked about it, or one
    extra with all its versions."""
    by_id = {i["id"]: i for i in items}

    def line(item):
        if item.get("confirms_id"):
            return item["confirms_id"]
        while item.get("replaces_id") in by_id:
            item = by_id[item["replaces_id"]]
        return item["id"]

    return {i["id"]: line(i) for i in items}


def already_billed(counted_items, items, billed_ids):
    """{item id: paise} of a counted extra's price that was billed before it: on the note it
    confirms, or on an earlier answer that was then set aside. A billing reaches up to its item's
    price, so the furthest one counts."""
    line = lines(items)
    reached = {}
    for item in items:
        if item["id"] in billed_ids and item.get("status") in ("noted", "set_aside"):
            key = line[item["id"]]
            reached[key] = max(reached.get(key, 0), item["price_paise"])
    return {i["id"]: reached[line[i["id"]]] for i in counted_items
            if i["kind"] == "extra" and line[i["id"]] in reached}


def held_notes(items, billed_ids):
    """Ids of notes that must not be offered for billing: money is still billed on a confirmation
    of theirs that was set aside."""
    return {i["confirms_id"] for i in items
            if i.get("status") == "set_aside" and i["confirms_id"] and i["id"] in billed_ids}


def unbilled(counted_items, billed_ids, already=None, held=()):
    """The counted items that still need billing, each with what is still owed on it."""
    already = already or {}
    owed = []
    for item in counted_items:
        rest = item["price_paise"] - already.get(item["id"], 0)
        if rest > 0 and item["id"] not in billed_ids and item["id"] not in held:
            owed.append({**item, "owed_paise": rest, "already_paise": already.get(item["id"], 0)})
    return owed


def overbilled(counted_items, already):
    """Confirmed for less than was already billed."""
    return [{**i, "over_paise": already[i["id"]] - i["price_paise"]} for i in counted_items
            if already.get(i["id"], 0) > i["price_paise"]]


def refused_billed(items, billed_ids):
    """Notes that were billed and that the client then turned down. Nothing is owed on them and
    they are in no total, but the money billed has to stay in sight."""
    said = {status: {i["confirms_id"] for i in items if i["status"] == status} for status in ANSWERED}
    return [{**i, "over_paise": i["price_paise"], "refused": True} for i in items
            if i["status"] == "noted" and i["id"] in billed_ids
            and i["id"] in said["declined"] - said["approved"]]


def billed_then_set_aside(items, amounts):
    """Billed, and the answer then set aside: nothing is owed, but it has to stay in sight."""
    return [{**i, "over_paise": amounts[i["id"]], "set_aside_billed": True}
            for i in items if i["id"] in amounts]


def amount(items, key="price_paise"):
    return sum(i[key] for i in items)


def noted_amount(items):
    return sum(i["price_paise"] for i in items if i["kind"] == "noted")


def project(agreed_paise, delivery_date, items, billed_ids, set_aside=None):
    """All the figures one project shows, computed once."""
    live = counted(items)
    approved = [i for i in live if i["kind"] == "extra"]
    noted = [i for i in live if i["kind"] == "noted"]
    already = already_billed(live, items, billed_ids)
    held = held_notes(items, billed_ids)
    owed = unbilled(live, billed_ids, already, held)
    refused = refused_billed(items, billed_ids)
    line = lines(items)
    settled = {line[i["id"]] for i in approved}
    gone = [i for i in billed_then_set_aside(items, set_aside or {}) if line[i["id"]] not in settled]
    return {
        "agreed": agreed_paise,
        "approved": amount(approved),
        "approved_count": len(approved),
        "noted": amount(noted),
        "noted_count": len(noted),
        "total": total(agreed_paise, live),
        "goodwill": goodwill(live),
        "delivery": delivery(delivery_date, live),
        "unbilled": amount(owed, "owed_paise"),
        "unbilled_noted": noted_amount(owed),
        "unbilled_items": owed,
        "already": already,
        "held": held,
        "overbilled": overbilled(live, already) + refused + gone,
        "refused": {i["id"]: i["over_paise"] for i in refused},
        "set_aside_billed": {i["id"]: i["over_paise"] for i in gone},
        "counted_ids": {i["id"] for i in live},
    }
