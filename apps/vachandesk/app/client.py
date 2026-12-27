"""The /c/ pages. The secret link is the only protection; GET and HEAD write nothing."""
import json

from flask import Blueprint, abort, current_app, g, redirect, render_template, request, url_for

from . import auth, clock, db, forms, items, links, offer
from .store import WorkspaceStore

bp = Blueprint("client", __name__)


def _open_link(token):
    found = links.find(token)
    if found is None:
        abort(404)
    item_id, workspace_id, g.link_hash = found
    conn = db.open(workspace_id)
    if conn is None:
        abort(404)
    g.store = WorkspaceStore(conn, workspace_id)
    _refuse_cut()
    return g.store.get("items", item_id)


def _refuse_cut():
    """A link that was cut off shows nothing at all about what it was for."""
    if g.store.find("dead_links", g.link_hash):
        abort(410)


def set_aside_at():
    """When a set-aside answer on this item or another version was set aside at or after this
    link was cut, or None. Returns None if this link's own item has an answer that still stands."""
    link = g.store.find("dead_links", g.link_hash)
    own = g.store.get("items", link["item_id"])
    if own["status"] in ("approved", "declined"):
        return None
    every = items.versions(g.store, own)
    return max((v["set_aside_at"] for v in every
                if v["status"] == "set_aside" and link["cut_at"] <= v["set_aside_at"]),
               default=None)


def _is_refused_session(session):
    """True when this session is acting as an operator, belongs to an admin, or owns this workspace."""
    if not session:
        return False
    if session.get("acting"):
        return True
    email = (session.get("email") or "").strip().lower()
    if email and email in current_app.config["ADMIN_EMAILS"]:
        return True
    return session["workspace_id"] == g.store.workspace_id


def _own_link():
    """Is the person looking at this the business itself or an operator/admin?"""
    return _is_refused_session(auth.read_session())


def _check_sender():
    site = request.headers.get("Sec-Fetch-Site")
    if site not in (None, "same-origin", "none") or _own_link():
        abort(403)


def _refuse_acting():
    """While acting as an operator or signed in as an admin, a client's yes, no or question is refused."""
    if g.get("acting"):
        abort(403)
    if _is_refused_session(auth.read_session()):
        abort(403)


def _render(token, item, status=200, **extra):
    """Templates get the offer and the state, never a row."""
    store = g.store
    _refuse_cut()  # again: it may have been cut while this request waited
    current = extra.pop("current", None)
    later = items.chain(store, item)
    state = items.view_state(item, later, clock.now())
    approval = newer_url = None
    if state == "approved":
        record = store.get("approvals", item["id"])
        shown = json.loads(record["shown_json"])
        approval = {"name": record["approver_name"], "at": record["approved_at"]}
    else:
        shown = current or offer.build(store, item, totals=state == "open")
    if state == "replaced":
        newest = items.newest_sent(later)
        link = links.url(newest)
        newer_url = url_for("client.page", token=link.rsplit("/", 1)[1]) if link else None
    return render_template(
        "client.html", token=token, offer=shown, state=state, approval=approval,
        newer_url=newer_url, decline_reason=item["decline_reason"],
        fingerprint=offer.fingerprint(shown) if state == "open" else "",
        own=_own_link(), **{"errors": {}, "values": {}, "notice": None, "done": False, **extra}
    ), status


@bp.get("/c/<token>")
def page(token):
    item = _open_link(token)
    return _render(token, item, done=request.args.get("done") == "1")


def _back(token, **query):
    return redirect(url_for("client.page", token=token, **query), 303)


@bp.post("/c/<token>/approve")
def approve(token):
    item = _open_link(token)
    _refuse_acting()
    _check_sender()
    typed = request.form.get("name", "")
    outcome, current = items.approve(g.store, item["id"], forms.name_of_approver(typed),
                                     request.form.get("shown", ""), g.link_hash)
    if outcome == "done":
        return _back(token, done=1)
    if outcome == "already":
        return _back(token)
    item = g.store.get("items", item["id"])
    values = {"name": forms.clean(typed)[:80]}
    if outcome == "noname":
        return _render(token, item, 400, errors={"name": "error.approver"}, values=values)
    if outcome == "changed":
        return _render(token, item, 409, notice="client.changed", values=values, current=current)
    return _render(token, item, 409)


@bp.post("/c/<token>/decline")
def decline(token):
    item = _open_link(token)
    _refuse_acting()
    _check_sender()
    form = forms.Form(request.form)
    reason = form.text("reason", limit=forms.REASON_MAX, multiline=True)
    if form.errors:
        return _render(token, item, 400, errors=form.errors,
                       values={"reason": form.raw("reason")})
    outcome = items.decline(g.store, item["id"], reason, g.link_hash)
    if outcome == "done":
        return _back(token, done=1)
    if outcome == "already":
        return _back(token)
    return _render(token, g.store.get("items", item["id"]), 409)


@bp.post("/c/<token>/question")
def question(token):
    item = _open_link(token)
    _refuse_acting()
    _check_sender()
    form = forms.Form(request.form)
    text = form.text("text", required="error.question.empty", limit=forms.QUESTION_MAX,
                     multiline=True)
    values = {"text": form.raw("text")}
    if form.errors:
        return _render(token, item, 400, errors=form.errors, values=values)
    auth.question_attempt(item["id"])
    store = g.store
    with db.tx():
        items.refuse_dead(store, g.link_hash)
        current = store.get("items", item["id"])
        if items.state(store, current) != "open":
            outcome = "closed"
        else:
            asked = store.query("SELECT text, reply FROM questions WHERE workspace_id=:wid "
                                "AND item_id=:item ORDER BY id", {"item": item["id"]})
            waiting = [q for q in asked if q["reply"] is None]
            if waiting and waiting[-1]["text"] == text:
                outcome = "asked"  # the same one sent twice
            elif len(asked) >= 20 or len(waiting) >= 3:
                outcome = "full"
            else:
                store.insert("questions", {"item_id": item["id"], "text": text,
                                           "asked_at": clock.now()})
                outcome = "asked"
    if outcome == "asked":
        return _back(token)
    item = store.get("items", item["id"])
    if outcome == "full":
        return _render(token, item, 429, errors={"text": "error.question.full"}, values=values)
    return _render(token, item, 409)
