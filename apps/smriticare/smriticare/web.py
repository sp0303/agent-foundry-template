"""Small helpers shared by the route modules."""
from functools import wraps

from flask import abort, g, redirect, render_template, url_for


def page(template: str, status: int = 200, **context):
    return render_template(template, **context), status


def go(endpoint: str, **values):
    return redirect(url_for(endpoint, **values), 303)


def saved(message: str, endpoint: str, **values):
    """Redirect with a one-time success message kept in the session."""
    from .auth import set_flash
    set_flash(message)
    return go(endpoint, **values)


def owner_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user["role"] != "owner":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def person_of(record):
    """The person a record belongs to."""
    return g.store.get("persons", record["person_id"])


def member_names() -> list[str]:
    return [row["display_name"] for row in g.store.query(
        "SELECT display_name FROM users WHERE family_id=:fid ORDER BY id")]
