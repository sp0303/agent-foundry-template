"""Extras: the fast path, noted ones, the extra's own page and the owner's moves."""
import json
import secrets
from datetime import timedelta

from flask import Blueprint, abort, g, redirect, render_template, request, url_for

from . import (auth, clients, clock, drafting, forms, items, links, messages, offer, projects,
               settings, tally)
from .db import tx
from .items import Refused

bp = Blueprint("extras", __name__)


def _choices(store):
    """Projects grouped by client, the last used one, and each project's total."""
    client_rows = store.query("SELECT * FROM clients WHERE workspace_id=:wid ORDER BY lower(name), id")
    project_rows = store.query("SELECT * FROM projects WHERE workspace_id=:wid ORDER BY id")
    everything = items.rows(store)
    for project in project_rows:
        own = [r for r in everything if r["project_id"] == project["id"]]
        project["total"] = tally.total(project["agreed_paise"], tally.counted(own))
    groups = []
    for client in client_rows:
        mine = [p for p in project_rows if p["client_id"] == client["id"]]
        if mine:
            groups.append({"client": client["name"], "projects": mine})
    last = everything[-1]["project_id"] if everything else \
        (project_rows[-1]["id"] if project_rows else None)
    return groups, last, {p["id"] for p in project_rows}


def _project_id(raw, known):
    """A posted project id must be one of ours; anything else is not found."""
    if not raw.isascii() or not raw.isdigit() or len(raw) > 18 or int(raw) not in known:
        abort(404)
    return int(raw)


def read_extra(form, send, price_error="error.price.needed"):
    """Wording and price from the fast path and the draft editor."""
    title = form.text("title", required="error.extra.title")
    no_charge = 1 if form.raw("no_charge") else 0
    if no_charge:
        value = form.money("price") or 0
        price = 0
    else:
        value = 0
        price = form.money("price", required=price_error if send else None,
                           above_zero=True)
    return {
        "title": title, "details": form.long("details"), "price_paise": price,
        "no_charge": no_charge, "value_paise": value, "extra_days": form.days("extra_days"),
        "valid_until": form.valid_until(),
    }


def _double_submit(store, form_key):
    if not form_key:
        return None
    return store.one("SELECT id FROM items_now WHERE workspace_id=:wid AND form_key=:key",
                     {"key": form_key})


def _form_key():
    return forms.clean(request.form.get("form_key", ""))[:64] or None


@bp.route("/extras/new", methods=["GET", "POST"])
def new():
    store = g.store
    groups, last, known = _choices(store)

    def page(values, errors, status=200):
        return render_template("extra_new.html", groups=groups, values=values,
                               errors=errors), status

    if request.method == "GET":
        wanted = request.args.get("project", type=int)
        if wanted is not None:
            store.get("projects", wanted)
        return page({"project": wanted or last or "new", "extra_days": "0",
                     "valid_until": (clock.today() + timedelta(days=7)).isoformat(),
                     "form_key": secrets.token_hex(16)}, {})

    form = forms.Form(request.form)
    send = form.raw("do") != "draft"
    choice = form.raw("project") or "new"
    project_id = None if choice == "new" else _project_id(choice, known)
    client_values = project_values = None
    if project_id is None:
        client_values = clients.read_client(form, prefix="new")
        project_values = clients.read_project(form, "project_title", full=False)
    fields = read_extra(form, send)
    form_key = _form_key()
    duplicate = _double_submit(store, form_key)
    if duplicate:
        return redirect(url_for("extras.view", item_id=duplicate["id"]), 303)
    if form.errors:
        return page(request.form, form.errors, 400)
    try:
        with tx():
            duplicate = _double_submit(store, form_key)
            if duplicate:
                item_id = duplicate["id"]
            else:
                items.check_extra_limit(store, settings.limits(store))
                if project_id is None:
                    client_id = clients.new_client(store, client_values)
                    project_id = clients.new_project(store, client_id, project_values)
                project = store.get("projects", project_id)
                item_id = items.create_draft(store, project, fields, form_key)
                if send:
                    items.send(store, item_id)
    except Refused as refused:
        if not refused.over_limit:
            raise
        return page(request.form, {"plan": refused.key}, refused.status)
    if duplicate:
        return redirect(url_for("extras.view", item_id=item_id), 303)
    if send:
        return redirect(url_for("extras.share", item_id=item_id), 303)
    auth.flash("flash.draft_saved")
    return redirect(url_for("extras.view", item_id=item_id), 303)


