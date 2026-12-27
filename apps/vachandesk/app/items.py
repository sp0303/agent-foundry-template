"""The state machine. The only writer of items, approvals, billings and set_asides.

Items are read through the view items_now, where an answer the owner has set aside is neither
'approved' nor 'declined': code that asks for either then leaves it out by itself.

draft --send--> sent --approve--> approved
                     --decline--> declined
                     --withdraw or revise--> withdrawn          noted --remove--> removed
"""
from datetime import date

from . import clock, links, offer, tally
from .db import tx

SCOPE_DAYS = 7
FRESH_LINKS = 20  # fresh links for one extra or scope, all versions together


class Refused(Exception):
    """A move that is not allowed now. `key` is a text key for the person."""

    def __init__(self, key, status=409, item_id=None):
        super().__init__(key)
        self.key = key
        self.status = status
        self.over_limit = key.startswith("error.plan.")
        self.item_id = item_id


# ---- reading ---------------------------------------------------------------

def rows(store, project_id=None):
    if project_id is None:
        return store.query("SELECT * FROM items_now WHERE workspace_id=:wid ORDER BY id")
    return store.query("SELECT * FROM items_now WHERE workspace_id=:wid AND project_id=:pid ORDER BY id",
                       {"pid": project_id})


def billed(store):
    """What counts as billed: {item id: when}. A billed note that the client then confirmed for no
    more than its price makes the confirmation billed too; no second row is written."""
    found = {r["item_id"]: r["billed_at"]
             for r in store.query("SELECT item_id, billed_at FROM billings WHERE workspace_id=:wid")}
    for row in store.query(
            "SELECT i.id, b.billed_at FROM items_now i JOIN items_now n ON n.id=i.confirms_id "
            "JOIN billings b ON b.item_id=n.id WHERE i.workspace_id=:wid AND i.status='approved' "
            "AND i.price_paise <= n.price_paise"):
        found.setdefault(row["id"], row["billed_at"])
    return found


def billing_ids(store):
    """{item id: the billing an "Undo billed" on it takes back}, only where that billing is the
    newest of its line: for the item the billing is on, and for an approved extra of the same line
    that has no billing of its own."""
    every = rows(store)
    line = tally.lines(every)
    newest = {}
    for row in store.query("SELECT id, item_id FROM billings WHERE workspace_id=:wid ORDER BY id"):
        newest[line[row["item_id"]]] = (row["id"], row["item_id"])
    found = {item_id: bid for bid, item_id in newest.values()}
    for item in every:
        if item["kind"] == "extra" and item["status"] == "approved":
            hit = newest.get(line[item["id"]])
            if hit:
                found.setdefault(item["id"], hit[0])
    return found


def set_aside_billed(store):
    """{item id: paise} billed for an answer that was then set aside: what its billing added to
    those made before it for the same work, so only the difference if a note was billed first."""
    every = {r["id"]: r for r in rows(store)}
    line = tally.lines(list(every.values()))
    reached, found = {}, {}
    for billing in store.query(
            "SELECT item_id FROM billings WHERE workspace_id=:wid ORDER BY id"):
        item = every[billing["item_id"]]
        before = reached.get(line[item["id"]], 0)
        if item["status"] == "set_aside":
            found[item["id"]] = max(item["price_paise"] - before, 0)
        reached[line[item["id"]]] = max(before, item["price_paise"])
    return found


def successors(all_rows):
    return {r["replaces_id"]: r for r in all_rows if r["replaces_id"]}


def later_by_id(all_rows):
    """{id: the later versions that decide its state}: at most one that was sent and one that was
    not, worked out for every row in a single pass."""
    by_replaces = successors(all_rows)
    found = {}
    for row in sorted(all_rows, key=lambda r: r["id"], reverse=True):  # later versions first
        after = by_replaces.get(row["id"])
        if after is None:
            found[row["id"]] = []
            continue
        kept = {v["sent_at"] is None: v for v in found[after["id"]] + [after]}
        found[row["id"]] = list(kept.values())
    return found


