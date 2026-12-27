"""What the assistant may read and do in this app."""

from urllib.parse import urlsplit

from flask import current_app, g, request
from werkzeug.exceptions import HTTPException
from werkzeug.routing import RequestRedirect

from . import brand, money

PAGES = {
    "home.index",
    "clients.index",
    "clients.new",
    "clients.view",
    "clients.edit",
    "clients.project_new",
    "projects.view",
    "projects.edit",
    "projects.statement",
    "extras.new",
    "extras.noted",
    "extras.view",
    "extras.edit",
}

ACTIONS = {
    "clients.new": "now",
    "clients.edit": "ask",
    "clients.project_new": "ask",
    "projects.edit": "ask",
    "projects.scope": "ask",
    "extras.new": "ask",
    "extras.noted": "ask",
    "extras.edit": "ask",
    "extras.send": "ask",
    "extras.wrong_person": "ask",
    "extras.set_aside": "ask",
    "extras.send_again": "ask",
    "extras.withdraw": "ask",
    "extras.revise": "ask",
    "extras.delete": "ask",
    "extras.confirm": "ask",
    "extras.remove": "ask",
    "extras.billed": "ask",
    "extras.unbilled": "ask",
    "extras.reply": "ask",
}

NOT_ALLOWED = {
    "static",
    "home.unbilled_list",
    "extras.share",
    "extras.nudged",
    "public.healthz",
    "public.welcome",
    "public.privacy",
    "public.goodbye",
    "public.signup",
    "public.login",
    "public.recover",
    "client.page",
    "client.approve",
    "client.decline",
    "client.question",
    "settings.setup",
    "settings.index",
    "settings.password",
    "settings.recovery_code",
    "settings.download",
    "settings.delete",
    "settings.logout",
    "helper.page",
    "helper.agree",
    "helper.say",
    "helper.confirm",
    "helper.speak",
    "helper.live_start",
    "helper.live_act",
    "helper.live_end",
    "helper.clear",
    "admin.index",
    "admin.owner",
    "admin.ai",
    "admin.log",
    "admin.enter_confirm",
    "admin.enter",
    "admin.leave",
    "admin.block_confirm",
    "admin.block",
    "admin.unblock_confirm",
    "admin.unblock",
    "admin.move_project",
    "admin.move_project_post",
    "admin.transfer",
    "admin.transfer_post",
}

START = {
    "home": "/",
    "clients": "/clients",
    "new_client": "/clients/new",
    "new_extra": "/extras/new",
    "new_noted": "/extras/noted/new",
}

PHOTO = False

ABOUT = f"""{brand.NAME} helps a small business track extra work beyond a project's agreed scope and get a clear yes from the client before doing it.

Words used in this app:
- Client: a customer business or person. Each client has a contact name, optional phone and optional email.
- Project: one job for a client, with an agreed base price, what is included, what is not included, and an optional delivery date.
- Extra: additional work on a project. It can be saved as a draft or sent to the client with a link. A no-charge extra is goodwill work.
- Noted extra: extra work the owner records as already agreed with the client outside the app (it has not been approved through a link yet).
- Starting scope: the initial included/not-included list that can be sent to the client to confirm.
- Statuses: draft, open (waiting for the client), approved, declined, expired, withdrawn, updating, replaced, set aside, noted, removed.
- Waiting for a yes: extras sent to a client who has not answered (check the home page), not the assistant's own cards.
- Billing: approved and counted noted extras stay unbilled until marked billed. Amounts are in Indian rupees (INR) and follow the project's GST setting (excluding or including GST).

What you can and cannot do:
- You can read Home, clients, projects, extras, and statements, and add a new client right away.
- When adding an extra, use Save draft unless the person asks to send or share it.
- Anything that involves money, prices, sending to a client, what a client sees, editing a client or project, deleting, withdrawing, stopping, cutting a link, or setting aside an answer needs the owner's yes on a confirmation card first.
- You cannot sign in or out, change account settings, download exports, delete a workspace, or open a client's /c/ link pages.
- Never guess a client name, project name, price, date, or GST choice. Ask when anything is missing.
- Give no medical or legal advice."""