@bp.route("/extras/noted/new", methods=["GET", "POST"])
def noted():
    store = g.store
    groups, last, known = _choices(store)

    def page(values, errors, status=200):
        return render_template("noted_new.html", groups=groups, values=values, errors=errors,
                               today=clock.today().isoformat()), status

    if request.method == "GET":
        wanted = request.args.get("project", type=int)
        if wanted is not None:
            store.get("projects", wanted)
        return page({"project": wanted or last, "extra_days": "0",
                     "agreed_on": clock.today().isoformat(),
                     "form_key": secrets.token_hex(16)}, {})

    form = forms.Form(request.form)
    raw_project = form.raw("project")
    project_id = _project_id(raw_project, known) if raw_project else None
    if project_id is None:
        form.error("project", "error.project.pick")
    fields = {
        "title": form.text("title", required="error.extra.title"),
        "price_paise": form.money("price", required="error.price.needed", above_zero=True),
        "agreed_on": form.date("agreed_on", required="error.date", earliest=forms.EARLIEST,
                               latest=clock.today(),
                               out_of_range="error.date.agreed", too_early="error.date.old"),
        "note": form.text("note", limit=forms.REASON_MAX, multiline=True),
        "details": form.long("details"), "extra_days": form.days("extra_days"),
    }
    form_key = _form_key()
    duplicate = _double_submit(store, form_key)
    if duplicate:
        return redirect(url_for("extras.view", item_id=duplicate["id"]), 303)
    if form.errors:
        return page(request.form, form.errors, 400)
    try:
        with tx():
            duplicate = _double_submit(store, form_key)
            if duplicate:
                item_id = duplicate["id"]
            else:
                items.check_extra_limit(store, settings.limits(store))
                item_id = items.create_noted(store, store.get("projects", project_id), fields,
                                             form_key)
    except Refused as refused:
        if not refused.over_limit:
            raise
        return page(request.form, {"plan": refused.key}, refused.status)
    auth.flash("flash.noted_saved")
    return redirect(url_for("extras.view", item_id=item_id), 303)


def _set_aside_warnings(store, item, every, asks, amounts):
    """Money billed on an answer that was then set aside, to be shown on this page: its own, a
    later version's ("don't bill it twice") or the note's it was asked about."""
    billing = items.billing_ids(store)
    found = [("billing.set_aside" if v["id"] == item["id"] else "billing.set_aside_earlier", v["id"])
             for v in every if v["id"] <= item["id"]]
    found += [("billing.set_aside", a["id"]) for a in asks]
    return [{"key": key, "id": i, "amount": amounts[i], "billing": billing[i]}
            for key, i in found if i in amounts]