def chain(store, item):
    """Every version after this one, oldest first."""
    return store.query(
        "WITH RECURSIVE after(id) AS ("
        " SELECT id FROM items_now WHERE workspace_id=:wid AND replaces_id=:id"
        " UNION ALL SELECT i.id FROM items_now i JOIN after a ON i.replaces_id=a.id) "
        "SELECT * FROM items_now WHERE workspace_id=:wid AND id IN after ORDER BY id",
        {"id": item["id"]})


def view_state(item, later, now):
    """The first that fits (architecture 5.2). Expiry is worked out, never stored."""
    status = item["status"]
    if status in ("noted", "removed", "draft", "approved", "set_aside"):
        return status
    if any(v["sent_at"] is not None for v in later):
        return "replaced"
    if status == "declined":
        return "declined"
    if status == "withdrawn":
        return "updating" if any(v["status"] == "draft" for v in later) else "withdrawn"
    return "open" if now < item["expires_at"] else "expired"


def state(store, item, now=None):
    return view_state(item, chain(store, item), clock.now() if now is None else now)


def newest_sent(later):
    sent = [v for v in later if v["sent_at"] is not None]
    return sent[-1] if sent else None


# ---- limits ----------------------------------------------------------------

def count_extras(store):
    return store.one(
        "SELECT COUNT(*) AS n FROM items_now WHERE workspace_id=:wid AND kind<>'scope'")["n"]


def check_extra_limit(store, plan):
    if count_extras(store) >= plan["extras"]:
        raise Refused("error.plan.extras")


def check_version_limit(previous, plan):
    if previous["version"] >= plan["versions"]:
        raise Refused("error.plan.versions")


# ---- drafts and sending (callers hold the transaction) -----------------------

def create_draft(store, project, fields, form_key=None, **links_to):
    values = {
        "project_id": project["id"], "kind": "extra", "status": "draft",
        "gst_mode": project["gst_mode"], "created_at": clock.now(), "form_key": form_key,
        **fields, **links_to,
    }
    return store.insert("items", values)


def update_draft(store, item_id, fields):
    if not store.update("items", item_id, fields, "AND status='draft'"):
        raise Refused("error.not_draft")


def send(store, item_id):
    """Freeze the wording and make the link. Inside the caller's transaction."""
    item = store.get("items", item_id)
    if item["status"] != "draft":
        raise Refused("error.not_draft")
    if item["price_paise"] is None or (not item["no_charge"] and item["price_paise"] <= 0
                                       and item["kind"] != "scope"):
        raise Refused("error.price.needed", 400)
    if item["valid_until"] is None or item["valid_until"] < clock.today().isoformat():
        raise Refused("error.date.passed", 400)
    project = store.get("projects", item["project_id"])
    nonce, digest = links.new()
    now = clock.now()
    store.update("items", item_id, {
        "status": "sent", "sent_at": now, "expires_at": clock.day_after_start(item["valid_until"]),
        "gst_mode": project["gst_mode"], "link_nonce": nonce, "link_hash": digest})
    if item["kind"] == "extra":
        store.stamp_workspace("first_sent_at", now)


def relabel_drafts(store, project_id, gst_mode):
    for item in rows(store, project_id):
        if item["status"] == "draft":
            store.update("items", item["id"], {"gst_mode": gst_mode})


def delete_draft(store, item_id):
    with tx():
        item = store.get("items", item_id)
        if item["status"] != "draft":
            raise Refused("error.not_draft")
        store.delete("items", item_id)
        if item["replaces_id"] and item["replaces_id"] in dead(store):
            # Deleting the replacement says this link is not going out again.
            store.update("items", item["replaces_id"], {"link_dropped_at": clock.now()})
        return item


def send_scope(store, project_id, plan):
    """Send the starting scope; an open one is reused. Returns the item id."""
    with tx():
        project = store.get("projects", project_id)
        previous = store.one(
            "SELECT * FROM items_now WHERE workspace_id=:wid AND project_id=:pid AND kind='scope' "
            "ORDER BY id DESC LIMIT 1", {"pid": project_id})
        now = clock.now()
        if previous and previous["status"] == "approved":
            raise Refused("error.scope.confirmed")
        if previous and previous["status"] == "sent":
            if now < previous["expires_at"]:
                return previous["id"]
            store.update("items", previous["id"], {"status": "withdrawn", "closed_at": now})
        if previous:
            check_version_limit(previous, plan)
        today = clock.today()
        item_id = create_draft(
            store, project,
            {"title": project["title"], "included": project["included"],
             "not_included": project["not_included"], "delivery_date": project["delivery_date"],
             "price_paise": project["agreed_paise"],
             "valid_until": date.fromordinal(today.toordinal() + SCOPE_DAYS).isoformat()},
            kind="scope",
            version=previous["version"] + 1 if previous else 1,
            replaces_id=previous["id"] if previous else None)
        send(store, item_id)
        return item_id


