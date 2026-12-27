"""WhatsApp and email texts and links. The owner's own device sends them."""
from datetime import date
from urllib.parse import quote

from . import clock, money, views
from .text import t


def pick(item, kind=None):
    """Which message fits this item; kind is 'nudge', 'answered' or 'record' when asked for, or 'again' when an unchanged
    extra goes out once more."""
    if kind in ("nudge", "answered", "record"):
        return kind
    if item["kind"] == "scope":
        return "scope"
    if item["no_charge"]:
        return "nocharge"
    if item["version"] > 1 and kind != "again":
        return "newversion"
    return "send"


def body(item, project, client, business, link, kind=None):
    which = pick(item, kind)
    if which == "nocharge" and not item["value_paise"]:
        which = "nocharge_plain"
    values = {
        "contact": client["contact"], "title": item["title"], "project": project["title"],
        "price": money.fmt(item["price_paise"] or 0), "gst": t("gst." + item["gst_mode"]),
        "value": money.fmt(item["value_paise"]), "link": link, "business": business["business_name"],
    }
    text = t("message." + which, **values)
    if which == "nudge":
        left = (date.fromisoformat(item["valid_until"]) - clock.today()).days
        if left <= 1:
            text += "\n" + t("message.nudge.last", date=views.date_text(item["valid_until"]))
    return text


def covering(message, item, link):
    """A covering message a person has read, then our own line with the price and the link."""
    if item["no_charge"]:
        return t("message.covering_free", message=message, title=item["title"], link=link)
    return t("message.covering", message=message, title=item["title"],
             price=money.fmt(item["price_paise"]), gst=t("gst." + item["gst_mode"]), link=link)


def subject(item, project):
    return t("message.subject", title=item["title"], project=project["title"])


def whatsapp(phone, text):
    return f"https://wa.me/{phone or ''}?text={quote(text, safe='')}"


def mailto(address, subject_line, text):
    encoded = quote(text.replace("\n", "\r\n"), safe="")
    return f"mailto:{quote(address, safe='@')}?subject={quote(subject_line, safe='')}&body={encoded}"