def _item_page(item_id, status=200, errors=None, values=None):
    store = g.store
    with tx(write=False):
        item = store.get("items", item_id)
        project = store.get("projects", item["project_id"])
        client = store.get("clients", project["client_id"])
        rows = items.rows(store, project["id"])
        billed = items.billed(store)
        undo = items.billing_ids(store).get(item_id)
        later = items.chain(store, item)
        record = store.find("approvals", item_id)
        cut = items.current_cut(store, item)
        questions = store.query("SELECT * FROM questions WHERE workspace_id=:wid AND item_id=:item "
                                "ORDER BY id", {"item": item_id})
        state = items.view_state(item, later, clock.now())
        if record:
            shown = json.loads(record["shown_json"])
        else:
            shown = offer.build(store, item, totals=state in ("open", "draft"))
        asked = items.confirmations(store, item_id) if item["kind"] == "noted" else []
        every = items.versions(store, item)
        warnings = _set_aside_warnings(store, item, every, asked, items.set_aside_billed(store))
        sent = [v for v in every if v["sent_at"] is not None]
        if cut == "wrong_person" and sent[-1]["id"] == item_id \
                and items.fresh_count(store, every) >= items.FRESH_LINKS:
            cut = "capped"
        removed_note = bool(item["confirms_id"]) \
            and store.get("items", item["confirms_id"])["status"] == "removed"
    already = tally.already_billed(tally.counted(rows), rows, billed).get(item_id, 0)
    turned_down = {i["id"]: i["price_paise"] for i in tally.refused_billed(rows, billed)}
    note_id = item_id if item["kind"] == "noted" else item["confirms_id"]
    refused = (note_id, turned_down[note_id]) if note_id in turned_down else None
    answered = next((a for a in reversed(asked) if a["status"] in tally.ANSWERED), None)
    counted = item_id in {i["id"] for i in tally.counted(rows)}
    events = [e for e in projects.timeline(rows, billed, questions) if e[3] == item_id]
    return render_template(
        "item.html", item=item, project=project, client=client, state=state, offer=shown,
        record=record, questions=questions, mark=drafting.marks(store).get(item_id), billed_at=billed.get(item_id), counted=counted,
        already=already, cut=cut, refused=refused, undo=undo,
        undo_refused=items.billing_ids(store).get(refused[0]) if refused else None,
        newer=later[-1] if later else None, asked=asked[-1] if asked else None, answered=answered,
        events=events, errors=errors or {}, values=values or {}, warnings=warnings,
        held=item_id in tally.held_notes(rows, billed),
        can_cut=item["sent_at"] is not None and not cut and sent[-1]["status"] != "set_aside",
        removed_note=removed_note, locked=projects.is_locked(rows)), status


@bp.get("/items/<int:item_id>")
def view(item_id):
    return _item_page(item_id)


@bp.route("/items/<int:item_id>/edit", methods=["GET", "POST"])
def edit(item_id):
    store = g.store
    item = store.get("items", item_id)
    if item["status"] != "draft" or item["kind"] != "extra":
        raise Refused("error.not_draft")
    project = store.get("projects", item["project_id"])
    drafted = store.find("ai_drafts", item_id)
    paste = None
    if drafted and drafted["paste_id"] and drafting.ready(store):
        paste = drafting.paste(store, drafted["paste_id"])

    def page(values, errors, status=200):
        return render_template("extra_edit.html", item=item, project=project, values=values,
                               errors=errors, drafted=drafted, paste=paste), status

    if request.method == "GET":
        values = {
            "title": item["title"], "details": item["details"] or "",
            "price": forms.money.field(item["value_paise"] if item["no_charge"]
                                       else item["price_paise"]),
            "no_charge": item["no_charge"], "extra_days": str(item["extra_days"]),
            "valid_until": max(item["valid_until"] or "", clock.today().isoformat()),
            "message": drafted["message"] if drafted else None,
        }
        return page(values, {})
    form = forms.Form(request.form)
    send = form.raw("do") == "send"
    fields = read_extra(form, send, "error.ai.price" if drafted else "error.price.needed")
    message = None
    if drafted:
        message = form.text("message", limit=drafting.checks.MESSAGE, multiline=True)
    if form.errors:
        return page(request.form, form.errors, 400)
    with tx():
        items.update_draft(store, item_id, fields)
        if drafted:  # a person has now read and saved it
            store.update("ai_drafts", item_id, {"message": message, "checked_at": clock.now()})
        if send:
            items.send(store, item_id)
    if send:
        return redirect(url_for("extras.share", item_id=item_id), 303)
    auth.flash("flash.draft_saved")
    if paste:
        return redirect(url_for("pastes.view", paste_id=paste["id"]), 303)
    return redirect(url_for("extras.view", item_id=item_id), 303)