# ---- the client's answer -----------------------------------------------------

def approve(store, item_id, name, shown, link_hash):
    """Returns (outcome, offer). Outcomes: done, already, closed, noname, changed."""
    with tx():
        refuse_dead(store, link_hash)
        item = store.get("items", item_id)
        now = clock.now()  # read after the write lock, so waiting cannot let a late yes through
        if item["status"] == "approved":
            return "already", None
        if state(store, item, now) != "open":
            return "closed", None
        if name is None:
            return "noname", None
        current = offer.build(store, item)
        if offer.fingerprint(current) != shown:
            return "changed", current
        store.insert("approvals", {"item_id": item_id, "approver_name": name, "approved_at": now,
                                   "shown_json": offer.canonical(current)})
        if not store.update("items", item_id, {"status": "approved", "closed_at": now},
                            "AND status='sent' AND expires_at > ?", (now,)):
            raise RuntimeError("approval raced")  # rolls the insert back
        if item["kind"] == "extra":
            store.stamp_workspace("first_approval_at", now)
        return "done", current


def decline(store, item_id, reason, link_hash):
    """Returns done, already or closed."""
    with tx():
        refuse_dead(store, link_hash)
        item = store.get("items", item_id)
        now = clock.now()
        if item["status"] == "declined":
            return "already"
        if state(store, item, now) != "open":
            return "closed"
        moved = store.update("items", item_id,
                             {"status": "declined", "closed_at": now, "decline_reason": reason},
                             "AND status='sent' AND expires_at > ?", (now,))
        return "done" if moved else "closed"


# ---- the owner's moves -------------------------------------------------------

def _withdraw(store, item_id, now):
    return store.update("items", item_id, {"status": "withdrawn", "closed_at": now},
                        "AND status='sent' AND expires_at > ?", (now,))


def withdraw(store, item_id):
    with tx():
        item = store.get("items", item_id)
        now = clock.now()
        if item["status"] == "approved":
            raise Refused("error.said_yes")
        if not _withdraw(store, item_id, now):
            raise Refused("error.not_open")


def revise(store, item_id, plan):
    """A new draft version. An open one is withdrawn in the same step."""
    with tx():
        item = store.get("items", item_id)
        now = clock.now()
        if item["status"] == "approved":
            raise Refused("error.said_yes")
        if item["kind"] != "extra" or item["status"] == "draft" or chain(store, item):
            raise Refused("error.no_revise")
        _check_note_kept(store, item)
        check_version_limit(item, plan)
        check_extra_limit(store, plan)
        if item["status"] == "sent":
            _withdraw(store, item_id, now)  # an expired one stays as it is
        return _next_version(store, item)


WORDING = ("title", "details", "price_paise", "no_charge", "value_paise", "extra_days")


def _check_note_kept(store, item):
    """A removed note must not be asked about again."""
    if item["confirms_id"] and store.get("items", item["confirms_id"])["status"] == "removed":
        raise Refused("error.not_noted")


def _next_version(store, item):
    """A draft with the same words and price, valid for 7 days. Inside the transaction."""
    wording = {name: item[name] for name in WORDING}
    wording["valid_until"] = date.fromordinal(clock.today().toordinal() + 7).isoformat()
    return create_draft(store, store.get("projects", item["project_id"]), wording,
                        version=item["version"] + 1, replaces_id=item["id"],
                        confirms_id=item["confirms_id"])


def send_again(store, item_id, plan):
    """A set-aside extra, sent again unchanged. Returns the new version, or the one already
    open if this was pressed before."""
    with tx():
        item = store.get("items", item_id)
        if item["status"] != "set_aside" or item["kind"] != "extra":
            raise Refused("error.not_set_aside")
        later = chain(store, item)
        if later:
            if state(store, later[-1]) == "open":
                return later[-1]["id"]
            raise Refused("error.newer_exists")
        _check_note_kept(store, item)
        check_version_limit(item, plan)
        check_extra_limit(store, plan)
        new_id = _next_version(store, item)
        send(store, new_id)
        return new_id