def _clean_line(text):
    return " ".join(str(text or "").split())


def _amount_text(item):
    if item.get("no_charge"):
        if item.get("value_paise"):
            return f"no charge (usually {money.fmt(item['value_paise'])})"
        return "no charge"
    paise = item.get("price_paise")
    if paise is None:
        return "no price yet"
    return money.fmt(paise)


def _client_target(store, client_id):
    client = store.find("clients", client_id)
    if not client:
        return ""
    return f"client {_clean_line(client['name'])}"


def _project_target(store, project_id, include_amount=False):
    project = store.find("projects", project_id)
    if not project:
        return ""
    client = store.find("clients", project["client_id"])
    if not client:
        return ""
    parts = [f"project {_clean_line(project['title'])}"]
    if include_amount and project.get("agreed_paise") is not None:
        parts.append(money.fmt(project["agreed_paise"]))
    parts.append(f"client {_clean_line(client['name'])}")
    return ", ".join(parts)


def _item_target(store, item_id):
    item = store.find("items", item_id)
    if not item:
        return ""
    project = store.find("projects", item["project_id"])
    if not project:
        return ""
    client = store.find("clients", project["client_id"])
    if not client:
        return ""
    title = _clean_line(item["title"]) or "Extra"
    if item.get("kind") == "scope":
        amount = money.fmt(project["agreed_paise"]) if project.get("agreed_paise") is not None else "no price yet"
        return (
            f"Starting scope: {_clean_line(project['title'])}, {amount}, "
            f"project {_clean_line(project['title'])}, client {_clean_line(client['name'])}"
        )
    return (
        f"{title}, {_amount_text(item)}, "
        f"project {_clean_line(project['title'])}, client {_clean_line(client['name'])}"
    )


def _new_extra_target(store, values, allow_new=True):
    raw_project = str(values.get("project") or "").strip()
    if raw_project and raw_project != "new":
        if not raw_project.isascii() or not raw_project.isdigit() or len(raw_project) > 18:
            return ""
        project = store.find("projects", int(raw_project))
        if not project:
            return ""
        client = store.find("clients", project["client_id"])
        if not client:
            return ""
        return f"project {_clean_line(project['title'])}, client {_clean_line(client['name'])}"
    if allow_new and raw_project == "new":
        client_name = _clean_line(values.get("client_name"))
        project_title = _clean_line(values.get("project_title"))
        parts = []
        if project_title:
            parts.append(f"new project {project_title}")
        if client_name:
            parts.append(f"new client {client_name}")
        return ", ".join(parts)
    return ""


def target(path, values):
    """One plain line naming what an 'ask' form touches, read through the signed-in store."""
    store = g.get("store")
    if store is None or not path or not isinstance(path, str):
        return ""
    route_path = urlsplit(path).path or "/"
    root = request.script_root if request else ""
    if root and route_path.startswith(root + "/"):
        route_path = route_path[len(root):]
    adapter = current_app.url_map.bind("localhost")
    try:
        endpoint, params = adapter.match(route_path, method="POST")
    except (HTTPException, RequestRedirect):
        return ""
    if ACTIONS.get(endpoint) != "ask":
        return ""
    values = values if isinstance(values, dict) else {}
    if endpoint in ("clients.edit", "clients.project_new"):
        return _client_target(store, params["client_id"])
    if endpoint == "projects.edit":
        return _project_target(store, params["project_id"])
    if endpoint == "projects.scope":
        return _project_target(store, params["project_id"], include_amount=True)
    if endpoint == "extras.new":
        return _new_extra_target(store, values, allow_new=True)
    if endpoint == "extras.noted":
        return _new_extra_target(store, values, allow_new=False)
    if endpoint == "extras.reply":
        question = store.find("questions", params["question_id"])
        if not question:
            return ""
        return _item_target(store, question["item_id"])
    if "item_id" in params:
        return _item_target(store, params["item_id"])
    return ""