@bp.post("/items/<int:item_id>/send")
def send(item_id):
    g.store.get("items", item_id)
    try:
        with tx():
            items.send(g.store, item_id)
    except Refused as error:
        if error.status != 400:
            raise
        return _item_page(item_id, 400, errors={"send": error.key})
    return redirect(url_for("extras.share", item_id=item_id), 303)


@bp.post("/items/<int:item_id>/wrong-person")
def wrong_person(item_id):
    target, fresh = items.cut_links(g.store, item_id)
    if not fresh:  # the page itself says there are no more
        return redirect(url_for("extras.view", item_id=target), 303)
    auth.flash("flash.link_cut")
    return redirect(url_for("extras.share", item_id=target), 303)


@bp.post("/items/<int:item_id>/set-aside")
def set_aside(item_id):
    item = g.store.get("items", item_id)
    if item["status"] == "set_aside":
        return _to_item(item_id)
    if item["status"] not in tally.ANSWERED:
        raise Refused("error.not_answered")
    form = forms.Form(request.form)
    reason = form.text("reason", required="error.set_aside.reason", limit=forms.REASON_MAX,
                       multiline=True)
    if form.errors:
        return _item_page(item_id, 400, errors=form.errors, values={"reason": form.raw("reason")})
    target = items.set_aside(g.store, item_id, reason)
    if target is None:
        return _to_item(item_id, "flash.set_aside")
    auth.flash("flash.set_aside_resend")
    return redirect(url_for("extras.share", item_id=target), 303)


@bp.post("/items/<int:item_id>/send-again")
def send_again(item_id):
    new_id = items.send_again(g.store, item_id, settings.limits(g.store))
    return redirect(url_for("extras.share", item_id=new_id), 303)


@bp.get("/items/<int:item_id>/share")
def share(item_id):
    store = g.store
    item = store.get("items", item_id)
    if item["sent_at"] is None:
        raise Refused("error.never_sent")
    if items.current_cut(store, item):
        raise Refused("error.link.cut")
    project = store.get("projects", item["project_id"])
    client = store.get("clients", project["client_id"])
    link = links.url(item)
    state = items.state(store, item)
    which = request.args.get("m")
    whatsapp = mail = text = None
    drafted = store.find("ai_drafts", item_id)
    own_words = False
    if link:
        kind = which if which in ("nudge", "answered") else None
        if kind is None and items.same_again(store, item):
            kind = "again"
        if state != "open":
            kind = "record"  # nothing to say yes to any more
        # The covering message goes with the first send and with a fresh link; a nudge, a
        # reply and a new version use the standard words.
        own_words = bool(drafted and drafted["message"]) and kind is None
        if own_words:
            text = messages.covering(drafted["message"], item, link)
        else:
            text = messages.body(item, project, client, g.workspace, link, kind)
        whatsapp = messages.whatsapp(client["phone"], text)
        if client["email"]:
            mail = messages.mailto(client["email"], messages.subject(item, project), text)
    nudge = which == "nudge" and state == "open"
    return render_template("share.html", item=item, project=project, client=client, state=state,
                           link=link, whatsapp=whatsapp, mail=mail, message=text, nudge=nudge,
                           own_words=own_words)


def _to_item(item_id, message=None):
    if message:
        auth.flash(message)
    return redirect(url_for("extras.view", item_id=item_id), 303)


@bp.post("/items/<int:item_id>/withdraw")
def withdraw(item_id):
    items.withdraw(g.store, item_id)
    return _to_item(item_id, "flash.withdrawn")


@bp.post("/items/<int:item_id>/revise")
def revise(item_id):
    new_id = items.revise(g.store, item_id, settings.limits(g.store))
    return redirect(url_for("extras.edit", item_id=new_id), 303)


@bp.post("/items/<int:item_id>/delete")
def delete(item_id):
    drafted = g.store.find("ai_drafts", item_id)
    item = items.delete_draft(g.store, item_id)
    auth.flash("flash.draft_deleted")
    if drafted and drafted["paste_id"] and drafting.ready(g.store):  # back to the other drafts
        return redirect(url_for("pastes.view", paste_id=drafted["paste_id"]), 303)
    return redirect(url_for("projects.view", project_id=item["project_id"]), 303)