def same_again(store, item):
    """Sent unchanged after a set-aside answer: the message must not say it was updated."""
    if not item["replaces_id"]:
        return False
    before = store.get("items", item["replaces_id"])
    return before["status"] == "set_aside" and all(before[n] == item[n] for n in WORDING)


def create_noted(store, project, fields, form_key):
    return store.insert("items", {
        "project_id": project["id"], "kind": "noted", "status": "noted",
        "gst_mode": project["gst_mode"], "created_at": clock.now(), "form_key": form_key, **fields})


def confirmations(store, note_id):
    return store.query(
        "SELECT * FROM items_now WHERE workspace_id=:wid AND confirms_id=:id ORDER BY id",
                       {"id": note_id})


def confirm(store, note_id, plan):
    """A draft asking the client to confirm a noted extra."""
    with tx():
        note = store.get("items", note_id)
        if note["kind"] != "noted" or note["status"] != "noted":
            raise Refused("error.not_noted")
        if confirmations(store, note_id):
            raise Refused("error.asked_already")
        check_extra_limit(store, plan)
        project = store.get("projects", note["project_id"])
        wording = {name: note[name] for name in ("title", "details", "price_paise", "extra_days")}
        wording["valid_until"] = date.fromordinal(clock.today().toordinal() + 7).isoformat()
        return create_draft(store, project, wording, confirms_id=note_id)


def _newest_billing(store, item_ids):
    marks = {f"i{n}": i for n, i in enumerate(item_ids)}
    return store.one(
        "SELECT id, item_id FROM billings WHERE workspace_id=:wid AND item_id "
        f"IN ({','.join(':' + m for m in marks)}) ORDER BY id DESC LIMIT 1", marks)


def remove_noted(store, note_id):
    with tx():
        note = store.get("items", note_id)
        now = clock.now()
        if note["kind"] != "noted" or note["status"] != "noted":
            raise Refused("error.not_noted")
        asked = confirmations(store, note_id)
        turned_down = tally.refused_billed([note, *asked], billed(store))
        if turned_down:
            note_billing = store.find("billings", note_id)
            newest = _newest_billing(store, [note["id"], *(i["id"] for i in asked)])
            if note_billing and newest and newest["id"] > note_billing["id"]:
                raise Refused("error.undo_later", item_id=newest["item_id"])
            store.delete("billings", note_id)  # the warning goes with the note
        elif store.find("billings", note_id):
            raise Refused("error.remove.billed")
        elif any(i["status"] in tally.ANSWERED for i in asked):
            raise Refused("error.remove.answered")
        # A question still out about a removed note must not be answerable.
        for ask in reversed(asked):
            if ask["status"] == "draft":
                store.delete("items", ask["id"])
            elif ask["status"] == "sent":
                _withdraw(store, ask["id"], now)
        store.update("items", note_id, {"status": "removed", "closed_at": now})


def mark_billed(store, item_id, owed=None):
    """False, and nothing billed, when `owed` (what the button showed) is no longer what is owed."""
    with tx():
        item = store.get("items", item_id)
        everything = rows(store, item["project_id"])
        live = tally.counted(everything)
        if item_id not in {i["id"] for i in live} or item["no_charge"]:
            raise Refused("error.not_billable")
        done = billed(store)
        if item_id not in done:
            if item_id in tally.held_notes(everything, done):
                raise Refused("error.billed_set_aside")
            already = tally.already_billed(live, everything, done).get(item_id, 0)
            if already >= item["price_paise"]:
                raise Refused("error.not_billable")
            if owed is not None and owed != str(item["price_paise"] - already):
                return False
            now = clock.now()
            store.insert("billings", {"item_id": item_id, "billed_at": now})
            store.stamp_workspace("first_billed_at", now)
        return True


