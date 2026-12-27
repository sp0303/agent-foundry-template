"""build_offer: the only source of what a client page shows."""
import hashlib
import json

from . import money, tally
from .text import t

LAYOUT = 1


def build(store, item, totals=True):
    """Frozen wording from the item; names, thread and totals are live."""
    business = store.workspace()
    project = store.get("projects", item["project_id"])
    offer = {
        "v": LAYOUT,
        "business": business["business_name"],
        "phone": business["phone"],
        "project": project["title"],
        "kind": item["kind"],
        "version": item["version"],
        "title": item["title"],
        "details": item["details"],
        "included": item["included"],
        "not_included": item["not_included"],
        "delivery_date": item["delivery_date"],
        "price_paise": item["price_paise"],
        "no_charge": bool(item["no_charge"]),
        "value_paise": item["value_paise"],
        "extra_days": item["extra_days"],
        "gst_mode": item["gst_mode"],
        "valid_until": item["valid_until"],
        "thread": store.query(
            "SELECT text, asked_at, reply, replied_at FROM questions "
            "WHERE workspace_id=:wid AND item_id=:item ORDER BY id", {"item": item["id"]}),
        "sentence": sentence(item),
    }
    earlier = set_aside_before(store, item)
    if earlier:  # only then, so that pages already open keep their fingerprint
        offer["set_aside"] = earlier
    if totals and item["kind"] != "scope" and item["price_paise"] is not None:
        offer.update(figures(store, project, item))
    return offer


def set_aside_before(store, item):
    """Answers to earlier versions that the business has set aside, oldest first. `at` is when
    the answer was given."""
    found = []
    while item["replaces_id"]:
        item = store.get("items", item["replaces_id"])
        if item["status"] == "set_aside":
            found.append({"answer": item["answer"], "at": item["closed_at"],
                          "price_paise": item["price_paise"], "no_charge": bool(item["no_charge"])})
    return found[::-1]


def figures(store, project, item):
    """Total and delivery before and after this item."""
    rows = store.query("SELECT * FROM items_now WHERE workspace_id=:wid AND project_id=:pid ORDER BY id",
                       {"pid": project["id"]})
    live = [i for i in tally.counted(rows)
            if i["id"] not in (item["id"], item["confirms_id"])]  # never count it twice
    after = live + [item]
    price = item["price_paise"] or 0
    return {
        "total_before": tally.total(project["agreed_paise"], live),
        "total_after": tally.total(project["agreed_paise"], live) + price,
        "delivery_before": tally.delivery(project["delivery_date"], live),
        "delivery_after": tally.delivery(project["delivery_date"], after),
        "noted_in_total": tally.noted_amount(live),
    }


def sentence(item):
    values = {"price": money.fmt(item["price_paise"] or 0), "gst": t("gst." + item["gst_mode"])}
    if item["kind"] == "scope":
        return t("client.sentence.scope", **values)
    if item["no_charge"]:
        return t("client.sentence.nocharge")
    return t("client.sentence.extra", **values)


def canonical(offer):
    return json.dumps(offer, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def fingerprint(offer):
    return hashlib.sha256(canonical(offer).encode("utf-8")).hexdigest()