@bp.post("/items/<int:item_id>/confirm")
def confirm(item_id):
    new_id = items.confirm(g.store, item_id, settings.limits(g.store))
    return redirect(url_for("extras.view", item_id=new_id), 303)


@bp.post("/items/<int:item_id>/remove")
def remove(item_id):
    items.remove_noted(g.store, item_id)
    return _to_item(item_id, "flash.removed")


def _came_from(item_id):
    """Where the billing button was pressed. Only our own three places."""
    where = request.form.get("from")
    if where == "home":
        return redirect(url_for("home.index"), 303)
    if where == "project":
        item = g.store.get("items", item_id)
        return redirect(url_for("projects.view", project_id=item["project_id"]), 303)
    return redirect(url_for("extras.view", item_id=item_id), 303)


@bp.post("/items/<int:item_id>/billed")
def billed(item_id):
    try:
        marked = items.mark_billed(g.store, item_id, request.form.get("owed"))
    except Refused as error:
        if error.key != "error.billed_set_aside":
            raise
        return _item_page(item_id, 409, errors={"billed": error.key})  # with the billing to undo
    if marked:
        billing = items.billing_ids(g.store)[item_id]
        auth.flash(f"flash.billed:{item_id}.{billing}")
    else:
        auth.flash("flash.amount_changed")
    return _came_from(item_id)


def _after_undo(item_id):
    """What to say: whether the item, its note or another version is now in the unbilled list."""
    item = g.store.get("items", item_id)
    rows = items.rows(g.store, item["project_id"])
    billed = items.billed(g.store)
    line = tally.lines(rows)
    owed = {i["id"] for i in tally.project(0, None, rows, billed)["unbilled_items"]
            if line[i["id"]] == line[item_id]}
    if item["status"] == "set_aside":
        if line[item_id] in owed and item["confirms_id"]:
            return "flash.unbilled_set_aside_note"
        return "flash.unbilled_set_aside_newer" if owed else "flash.unbilled_set_aside"
    if item_id in tally.held_notes(rows, billed):
        return "flash.unbilled_held"
    return "flash.unbilled" if owed else "flash.unbilled_nothing"


@bp.post("/items/<int:item_id>/unbilled")
def unbilled(item_id):
    named = request.form.get("billing", "")
    named = int(named) if named.isascii() and named.isdigit() and len(named) <= 18 else None
    # Asked before the undo: afterwards a refused note no longer looks any different.
    refused = any(n["id"] == item_id for n in
                  tally.refused_billed(items.rows(g.store), items.billed(g.store)))
    if not items.unbill(g.store, item_id, named):
        auth.flash("flash.already_undone")
    elif refused:
        auth.flash("flash.unbilled_refused")
    else:
        auth.flash(_after_undo(item_id))
    return _came_from(item_id)


@bp.post("/items/<int:item_id>/nudged")
def nudged(item_id):
    items.nudged(g.store, item_id)
    return "", 204


@bp.post("/questions/<int:question_id>/reply")
def reply(question_id):
    store = g.store
    question = store.get("questions", question_id)
    item_id = question["item_id"]
    form = forms.Form(request.form)
    text = form.text("reply", required="error.reply.empty", limit=forms.QUESTION_MAX,
                     multiline=True)
    if form.errors:
        return _item_page(item_id, 400, errors={f"reply-{question_id}": form.errors["reply"]},
                          values={f"reply-{question_id}": form.raw("reply")})
    with tx():
        if items.state(store, store.get("items", item_id)) != "open":
            raise Refused("error.not_open")
        if not store.update("questions", question_id, {"reply": text, "replied_at": clock.now()},
                            "AND reply IS NULL"):
            raise Refused("error.replied")
    return redirect(url_for("extras.share", item_id=item_id, m="answered"), 303)