def unbill(store, item_id, billing_id):
    """Takes back one named billing, if it is the newest of its line. False when it has gone
    already or was not named from an item that may undo it."""
    with tx():
        item = store.get("items", item_id)
        if billing_id is None:
            return False
        row = store.one("SELECT id, item_id FROM billings WHERE workspace_id=:wid AND id=:id",
                        {"id": billing_id})
        if not row:
            return False
        every = rows(store, item["project_id"])
        line = tally.lines(every)
        target_id = row["item_id"]
        if target_id not in line or line[target_id] != line[item_id]:
            return False
        if item_id != target_id and item["status"] != "approved":
            return False
        newest = _newest_billing(store, [i["id"] for i in every if line[i["id"]] == line[target_id]])
        if newest and newest["id"] > row["id"]:
            raise Refused("error.undo_later", item_id=newest["item_id"])
        store.delete("billings", target_id)
        return True


def dead(store):
    """{item id: when} a restore cut its link."""
    return {r["item_id"]: r["cut_at"] for r in store.query(
        "SELECT item_id, cut_at FROM dead_links WHERE workspace_id=:wid AND reason='restore'")}


def current_cut(store, item):
    """Why the item's current link is dead, or None when it works."""
    if item["sent_at"] is None:
        return None
    row = store.find("dead_links", links.current(item)[1])
    return row["reason"] if row else None


def refuse_dead(store, link_hash):
    """For a move made with a client link: it may have been cut while the request was on its way.
    Call inside the write transaction."""
    if store.find("dead_links", link_hash):
        raise Refused("client.cut", 410)


def versions(store, item):
    """Every version of one extra or scope, oldest first."""
    while item["replaces_id"]:
        item = store.get("items", item["replaces_id"])
    return [item, *chain(store, item)]


def _cut(store, sent, now):
    for version in sent:
        digest = links.current(version)[1]
        if not store.find("dead_links", digest):
            store.insert("dead_links", {"link_hash": digest, "item_id": version["id"],
                                        "reason": "wrong_person", "cut_at": now})


def fresh_count(store, every):
    marks = {f"v{n}": v["id"] for n, v in enumerate(every)}
    return store.one("SELECT COUNT(*) AS n FROM fresh_links WHERE workspace_id=:wid AND item_id "
                     f"IN ({','.join(':' + m for m in marks)})", marks)["n"]


def _fresh_link(store, every, version, now):
    """A new link, in place, for a version whose link was just cut. After FRESH_LINKS there is
    none, and an open version is withdrawn so that nothing waits on a dead link."""
    if fresh_count(store, every) >= FRESH_LINKS:
        _withdraw(store, version["id"], now)
        return False
    nonce, digest = links.new()
    store.insert("fresh_links", {"link_hash": digest, "link_nonce": nonce,
                                 "item_id": version["id"], "created_at": now})
    return True


def cut_links(store, item_id):
    """The link reached the wrong person. Every link sent so far, older versions included, stops
    for good, and the newest version that was sent gets a fresh one, in place. Returns its id and
    whether it got one."""
    with tx():
        item = store.get("items", item_id)
        if item["sent_at"] is None:
            raise Refused("error.never_sent")
        every = versions(store, item)
        sent = [v for v in every if v["sent_at"] is not None]
        if sent[-1]["status"] == "set_aside":
            raise Refused("error.set_aside")
        now = clock.now()
        _cut(store, sent, now)
        return sent[-1]["id"], _fresh_link(store, every, sent[-1], now)


def set_aside(store, item_id, reason):
    """The answer was not from the client. It stops counting and every link sent for it, all
    versions, is cut; the record stays. Nothing changes the second time. Returns the id of a
    newer version that got a fresh link, or None."""
    with tx():
        item = store.get("items", item_id)
        if item["status"] == "set_aside":
            return None
        if item["status"] not in tally.ANSWERED:
            raise Refused("error.not_answered")
        every = versions(store, item)
        sent = [v for v in every if v["sent_at"] is not None]
        now = clock.now()
        _cut(store, sent, now)
        store.insert("set_asides", {"item_id": item_id, "reason": reason, "set_aside_at": now})
        newest = sent[-1]
        if newest["id"] != item_id and newest["status"] != "set_aside" \
                and _fresh_link(store, every, newest, now):
            return newest["id"]
        return None


def nudged(store, item_id):
    with tx():
        item = store.get("items", item_id)
        if state(store, item) != "open":
            raise Refused("error.not_open")
        store.update("items", item_id, {"nudged_at": clock.now()})
